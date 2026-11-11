"""D124 reply evaluation client. All model traffic goes through the Rust bridge."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from build_sets import BuildSetsError, _instant, _output_path, _unique_object

AUTHOR_TOKEN_LIMIT = 3_000_000
# D134: a dispatch that got no reply is sent again after this many seconds.
TRANSPORT_COOLDOWN_SECONDS = 30
BRIDGE_FAILURE_CODES = frozenset({
    'HTTP_401', 'HTTP_ERROR', 'APPROVAL_REFUSED', 'TRANSPORT_FAILED',
    'REPLY_INVALID', 'CREDENTIAL_UNAVAILABLE', 'CREDENTIAL_ECHO_REFUSED',
    'ORIGIN_REFUSED', 'REDACTION_REFUSED', 'GENERATION_REFUSED',
    'NOT_CONFIGURED', 'TRANSPORT_REFUSED', 'AUDIT_UNAVAILABLE',
    'AUDIT_WRITE_FAILED', 'INVALID_INPUT', 'INVALID_OPERATION',
    'IDENTIFIERS_OVER_LIMIT', 'INVALID_COMPLETION_LIMIT',
    'INVALID_ARGUMENTS', 'INVALID_SYNTHETIC_ORIGIN', 'ENDPOINT_REQUIRED',
    'INVALID_MATERIAL', 'INPUT_FAILED', 'INPUT_TOO_LARGE',
})


def credential_source():
    expected = 'WindowsCredentialManager:Soul/Xhhemoing-Soul/model-api'
    return 'soul_windows_credential_manager' if os.environ.get('SOUL_CREDENTIAL_SOURCE') == expected else 'inherited_process_environment'


class StopRun(Exception):
    """A fixed metadata code, never endpoint text or source content."""


def write_json(path, value):
    with Path(path).open('w', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def transport_stop(dispatches, failures, streak):
    """D134: the fixed code that ends the run, with the thresholds of the main stack's dispatch policy."""
    if streak >= 3:
        return 'CONSECUTIVE_TRANSPORT_FAILURES'
    if dispatches >= 20 and 10 * failures > dispatches:
        return 'TRANSPORT_FAILURE_RATE'
    return None


def unanswered(value):
    """D134: the only failure that is sent again. The bridge reports a transport failure with no usage and no
    status, and soul-egress places it while connecting ("connect") or before a whole response head was read
    ("unknown"). A failure in the response phase is not one: the status line had arrived and is lost with the
    body, and it may have been a 401. Nor are bytes that came back and were not a response head.

    "unknown" cannot tell a connection that closed with nothing from one that closed part-way through the
    head, so a status line that was cut off is sent again too, until three in a row stop the run (N-13)."""
    error = value.get('error')
    return (value.get('ok') is False and value.get('code') == 'TRANSPORT_FAILED'
            and value.get('usage') is None and value.get('http_status') is None and isinstance(error, dict)
            and error.get('http_status') is None and error.get('status') is None
            and error.get('transport_phase') in ('connect', 'unknown')
            and error.get('transport_detail') not in ('http_parse', 'http_parse_status'))


