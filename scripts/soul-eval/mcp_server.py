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

sys.dont_write_bytecode = True
from eval_common import (ENDPOINT, GENERATOR, EvalError, StopEgress, FIXED_BRIDGE_ERRORS,
                         FATAL_BRIDGE_ERRORS, bridge_message, read_export)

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
    def __init__(self, command, key_env, approved, identifiers, audit_path=None):
        self.command, self.key_env, self.approved = command, key_env, approved
        self.identifiers, self.stopped = identifiers, False
        self.audit_path = str(audit_path) if audit_path is not None else ''
        self.fatal_code = None
        self.stop_reason = None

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
        try:
            completed = subprocess.run(self.command, input=json.dumps(request, ensure_ascii=False) + '\n',
                capture_output=True, text=True, encoding='utf-8', timeout=240, check=False)
            response = json.loads(completed.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            raise EvalError('BRIDGE_PROTOCOL_ERROR') from None
        if not isinstance(response,dict):
            raise EvalError('BRIDGE_PROTOCOL_ERROR')
        invalid_envelope = response.get('id') is None and response.get('ok') is False and (response.get('error') or {}).get('code') == 'invalid_request'
        if response.get('id') != request['id'] and not invalid_envelope:
            raise EvalError('BRIDGE_PROTOCOL_ERROR')
        failure = response.get('error') or {}
        status = failure.get('http_status',failure.get('status'))
        code = str(failure.get('code','')).upper()
        if status == 401 or code in ('UNAUTHORIZED','HTTP_401','APPROVAL_DENIED',
                'APPROVAL_REQUIRED','GENERATION_REFUSED','STOPPED_AFTER_REFUSAL'):
            self.stopped = True
            if self.stop_reason is None:
                self.stop_reason = 'HTTP_401' if status == 401 or '401' in code or code == 'UNAUTHORIZED' else 'APPROVAL_DENIED'
            raise StopEgress(self.stop_reason)
        if not response.get('ok'):
            fixed = 'BRIDGE_' + code if code in FIXED_BRIDGE_ERRORS else (
                'BRIDGE_HTTP_' + str(status) if type(status) is int and 400 <= status <= 599 else 'BRIDGE_REQUEST_FAILED')
            if fixed in FATAL_BRIDGE_ERRORS:
                self.fatal_code = fixed
            raise EvalError(fixed)
        if completed.returncode:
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
    args = parser.parse_args()
    command = json.loads(args.bridge_command)
    if not isinstance(command, list) or not command or any(not isinstance(part, str) for part in command):
        raise EvalError('INVALID_BRIDGE_COMMAND')
    identifiers = {'names': [], 'accounts': []}
    if args.identifiers:
        with Path(args.identifiers).open(encoding='utf-8-sig') as stream:
            identifiers = json.load(stream)
    history = [bridge_message(row) for row in read_export(args.snapshot)]
    server = SnapshotServer(StdioBridge(command, args.key_env, args.approved_egress, identifiers, args.audit_path),
                            history, args.cutoff, args.approved_egress)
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
