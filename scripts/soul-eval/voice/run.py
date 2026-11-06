"""D124 reply evaluation client. All model traffic goes through the Rust bridge."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from build_sets import BuildSetsError, _instant, _output_path, _unique_object

AUTHOR_TOKEN_LIMIT = 3_000_000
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


class Budget:
    def __init__(self, maximum, ledger):
        if type(maximum) is not int or not 1 <= maximum <= AUTHOR_TOKEN_LIMIT:
            raise ValueError('INVALID_TOKEN_LIMIT')
        self.maximum, self.ledger = maximum, Path(ledger)
        self.used, self.reserved, self.stopped = 0, 0, False
        self.pending = {}

    def record(self, value):
        with self.ledger.open('a', encoding='utf-8', newline='\n') as stream:
            stream.write(json.dumps(value, ensure_ascii=True, allow_nan=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())

    def stop(self, code):
        self.stopped = True
        self.record({'event': 'stop', 'code': code, 'used': self.used,
                     'reserved': self.reserved, 'max_tokens': self.maximum})
        raise StopRun(code)

    def reserve(self, case_id, operation, amount):
        if self.stopped:
            raise StopRun('RUN_ALREADY_STOPPED')
        if type(amount) is not int or amount <= 0 or (case_id, operation) in self.pending:
            self.stop('INVALID_RESERVATION')
        if self.used + self.reserved + amount > self.maximum:
            self.stop('TOKEN_LIMIT_BEFORE_DISPATCH')
        # Write/flush/sync succeeds before the caller is allowed to create the process.
        self.record({'event': 'dispatch_reserved', 'case_id': case_id,
                     'operation': operation, 'tokens': amount})
        self.pending[case_id, operation] = amount
        self.reserved += amount

    def settle(self, case_id, operation, amount):
        reserved = self.pending.get((case_id, operation))
        if reserved is None or type(amount) is not int or amount < 0:
            self.stop('INVALID_USAGE')
        self.record({'event': 'result', 'case_id': case_id, 'operation': operation,
                     'tokens': amount})
        self.used += amount
        self.reserved -= self.pending.pop((case_id, operation))
        if amount > reserved or self.used + self.reserved > self.maximum:
            self.stop('USAGE_EXCEEDED_RESERVATION')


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
    def __init__(self, binary, budget, folder, synthetic_endpoint=None, endpoint=None, identifiers=None):
        if endpoint and not synthetic_endpoint and identifiers is None:
            raise ValueError('IDENTIFIERS_REQUIRED')
        self.identifiers = validate_identifiers(
            identifiers if identifiers is not None else {'names': [], 'accounts': []})
        self.binary, self.budget, self.folder = str(Path(binary).resolve()), budget, Path(folder).resolve()
        self.synthetic_endpoint = synthetic_endpoint
        self.endpoint = endpoint
        self.credential_source = credential_source()
        self.count = 0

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
                                               'max_tokens': budget.maximum,
                                               'credential_source': credential_source()})
        return 0
    except Exception as error:
        code = str(error) if isinstance(error, StopRun) else 'EVALUATION_INPUT_OR_RESULT_INVALID'
        if folder is not None and folder.is_dir():
            write_json(folder / 'completion.json', {'status': 'stopped', 'code': code,
                'tokens': budget.used if budget else None,
                'reserved': budget.reserved if budget else None,
                'credential_source': credential_source()})
        sys.stderr.write(f'EVALUATION_STOPPED {code}\n')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
