"""MCP stdio adapter for an explicitly supplied, time-bounded local snapshot.

The four tools delegate to the Rust production bridge. There is no message
sender, task executor, shell tool, or direct HTTP client. Draft generation needs
--approved-egress and consumes the bridge's existing one-request approval.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import uuid

sys.dont_write_bytecode = True
from eval_common import (COMPLETION_LIMIT, ENDPOINT, GENERATOR, RUN_TOKEN_LIMIT, DispatchPolicy, EvalError, StopEgress,
                         FATAL_BRIDGE_ERRORS, bridge_failure, bridge_message, leaves_machine, prepare_request,
                         prepared_tokens, read_export, reads_ledger, refusal_reason, reserved_request, without_key)

TOOLS = [
    {'name': 'search_history', 'description': 'Read relevant history strictly before the snapshot cutoff.',
     'inputSchema': {'type': 'object', 'properties': {'query': {'type': 'string'}, 'contact_id': {'type': 'string'}}, 'additionalProperties': False}},
    {'name': 'get_person', 'description': 'Read observed message counts and source IDs; no inferred personal facts.',
     'inputSchema': {'type': 'object', 'properties': {'contact_id': {'type': 'string'}}, 'required': ['contact_id'], 'additionalProperties': False}},
    {'name': 'draft_reply', 'description': 'Generate a reply draft for one known source message; never send it.',
     'inputSchema': {'type': 'object', 'properties': {'target_message_id': {'type': 'string'}}, 'required': ['target_message_id'], 'additionalProperties': False}},
    {'name': 'propose_action', 'description': 'Return a proposal requiring owner approval; never execute it.',
     'inputSchema': {'type': 'object', 'properties': {'action': {'type': 'string'}, 'payload': {}}, 'required': ['action'], 'additionalProperties': False}},
]


class StdioBridge:
    def __init__(self, command, key_env, approved, identifiers, audit_path=None, dispatch_policy=None):
        self.command, self.key_env, self.approved = command, key_env, approved
        self.identifiers, self.stopped = identifiers, False
        self.audit_path = str(audit_path) if audit_path is not None else ''
        self.dispatch_policy = dispatch_policy
        self.fatal_code = None
        self.stop_reason = None

    def _fatal(self, code):
        self.fatal_code = code
        raise EvalError(code)

    def _stop(self, reason):
        self.stopped = True
        if self.stop_reason is None:
            self.stop_reason = reason
        raise StopEgress(self.stop_reason)

    def _exchange(self, request, environment=None):
        """One bridge process for one request; its answer and exit code."""
        try:
            completed = subprocess.run(self.command, input=json.dumps(request, ensure_ascii=False) + '\n',
                capture_output=True, text=True, encoding='utf-8', timeout=240, check=False, env=environment)
            response = json.loads(completed.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            raise EvalError('BRIDGE_PROTOCOL_ERROR') from None
        if not isinstance(response,dict):
            raise EvalError('BRIDGE_PROTOCOL_ERROR')
        unparsed = response.get('id') is None and response.get('ok') is False and (response.get('error') or {}).get('code') == 'invalid_request'
        if response.get('id') != request['id'] and not unparsed:
            raise EvalError('BRIDGE_PROTOCOL_ERROR')
        return response, completed.returncode, unparsed

    def _refuse(self, response):
        """Raise for an answer that is a refusal or an error, latching what must stop later requests."""
        failure = response.get('error') or {}
        reason = refusal_reason(failure)
        if reason is not None:
            self._stop(reason)
        if not response.get('ok'):
            fixed = bridge_failure(failure)
            if fixed in FATAL_BRIDGE_ERRORS:
                self.fatal_code = fixed
            raise EvalError(fixed)

    def call(self, operation, case, history, variant='V3+voice', tool=None, arguments=None):
        if self.stopped:
            raise StopEgress('EGRESS_STOPPED')
        if self.fatal_code:
            raise EvalError(self.fatal_code)
        request = {'id': case['case_id'], 'operation': operation, 'model': GENERATOR,
                   'audit_path': self.audit_path,
                   'endpoint': ENDPOINT, 'api_key_env': self.key_env, 'variant': variant,
                   'case': case, 'history': history, 'tool': tool, 'arguments': arguments or {},
                   'approval': {'confirmed': self.approved}, 'identifiers': self.identifiers}
        reservation = None
        if leaves_machine(operation, tool):
            if not (self.dispatch_policy and reads_ledger(self.dispatch_policy, self.audit_path)):
                # Nothing would hold tokens for this request, so it is not sent.
                self._fatal('DISPATCH_POLICY_REQUIRED')
            # Offline: the process gets no key and the request names no audit
            # file, so a bridge built before prepare existed cannot send it.
            response, exit_code, _ = self._exchange(prepare_request(request), without_key(self.key_env))
            tokens = prepared_tokens(response)
            if tokens is None:
                self._refuse(response)
                self._fatal('BRIDGE_PREPARE_INVALID')
            if exit_code:
                self._fatal('BRIDGE_EXIT_FAILED')
            reservation = uuid.uuid4().hex
            try:
                self.dispatch_policy.reserve(reservation, tokens)
            except StopEgress as stop:
                self._stop(str(stop))
            request = reserved_request(request, reservation, tokens)
        # A timeout raises here and keeps the hold: killing a wrapper does not
        # prove the bridge it started never wrote its dispatch line and sent.
        response, exit_code, unparsed = self._exchange(request)
        if reservation:
            self.dispatch_policy.release(reservation)
        failure = response.get('error') or {}
        if refusal_reason(failure) is None and reservation and response.get('completion_limit') != COMPLETION_LIMIT and not unparsed:
            # The bridge did not repeat the limit, so it did not apply it.
            self._fatal('BRIDGE_LIMIT_NOT_APPLIED')
        self._refuse(response)
        if exit_code:
            raise EvalError('BRIDGE_EXIT_FAILED')
        return response


class SnapshotServer:
    def __init__(self, bridge, history, cutoff, approved):
        self.bridge, self.cutoff, self.approved = bridge, cutoff, approved
        self.history = [dict(row) for row in history if row['timestamp'] < cutoff]
        self.sequence = 0

    def handle(self, message):
        ident, method = message.get('id'), message.get('method')
        if 'id' not in message:
            return None  # MCP initialized/cancelled notifications have no reply.
        if method == 'initialize':
            result = {'protocolVersion': '2024-11-05', 'capabilities': {'tools': {'listChanged': False}},
                      'serverInfo': {'name': 'soul-snapshot-capabilities', 'version': '0.1.0'}}
        elif method == 'ping':
            result = {}
        elif method == 'tools/list':
            result = {'tools': TOOLS}
        elif method == 'tools/call':
            params = message.get('params') or {}
            try:
                response = self._tool(params.get('name'), params.get('arguments') or {})
                result = {'content': [{'type': 'text', 'text': json.dumps(response, ensure_ascii=False)}], 'isError': False}
            except EvalError as failure:
                result = {'content': [{'type': 'text', 'text': str(failure)}], 'isError': True,
                          'stop_reason': getattr(self.bridge,'stop_reason',None),
                          'fatal_code': getattr(self.bridge,'fatal_code',None)}
        else:
            return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32601, 'message': 'Method not found'}}
        return {'jsonrpc': '2.0', 'id': ident, 'result': result}

    def _tool(self, name, arguments):
        if name not in {tool['name'] for tool in TOOLS} or not isinstance(arguments, dict):
            raise EvalError('INVALID_TOOL')
        self.sequence += 1
        case = {'case_id': 'mcp_' + str(self.sequence), 'contact_id': arguments.get('contact_id', ''),
                'as_of': self.cutoff, 'context': [], 'query': arguments.get('query', '')}
        history = self.history
        if name == 'draft_reply':
            if not self.approved:
                raise EvalError('EGRESS_APPROVAL_REQUIRED')
            target = next((row for row in history if row['message_id'] == arguments.get('target_message_id')), None)
            if target is None or target['is_owner']:
                raise EvalError('INVALID_DRAFT_TARGET')
            # Same-second messages have no provable order. Only the target and
            # strictly earlier messages can enter this draft's material.
            history = [row for row in history if row['timestamp'] < target['timestamp'] or row['message_id'] == target['message_id']]
            context = [row for row in history if row['contact_id'] == target['contact_id']]
            context.sort(key=lambda row: (row['timestamp'], row['message_id']))
            case.update(contact_id=target['contact_id'], as_of=target['timestamp'] + 1, context=context[-12:])
        return self.bridge.call('tool', case, history, tool=name, arguments=arguments)


def main():
    # MCP stdio is UTF-8 JSONL on every host. Windows' locale encoding and
    # PYTHONIOENCODING must not turn incoming bytes into surrogate characters
    # that fail when the same request is forwarded to the Rust bridge.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8', errors='strict')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', required=True, help='Explicit soul-import-v1 JSONL path; read only.')
    parser.add_argument('--cutoff', required=True, type=int, help='Exclusive Unix-second cutoff.')
    parser.add_argument('--bridge-command', required=True, help='JSON argv array for soul_eval_bridge.')
    parser.add_argument('--key-env', default='XHH_API_KEY')
    parser.add_argument('--identifiers', help='Explicit local names/accounts JSON dictionary.')
    parser.add_argument('--approved-egress', action='store_true')
    parser.add_argument('--audit-path', help='External local JSONL audit path required for any generation.')
    parser.add_argument('--token-limit', type=int, default=RUN_TOKEN_LIMIT,
                        help=f'Tokens this audit file may hold in all: every draft reserves before it is sent; default and maximum {RUN_TOKEN_LIMIT}.')
    args = parser.parse_args()
    if not 0 < args.token_limit <= RUN_TOKEN_LIMIT:
        raise EvalError('INVALID_DISPATCH_POLICY')
    command = json.loads(args.bridge_command)
    if not isinstance(command, list) or not command or any(not isinstance(part, str) for part in command):
        raise EvalError('INVALID_BRIDGE_COMMAND')
    identifiers = {'names': [], 'accounts': []}
    if args.identifiers:
        with Path(args.identifiers).open(encoding='utf-8-sig') as stream:
            identifiers = json.load(stream)
    history = [bridge_message(row) for row in read_export(args.snapshot)]
    if args.audit_path is None:
        # No audit file, so no draft can be sent; the local tools need neither.
        serve(SnapshotServer(StdioBridge(command, args.key_env, args.approved_egress, identifiers),
                             history, args.cutoff, args.approved_egress))
        return
    from run_lock import RunLock
    audit = Path(args.audit_path).absolute()
    # The policy counts what this process holds, so the audit file's folder
    # belongs to one process at a time.
    with RunLock(audit.parent):
        policy = DispatchPolicy([audit], token_limit=args.token_limit)
        serve(SnapshotServer(StdioBridge(command, args.key_env, args.approved_egress, identifiers, audit, policy),
                             history, args.cutoff, args.approved_egress))


def serve(server):
    for line in sys.stdin:
        try:
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError()
            response = server.handle(message)
        except (ValueError, TypeError, KeyError):
            response = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    try:
        main()
    except (EvalError, OSError, ValueError, KeyError, UnicodeError):
        print('MCP_SETUP_FAILED', file=sys.stderr)
        sys.exit(1)