class Budget:
    def __init__(self, maximum, ledger):
        if type(maximum) is not int or not 1 <= maximum <= AUTHOR_TOKEN_LIMIT:
            raise ValueError('INVALID_TOKEN_LIMIT')
        self.maximum, self.ledger = maximum, Path(ledger)
        self.used, self.reserved, self.stopped = 0, 0, False
        self.pending = {}
        # D134: `held` is every reservation of a dispatch that got no reply; it is never released.
        self.held = self.dispatches = self.transport_failures = self.consecutive_transport_failures = 0

    def record(self, value):
        with self.ledger.open('a', encoding='utf-8', newline='\n') as stream:
            stream.write(json.dumps(value, ensure_ascii=True, allow_nan=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())

    def stop(self, code):
        self.stopped = True
        self.record({'event': 'stop', 'code': code, 'used': self.used,
                     'reserved': self.reserved, 'held': self.held, 'max_tokens': self.maximum})
        raise StopRun(code)

    def reserve(self, case_id, operation, amount):
        if self.stopped:
            raise StopRun('RUN_ALREADY_STOPPED')
        if type(amount) is not int or amount <= 0 or (case_id, operation) in self.pending:
            self.stop('INVALID_RESERVATION')
        if self.used + self.held + self.reserved + amount > self.maximum:
            self.stop('TOKEN_LIMIT_BEFORE_DISPATCH')
        # Write/flush/sync succeeds before the caller is allowed to create the process.
        self.record({'event': 'dispatch_reserved', 'case_id': case_id,
                     'operation': operation, 'tokens': amount})
        self.pending[case_id, operation] = amount
        self.reserved += amount
        self.dispatches += 1

    def settle(self, case_id, operation, amount):
        reserved = self.pending.get((case_id, operation))
        if reserved is None or type(amount) is not int or amount < 0:
            self.stop('INVALID_USAGE')
        self.record({'event': 'result', 'case_id': case_id, 'operation': operation,
                     'tokens': amount})
        self.used += amount
        self.reserved -= self.pending.pop((case_id, operation))
        # D134: a reply whose usage came back ends a run of dispatches that got none.
        self.consecutive_transport_failures = 0
        if amount > reserved or self.used + self.held + self.reserved > self.maximum:
            self.stop('USAGE_EXCEEDED_RESERVATION')
        self.judge_transport()

    def transport_failed(self, case_id, operation):
        """D134: no reply came back. The whole reservation stays held; too many such dispatches stop the run."""
        amount = self.pending.get((case_id, operation))
        if amount is None:
            self.stop('INVALID_USAGE')
        # Write/flush/sync succeeds before the caller is allowed to wait and send the request again.
        self.record({'event': 'transport_failed', 'case_id': case_id, 'operation': operation,
                     'tokens': amount})
        self.reserved -= self.pending.pop((case_id, operation))
        self.held += amount
        self.transport_failures += 1
        self.consecutive_transport_failures += 1
        self.judge_transport()

    def judge_transport(self):
        """Judged once the outcome of a dispatch is in the ledger, answered or not, as the main stack does:
        an answered twentieth dispatch stops the run when more than a tenth before it got no reply."""
        code = transport_stop(self.dispatches, self.transport_failures, self.consecutive_transport_failures)
        if code:
            self.stop(code)


def settle_response(budget, case_id, operation, value):
    if not isinstance(value, dict):
        budget.stop('BRIDGE_FAILED')
    usage = value.get('usage')
    known_usage = (isinstance(usage, dict)
                   and all(type(usage.get(k)) is int and usage[k] >= 0
                           for k in ('prompt_tokens', 'completion_tokens')))
    # An invalid/degraded answer can still have incurred a known charge. Settle
    # that charge before stopping; missing usage retains the entire reservation.
    if known_usage:
        budget.settle(case_id, operation, usage['prompt_tokens'] + usage['completion_tokens'])
    if value.get('ok') is not True:
        code = value.get('code')
        if unanswered(value):
            # D134: nothing came back. Nothing is returned; Bridge.call sends the request again.
            budget.transport_failed(case_id, operation)
            return None
        budget.stop(code if isinstance(code, str) and code in BRIDGE_FAILURE_CODES else 'BRIDGE_FAILED')
    if not known_usage:
        budget.stop('USAGE_UNKNOWN')
    if value.get('degraded') is not None or value.get('source') == 'tone_template':
        budget.stop('DEGRADED_REPLY')
    if value.get('scoreable') is not True:
        budget.stop('UNSCORABLE_REPLY')
    if not isinstance(value.get('text'), str) or not value['text'].strip():
        budget.stop('REPLY_INVALID')
    return value['text']


def past_history(history, case):
    cutoff = _instant(case['occurred_at'])
    return [row for row in history if _instant(row['occurred_at']) < cutoff]


def read_jsonl(path):
    with Path(path).open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def validate_identifiers(value):
    if not isinstance(value, dict) or set(value) != {'names', 'accounts'}:
        raise ValueError('INVALID_IDENTIFIERS')
    for entries in value.values():
        if (not isinstance(entries, list) or len(entries) > 512
                or any(not isinstance(item, str) or not 1 <= len(item) <= 256
                       or item != item.strip() or not item.isprintable() for item in entries)):
            raise ValueError('INVALID_IDENTIFIERS')
    return {key: list(entries) for key, entries in value.items()}


def load_identifiers(filename):
    """Read only the explicitly supplied local table; never discover a source."""
    try:
        with Path(filename).open(encoding='utf-8-sig') as stream:
            text = stream.read(1024 * 1024 + 1)
        if len(text.encode('utf-8')) > 1024 * 1024:
            raise ValueError('INVALID_IDENTIFIERS')
        return validate_identifiers(json.loads(text, object_pairs_hook=_unique_object))
    except (OSError, UnicodeError, ValueError, BuildSetsError):
        raise ValueError('INVALID_IDENTIFIERS') from None


class Bridge:
    def __init__(self, binary, budget, folder, synthetic_endpoint=None, endpoint=None, identifiers=None, sleep=None):
        if endpoint and not synthetic_endpoint and identifiers is None:
            raise ValueError('IDENTIFIERS_REQUIRED')
        self.identifiers = validate_identifiers(
            identifiers if identifiers is not None else {'names': [], 'accounts': []})
        self.binary, self.budget, self.folder = str(Path(binary).resolve()), budget, Path(folder).resolve()
        self.synthetic_endpoint = synthetic_endpoint
        self.endpoint = endpoint
        self.credential_source = credential_source()
        self.count = 0
        self.sleep = sleep or time.sleep

    def invoke(self, request, dispatch):
        command = [self.binary, '--dispatch' if dispatch else '--prepare']
        if self.synthetic_endpoint:
            command += ['--synthetic-endpoint', self.synthetic_endpoint]
        elif self.endpoint:
            command += ['--endpoint', self.endpoint]
        try:
            result = subprocess.run(command, input=json.dumps(request, ensure_ascii=False),
                                    capture_output=True, encoding='utf-8', timeout=180)
            if result.returncode or len(result.stdout) > 4 * 1024 * 1024:
                self.budget.stop('BRIDGE_PROCESS_FAILED')
            return json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            self.budget.stop('BRIDGE_PROCESS_FAILED')

    def call(self, case, operation, material):
        # D134: a dispatch that got no reply is sent again unchanged after the cooldown, as a new numbered
        # request with a new preparation and reservation. Every other failure has already stopped the run.
        while (text := self.attempt(case, operation, material)) is None:
            self.sleep(TRANSPORT_COOLDOWN_SECONDS)
        return text

    def attempt(self, case, operation, material):
        if self.budget.stopped:
            raise StopRun('RUN_ALREADY_STOPPED')
        self.count += 1
        ident = f'{self.count:05d}'
        request = {'operation': operation, 'material': material,
                   'authorized_d124': True, 'completion_limit': 2048,
                   'id': f'replay-{ident}',
                   'audit_path': str(self.folder / 'bridge-audit.jsonl'),
                   'accounts': self.identifiers['accounts'], 'names': self.identifiers['names']}
        write_json(self.folder / f'{ident}-request.json', request)
        prepared = self.invoke(request, False)
        if not isinstance(prepared, dict) or prepared.get('ok') is not True:
            code = prepared.get('code') if isinstance(prepared, dict) else None
            self.budget.stop(code if isinstance(code, str) and code in BRIDGE_FAILURE_CODES
                             else 'PREPARATION_REFUSED')
        slot = f'{operation}-{ident}'
        self.budget.reserve(case['case_id'], slot, prepared.get('reservation_tokens'))
        value = self.invoke(request, True)
        write_json(self.folder / f'{ident}-response.json', value)
        return settle_response(self.budget, case['case_id'], slot, value)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--track', choices=['reply'], required=True)
    parser.add_argument('--variants', nargs='+', choices=['V0', 'V2'], required=True)
    parser.add_argument('--split', choices=['dev', 'test'], required=True)
    parser.add_argument('--sets-dir', required=True)
    parser.add_argument('--run-dir', required=True)
    parser.add_argument('--bridge', required=True)
    parser.add_argument('--identifiers', help='explicit local JSON names/accounts table; required for a real endpoint')
    parser.add_argument('--max-tokens', type=int, required=True)
    parser.add_argument('--calibrate', action='store_true')
    parser.add_argument('--calibration', help='passing calibration report for this dataset')
    parser.add_argument('--concurrency', type=int, choices=[1], default=1,
                        help='serial dispatch keeps stop decisions immediate (<=8)')
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument('--synthetic-endpoint', help='loopback only; engineering verification')
    destination.add_argument('--endpoint', help='explicit D124 endpoint; no built-in network default')
    args = parser.parse_args(argv)
    if args.endpoint and not args.identifiers:
        parser.error('--identifiers is required with --endpoint')
    budget = None
    folder = None
    try:
        identifiers = load_identifiers(args.identifiers) if args.identifiers else None
        folder = _output_path(args.run_dir)
        if not 1 <= args.max_tokens <= AUTHOR_TOKEN_LIMIT:
            raise ValueError('INVALID_TOKEN_LIMIT')
        cases = read_jsonl(Path(args.sets_dir) / f'{args.split}.jsonl')
        history = read_jsonl(Path(args.sets_dir) / 'history.jsonl')
        if not cases or len({r['case_id'] for r in cases}) != len(cases):
            raise ValueError('INVALID_CASES')
        folder.mkdir()
        budget = Budget(args.max_tokens, folder / 'ledger.jsonl')
        bridge = Bridge(args.bridge, budget, folder, args.synthetic_endpoint, args.endpoint, identifiers)
        from evaluation import PRIMARY_JUDGE, SECOND_JUDGE, calibrate, evaluate
        if args.calibrate:
            if args.split != 'dev':
                raise ValueError('CALIBRATE_DEV_ONLY')
            calibrate(cases, history, bridge, folder)
        else:
            if not args.calibration:
                raise ValueError('CALIBRATION_REQUIRED')
            with Path(args.calibration).open(encoding='utf-8') as stream:
                calibration = json.load(stream)
            if (calibration.get('passed') is not True
                    or calibration.get('human_controls_outside_context') is not True
                    or calibration.get('dev_case_ids') != [r['case_id'] for r in read_jsonl(Path(args.sets_dir) / 'dev.jsonl')]
                    or calibration.get('synthetic') != bool(args.synthetic_endpoint)):
                raise ValueError('CALIBRATION_NOT_APPLICABLE')
            if (calibration.get('primary_judge'), calibration.get('second_judge')) != (PRIMARY_JUDGE, SECOND_JUDGE):
                raise StopRun('CALIBRATION_MODEL_MISMATCH')
            evaluate(cases, history, args.variants, bridge, folder, args.split)
        write_json(folder / 'completion.json', {'status': 'completed', 'tokens': budget.used,
                                               'held': budget.held, 'dispatches': budget.dispatches,
                                               'transport_failures': budget.transport_failures,
                                               'max_tokens': budget.maximum,
                                               'credential_source': credential_source()})
        return 0
    except Exception as error:
        code = str(error) if isinstance(error, StopRun) else 'EVALUATION_INPUT_OR_RESULT_INVALID'
        if folder is not None and folder.is_dir():
            write_json(folder / 'completion.json', {'status': 'stopped', 'code': code,
                'tokens': budget.used if budget else None,
                'reserved': budget.reserved if budget else None,
                'held': budget.held if budget else None,
                'dispatches': budget.dispatches if budget else None,
                'transport_failures': budget.transport_failures if budget else None,
                'credential_source': credential_source()})
        sys.stderr.write(f'EVALUATION_STOPPED {code}\n')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
