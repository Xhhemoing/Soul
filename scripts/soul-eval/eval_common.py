"""Shared local data handling and the only transport: production Rust bridge.

No HTTP implementation or production drafting prompt lives in this harness.
Private files must stay outside the Git worktree. Keys remain in the bridge's
inherited environment and are never serialized in requests or error messages.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import threading
from dispatch_policy import DispatchPolicy

ENDPOINT = 'https://api.xhh.cloudns.be/v1'
GENERATOR = 'gpt-6.1-sol'
JUDGE = 'gpt-6-sol'
REPO = Path(__file__).resolve().parents[2]
FIXED_BRIDGE_ERRORS = frozenset(('INVALID_REQUEST', 'UNKNOWN_OPERATION', 'UNKNOWN_TOOL', 'UNKNOWN_EVALUATION_TASK',
    'INVALID_ENDPOINT', 'ORIGIN_NOT_AUTHORIZED', 'INVALID_VARIANT', 'INVALID_KEY_ENVIRONMENT_NAME',
    'KEY_ENVIRONMENT_MISSING', 'INVALID_KEY', 'INVALID_RESPONSE', 'EMPTY_RESPONSE', 'INVALID_CITATION',
    'UNRESOLVABLE_CITATION', 'CREDENTIAL_ECHO_REFUSED', 'NOT_CONFIGURED', 'TRANSPORT_FAILED',
    'AUDIT_UNAVAILABLE', 'AUDIT_WRITE_FAILED'))
FATAL_BRIDGE_ERRORS = frozenset('BRIDGE_' + code for code in FIXED_BRIDGE_ERRORS if code not in
    ('INVALID_RESPONSE', 'EMPTY_RESPONSE', 'INVALID_CITATION', 'UNRESOLVABLE_CITATION'))


class EvalError(Exception):
    """Only fixed codes are exposed to the console."""


class StopEgress(EvalError):
    pass


def models():
    return {'generator': GENERATOR, 'judge': JUDGE}


def require_models(value, code):
    # Never default missing models: older results may come from a banned judge.
    if value.get('models') != models():
        raise EvalError(code)


def require_conditions_models(records, code):
    for record in records:
        for condition in record.get('conditions', {}).values():
            require_models(condition.get('source', {}), code)


def refusal_reason(error):
    """Classify bridge refusal metadata into a fixed stop reason, or None.

    Keep status/alias precedence identical for the evaluation and MCP adapters.
    Only the two existing E1 reason codes may refine an approval refusal.
    """
    status = error.get('http_status', error.get('status'))
    code = str(error.get('code', '')).upper()
    if status == 401 or code in ('HTTP_401', 'UNAUTHORIZED'):
        return 'HTTP_401'
    if status == 403 or code == 'HTTP_403':
        return 'HTTP_403'
    if code in ('APPROVAL_DENIED', 'APPROVAL_REQUIRED', 'GENERATION_REFUSED', 'STOPPED_AFTER_REFUSAL'):
        if code == 'GENERATION_REFUSED' and error.get('reason_code') in ('E1_CROSS_ORIGIN_REDIRECT', 'E1_RESPONSE_TOO_LARGE'):
            return error['reason_code']
        return 'APPROVAL_DENIED'
    return None


def message_timestamp(message):
    value = message['occurred_at']
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise EvalError('TIMEZONE_REQUIRED')
    return parsed.timestamp()


def source_id(message):
    return message.get('_source_id', message['conversation_id'] + '#' + message['id'])


def anonymous_index(index):
    result = ''
    while True:
        result = chr(97 + index % 26) + result
        index = index // 26 - 1
        if index < 0:
            return result


def source_map(rows):
    return [{'source_id': row['_source_id'], 'contact_id': row['_contact_id'],
             'conversation_id': row['conversation_id'], 'message_id': row['id'],
             'occurred_at': row['occurred_at']} for row in rows]


def read_export(path):
    with Path(path).open(encoding='utf-8-sig') as stream:
        lines = [json.loads(line) for line in stream if line.strip()]
    if not lines or lines[0].get('format') != 'soul-import-v1' or lines[0].get('version') != 1:
        raise EvalError('INVALID_IMPORT_HEADER')
    return normalize_messages(lines[1:])


def normalize_messages(rows):
    seen, scopes, normalized = set(), {}, []
    for row in rows:
        if row.get('type') != 'message' or any(not isinstance(row.get(key), str) or not row[key] for key in
                ('id', 'occurred_at', 'sender_scope', 'conversation_id', 'sender_id', 'text')):
            raise EvalError('INVALID_IMPORT_MESSAGE')
        if row['sender_scope'] not in ('self', 'third_party'):
            raise EvalError('INVALID_SENDER_SCOPE')
        key = (row['conversation_id'], row['id'])
        if key in seen:
            raise EvalError('DUPLICATE_SOURCE_ID')
        seen.add(key)
        if row['sender_id'] in scopes and scopes[row['sender_id']] != row['sender_scope']:
            raise EvalError('SENDER_SCOPE_CONFLICT')
        scopes[row['sender_id']] = row['sender_scope']
        message_timestamp(row)
        normalized.append(dict(row))
    normalized.sort(key=lambda row: (message_timestamp(row), row['conversation_id'], row['id']))
    contacts = {contact: 'c_' + anonymous_index(index) for index, contact in enumerate(sorted({row['conversation_id'] for row in normalized}))}
    speakers = {speaker: 's_' + anonymous_index(index) for index, speaker in enumerate(sorted({row['sender_id'] for row in normalized}))}
    for index, row in enumerate(normalized):
        row['_source_id'] = 'm_' + anonymous_index(index)
        row['_contact_id'] = contacts[row['conversation_id']]
        row['_speaker_id'] = speakers[row['sender_id']]
    return normalized


def bridge_message(row):
    timestamp = message_timestamp(row)
    if timestamp != int(timestamp):
        raise EvalError('SUBSECOND_TIME_UNSUPPORTED')
    return {'message_id': source_id(row), 'contact_id': row.get('_contact_id', row['conversation_id']),
            'timestamp': int(timestamp), 'is_owner': row['sender_scope'] == 'self', 'text': row['text']}


def safe_history(rows, case):
    if any('_source_id' not in row for row in rows):
        rows = normalize_messages(rows)
    excluded = set(case.get('reference_ids', []))
    return [bridge_message(row) for row in rows
            if message_timestamp(row) < case['as_of'] and source_id(row) not in excluded]


def project_case(case, history):
    """Rust Case projection: only time-safe production messages, never gold."""
    wanted = set()
    for turn in case.get('context', []):
        wanted.update(turn.get('message_ids', []))
        if isinstance(turn.get('message_id'), str):
            wanted.add(turn['message_id'])
    projected = {'case_id': case['case_id'], 'contact_id': case['contact_id'], 'as_of': case['as_of'],
                 'context': [message for message in history if message['message_id'] in wanted and message['timestamp'] < case['as_of']]}
    query = case.get('question', case.get('query'))
    if isinstance(query, str):
        projected['query'] = query
    return projected

def private_directory(path):
    original = Path(path).absolute()
    if str(original).startswith('\\\\'):
        raise EvalError('NETWORK_OUTPUT_FORBIDDEN')
    for part in (original, *original.parents):
        if part.exists() or part.is_symlink():
            details = part.lstat()
            if part.is_symlink() or getattr(details, 'st_file_attributes', 0) & 0x400:
                raise EvalError('REPARSE_OUTPUT_FORBIDDEN')
    target = original.resolve()
    if os.name == 'nt':
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(target.anchor)) != 3:
            raise EvalError('OUTPUT_REQUIRES_LOCAL_FIXED_DRIVE')
    if target == REPO or REPO in target.parents:
        raise EvalError('PRIVATE_OUTPUT_MUST_BE_OUTSIDE_REPOSITORY')
    target.mkdir(parents=True, exist_ok=True)
    return target


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


def write_jsonl(path, rows):
    with Path(path).open('x', encoding='utf-8', newline='\n') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')


def parse_json_text(text):
    text = text.strip()
    if text.startswith('```') and text.endswith('```'):
        text = '\n'.join(text.splitlines()[1:-1])
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        raise EvalError('INVALID_MODEL_JSON') from None


class Bridge:
    def __init__(self, command, key_env, approved=False, timeout=240, identifiers=None, audit_path=None, dispatch_policy=None,
                 stop_on_first_transport_failure=False):
        if not approved:
            raise EvalError('EGRESS_APPROVAL_REQUIRED')
        if not command or not all(isinstance(part, str) for part in command):
            raise EvalError('INVALID_BRIDGE_COMMAND')
        if not os.environ.get(key_env):
            raise EvalError('KEY_ENV_UNAVAILABLE')
        self.command, self.key_env, self.timeout = command, key_env, timeout
        self.audit_path = str(audit_path) if audit_path is not None else ''
        self.dispatch_policy = dispatch_policy
        self.stop_on_first_transport_failure = stop_on_first_transport_failure
        self.identifiers = identifiers or {'names': [], 'accounts': []}
        if not isinstance(self.identifiers, dict) or any(not isinstance(self.identifiers.get(key), list) or
                any(not isinstance(value, str) or not value for value in self.identifiers[key]) for key in ('names', 'accounts')):
            raise EvalError('INVALID_IDENTIFIER_DICTIONARY')
        self.stopped = threading.Event()
        self.stop_reason = None
        self.fatal_code = None
        self._start_lock = threading.Lock()

    def _fail_closed(self, code):
        with self._start_lock:
            self.fatal_code = self.fatal_code or code
        raise EvalError(code)

    def call(self, operation, case, history, variant='V2', payload=None, model=None, tool=None, arguments=None):
        request = {'id': case['case_id'], 'operation': operation, 'model': model or GENERATOR,
                   'audit_path': self.audit_path,
                   'endpoint': ENDPOINT, 'api_key_env': self.key_env, 'variant': variant,
                   'case': case, 'history': history, 'approval': {'confirmed': True},
                   'identifiers': self.identifiers}
        if tool is not None:
            request['tool'] = tool
            request['arguments'] = arguments or {}
        if payload is not None:
            request['payload'] = payload
        # Serialize process creation with latching. Already in-flight requests may
        # finish after 401; no further subprocess/request is started afterwards.
        while True:
            with self._start_lock:
                if self.stopped.is_set():
                    raise StopEgress('EGRESS_STOPPED')
                if self.fatal_code:
                    raise EvalError(self.fatal_code)
            if self.dispatch_policy:
                try:
                    self.dispatch_policy.before_dispatch()
                except StopEgress as error:
                    with self._start_lock:
                        self.stop_reason = str(error)
                        self.stopped.set()
                    raise
            with self._start_lock:
                if self.stopped.is_set():
                    raise StopEgress('EGRESS_STOPPED')
                if self.fatal_code:
                    raise EvalError(self.fatal_code)
                if self.dispatch_policy:
                    try:
                        stats = self.dispatch_policy.before_dispatch(wait=False)
                    except StopEgress as error:
                        self.stop_reason = str(error)
                        self.stopped.set()
                        raise
                    if stats['cooldown_remaining_seconds']:
                        continue
                try:
                    process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                               stderr=subprocess.PIPE, text=True, encoding='utf-8')
                except OSError:
                    self.fatal_code = 'BRIDGE_START_FAILED'
                    raise EvalError(self.fatal_code) from None
                break
        try:
            stdout, _ = process.communicate(json.dumps(request, ensure_ascii=False) + '\n', timeout=self.timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            self._fail_closed('BRIDGE_TIMEOUT')
        try:
            responses = [json.loads(line) for line in stdout.splitlines() if line.strip()]
            response = responses[0] if len(responses) == 1 else None
            if not isinstance(response, dict):
                raise ValueError()
            invalid_envelope = response.get('id') is None and response.get('ok') is False and (response.get('error') or {}).get('code') == 'invalid_request'
            if response.get('id') != request['id'] and not invalid_envelope:
                raise ValueError()
        except (ValueError, TypeError):
            self._fail_closed('BRIDGE_PROTOCOL_ERROR')
        error = response.get('error') or {}
        status = error.get('http_status', error.get('status'))
        code = str(error.get('code', '')).upper()
        reason = refusal_reason(error)
        if self.dispatch_policy:
            with self._start_lock:
                try:
                    stats = self.dispatch_policy.snapshot()
                except EvalError:
                    # Preserve an earlier validated ledger stop before a
                    # refusal from this already finished response.
                    latched = self.stop_reason or self.dispatch_policy.stop_reason or reason
                    if latched is not None:
                        self.stop_reason = latched
                        self.stopped.set()
                    raise
                if stats['stop_reason']:
                    self.stop_reason = self.stop_reason or stats['stop_reason']
                    self.stopped.set()
        if reason is not None:
            with self._start_lock:
                if self.stop_reason is None:
                    self.stop_reason = reason
                self.stopped.set()
            raise StopEgress(reason)
        if not response.get('ok'):
            fixed = 'BRIDGE_' + code if code in FIXED_BRIDGE_ERRORS else ('BRIDGE_HTTP_' + str(status) if type(status) is int and 400 <= status <= 599 else 'BRIDGE_REQUEST_FAILED')
            if fixed in FATAL_BRIDGE_ERRORS and not (fixed == 'BRIDGE_TRANSPORT_FAILED' and self.dispatch_policy is not None
                                                     and not self.stop_on_first_transport_failure):
                with self._start_lock:
                    self.fatal_code = fixed
            raise EvalError(fixed)
        if process.returncode:
            self._fail_closed('BRIDGE_EXIT_FAILED')
        return response

    def judge(self, task, data, case, history, rubric, variant='V2'):
        response = self.call('judge', case, history, variant=variant, payload={'task': task, 'data': data, 'rubric': rubric}, model=JUDGE)
        return parse_json_text(response.get('text', ''))

    def select_context(self, case, history, condition='C12+R'):
        if condition != 'C12+R':
            raise EvalError('INVALID_CONTEXT_CONDITION')
        response = self.call('context_select', case, history, variant='V3', payload={'condition': condition})
        result = response.get('result')
        if not isinstance(result, dict) or not isinstance(result.get('context'), list) or not isinstance(result.get('retrieved_ids'), list):
            self._fail_closed('BRIDGE_INVALID_CONTEXT_SELECTION')
        return result
