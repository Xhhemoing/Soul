"""Real Rust bridge + synthetic loopback only; never contacts an external model."""
import http.server
import json
import os
import socket
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

BRIDGE = Path(__file__).resolve().parents[2] / 'target/debug/examples/soul_eval_bridge.exe'
BASE = Path(tempfile.gettempdir())


class BridgeAuditTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix='soul-audit-synthetic-', dir=BASE)
        self.addCleanup(self.folder.cleanup)
        self.audit = Path(self.folder.name) / 'dispatch.jsonl'

    def records(self):
        if not self.audit.exists():
            return []
        return [json.loads(line) for line in self.audit.read_text(encoding='utf-8').splitlines()]

    def request(self, endpoint, approved=True):
        return {'id': 'synthetic-audit-1', 'operation': 'judge', 'model': 'gpt-6-sol',
                'endpoint': endpoint, 'api_key_env': 'SYNTHETIC_AUDIT_KEY',
                'audit_path': str(self.audit), 'approval': {'confirmed': approved},
                'case': {'as_of': 10, 'context': []}, 'history': [],
                'payload': {'task': 'verify_qa_answer', 'data': {'text': '合成材料'}, 'rubric': '仅合成'}}

    def call(self, request, key=True):
        with patch.dict(os.environ):
            os.environ.pop('SYNTHETIC_AUDIT_KEY', None)
            if key:
                os.environ['SYNTHETIC_AUDIT_KEY'] = 'synthetic-only'
            result = subprocess.run([str(BRIDGE)], input=json.dumps(request, ensure_ascii=False) + '\n',
                                    text=True, encoding='utf-8', capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        return json.loads(result.stdout)

    def conversation(self, endpoint, **fields):
        """A synthetic exchange for the operations that compose a body from messages."""
        def messages(prefix, start, lines):
            return [{'message_id': f'{prefix}_{index}', 'contact_id': 'synthetic-contact', 'timestamp': start + index,
                     'is_owner': owner, 'text': text} for index, (owner, text) in enumerate(lines)]
        return {'id': 'synthetic-audit-2', 'model': 'gpt-6.1-sol', 'endpoint': endpoint,
                'api_key_env': 'SYNTHETIC_AUDIT_KEY', 'audit_path': str(self.audit), 'approval': {'confirmed': True},
                'history': messages('earlier', 1, [(False, '合成甲问周末有空吗'), (True, '有空呀'), (True, '周六可以')]),
                'case': {'contact_id': 'synthetic-contact', 'as_of': 20, 'query': '周六的饭局定在几点',
                         'context': messages('now', 10, [(False, '周六一起吃饭吗'), (True, '好呀'), (False, '那就六点')])}} | fields

    def prepared(self, request, limit=2048):
        """Ask offline, with no key in the environment, what this request must hold."""
        offline = {name: value for name, value in request.items() if name not in ('audit_path', 'api_key_env')}
        answer = self.call(offline | {'prepare': True, 'completion_limit': limit}, key=False)
        self.assertEqual((True, True, False, limit), (answer.get('ok'), answer.get('prepared'),
                                                      answer.get('dispatched'), answer.get('completion_limit')), answer)
        return answer['reservation_tokens']

    def reserved(self, request, limit=2048, spare=0):
        """The request as a runner sends it: with a limit and a hold that covers it."""
        return request | {'completion_limit': limit,
                          'reservation': {'id': 'synthetic-r-0', 'tokens': self.prepared(request, limit) + spare}}

    def serve(self, status):
        observed = []
        audit = self.audit
        bodies = self.bodies = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                bodies.append(self.rfile.read(int(self.headers['Content-Length'])))
                records = [json.loads(line) for line in audit.read_text(encoding='utf-8').splitlines()] if audit.exists() else []
                observed.append(records)
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'choices': [{'message': {'content': '{"supported":true}'}}],
                    'usage': {'prompt_tokens': 3, 'completion_tokens': 2, 'total_tokens': 5,
                              'untrusted_field': 'SHOULD_NEVER_ENTER_AUDIT'}}).encode())

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_port}', observed

    def test_dispatch_is_durable_before_http_and_usage_is_allowlisted(self):
        endpoint, observed = self.serve(200)
        result = self.call(self.reserved(self.request(endpoint)))
        self.assertTrue(result['ok'])
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0][0]['event'], 'dispatch')
        self.assertTrue(observed[0][0]['dispatch_intent'])
        self.assertFalse(observed[0][0]['dispatched'])
        self.assertIsNone(observed[0][0]['http_status'])
        final = self.records()[-1]
        self.assertEqual(final['http_status'], 200)
        self.assertTrue(final['dispatched'])
        self.assertEqual(final['usage']['total_tokens'], 5)
        self.assertIn('elapsed_ms', final)
        self.assertIsInstance(final['elapsed_ms'], int)
        self.assertGreaterEqual(final['elapsed_ms'], 0)
        self.assertIsNone(final['transport_type'])
        self.assertIsNone(final['transport_phase'])
        self.assertNotIn('SHOULD_NEVER_ENTER_AUDIT', self.audit.read_text(encoding='utf-8'))
        self.assertNotIn('合成材料', self.audit.read_text(encoding='utf-8'))

    def test_401_is_recorded_with_raw_status_after_pre_dispatch_count(self):
        endpoint, observed = self.serve(401)
        result = self.call(self.reserved(self.request(endpoint)))
        self.assertEqual(result['error']['http_status'], 401)
        self.assertEqual(observed[0][0]['event'], 'dispatch')
        final = self.records()[-1]
        self.assertEqual((final['http_status'], final['code']), (401, 'http_status'))

    def test_approval_refusal_is_not_counted_as_a_dispatch(self):
        endpoint, observed = self.serve(200)
        # Approval is all this request lacks: its limit and its hold are in order.
        result = self.call(self.reserved(self.request(endpoint)) | {'approval': {'confirmed': False}})
        self.assertEqual(result['error']['code'], 'approval_required')
        self.assertEqual(observed, [])
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(self.records()[0]['code'], 'approval_required')
        self.assertFalse(self.records()[0]['dispatched'])
        self.assertIn('elapsed_ms', self.records()[0])
        self.assertIsNone(self.records()[0]['elapsed_ms'])

    def test_connection_refusal_records_only_allowlisted_type_and_elapsed_time(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        result = self.call(self.reserved(self.request(f'http://127.0.0.1:{port}')))
        self.assertEqual(result['error']['code'], 'transport_failed')
        self.assertIn('transport_type', result['error'])
        self.assertEqual(result['error']['transport_type'], 'connect')
        self.assertIn('transport_phase', result['error'])
        self.assertEqual(result['error']['transport_phase'], 'connect')
        dispatch, final = self.records()
        self.assertEqual(dispatch['event'], 'dispatch')
        self.assertIsNone(dispatch['elapsed_ms'])
        self.assertEqual(final['event'], 'result')
        self.assertEqual(final['transport_type'], 'connect')
        self.assertEqual(final['transport_phase'], 'connect')
        self.assertIsInstance(final['elapsed_ms'], int)
        self.assertGreaterEqual(final['elapsed_ms'], 0)
        self.assertEqual(result['elapsed_ms'], final['elapsed_ms'])
        audit_text = self.audit.read_text(encoding='utf-8')
        for private in ['合成材料', 'synthetic-only', 'verify_qa_answer']:
            self.assertNotIn(private, audit_text)

    def test_a_reserved_request_sends_its_limit_and_holds_every_byte_it_sent(self):
        endpoint, observed = self.serve(200)
        request = self.request(endpoint)
        held = self.prepared(request)
        # Prepare is offline: nothing reached the server and no audit file exists.
        self.assertEqual(([], False), (self.bodies, self.audit.exists()))
        result = self.call(request | {'completion_limit': 2048, 'reservation': {'id': 'synthetic-r-1', 'tokens': held}})
        # The answer repeats the limit; a bridge that does not know the field would not.
        self.assertEqual((True, 2048), (result['ok'], result.get('completion_limit')), result)
        self.assertEqual(len(self.bodies), 1)
        self.assertEqual(json.loads(self.bodies[0])['max_completion_tokens'], 2048)
        self.assertEqual(held, len(self.bodies[0]) + 2048 + 65536)
        # The line that is durable before the request leaves already says what is held.
        self.assertEqual(('dispatch', 'synthetic-r-1', held),
                         (observed[0][0]['event'], observed[0][0].get('reservation_id'), observed[0][0].get('reserved_tokens')))
        dispatch, final = self.records()
        self.assertEqual(dispatch, observed[0][0])
        # The result line pairs with it by request id and brings the usage that replaces the hold.
        self.assertEqual(('result', dispatch['request_id'], 5),
                         (final['event'], final['request_id'], final['usage']['total_tokens']))
        self.assertNotIn('reserved_tokens', final)

    def test_a_reserved_request_that_fails_in_transport_leaves_its_hold_in_the_ledger(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        # Nothing listens on this port, and prepare answers anyway: it opens no connection.
        request = self.request(f'http://127.0.0.1:{port}')
        held = self.prepared(request)
        result = self.call(request | {'completion_limit': 2048, 'reservation': {'id': 'synthetic-r-2', 'tokens': held}})
        self.assertEqual(('transport_failed', 2048), (result['error']['code'], result.get('completion_limit')))
        dispatch, final = self.records()
        self.assertEqual(('dispatch', 'synthetic-r-2', held),
                         (dispatch['event'], dispatch.get('reservation_id'), dispatch.get('reserved_tokens')))
        # No usage came back, so the dispatch line's hold is all the ledger knows about this request.
        self.assertEqual(('result', dispatch['request_id'], None), (final['event'], final['request_id'], final['usage']))

    def test_every_operation_that_leaves_holds_the_bytes_of_its_own_body(self):
        endpoint, _ = self.serve(200)
        for name, fields in (
            ('draft without voice', {'operation': 'draft', 'variant': 'V3'}),
            ('draft with voice', {'operation': 'draft', 'variant': 'V3+voice'}),
            ('draft V2', {'operation': 'draft', 'variant': 'V2'}),
            ('draft through the tool', {'operation': 'tool', 'tool': 'draft_reply', 'variant': 'V2+voice'}),
            ('chat', {'operation': 'chat'}),
            ('agent', {'operation': 'agent'}),
        ):
            with self.subTest(name):
                request = self.conversation(endpoint, **fields)
                # Prepare and dispatch are two processes; the second must send what the first counted.
                held = self.prepared(request, limit=1024)
                result = self.call(request | {'completion_limit': 1024,
                                              'reservation': {'id': 'synthetic-r-5', 'tokens': held}})
                self.assertTrue(result['ok'], result)
                self.assertEqual(json.loads(self.bodies[-1])['max_completion_tokens'], 1024)
                self.assertEqual(held, len(self.bodies[-1]) + 1024 + 65536)
        # Chat and agent compose the same body; the others all differ, so one operation's count fits no other.
        self.assertEqual(len({len(body) for body in self.bodies}), 5, [len(body) for body in self.bodies])

    def test_a_request_may_hold_more_than_it_needs_and_the_ledger_records_what_it_held(self):
        endpoint, _ = self.serve(200)
        request = self.request(endpoint)
        held = self.prepared(request) + 1000
        result = self.call(request | {'completion_limit': 2048, 'reservation': {'id': 'synthetic-r-4', 'tokens': held}})
        self.assertTrue(result['ok'], result)
        self.assertEqual(('dispatch', held), (self.records()[0]['event'], self.records()[0]['reserved_tokens']))

    def test_a_request_that_does_not_hold_enough_is_refused_before_the_key_and_the_socket(self):
        endpoint, _ = self.serve(200)
        request = self.request(endpoint)
        held = self.prepared(request)
        for name, extra, code in (
            ('one token short', {'completion_limit': 2048, 'reservation': {'id': 'synthetic-r-3', 'tokens': held - 1}},
             'reservation_insufficient'),
            ('held for a smaller limit', {'completion_limit': 4096, 'reservation': {'id': 'synthetic-r-3', 'tokens': held}},
             'reservation_insufficient'),
            ('limit without a reservation', {'completion_limit': 2048}, 'reservation_required'),
            ('reservation without a limit', {'reservation': {'id': 'synthetic-r-3', 'tokens': held}},
             'completion_limit_required'),
            ('neither a limit nor a reservation', {}, 'completion_limit_required'),
            ('reservation id carrying prose', {'completion_limit': 2048, 'reservation': {'id': '合成 材料', 'tokens': held}},
             'invalid_reservation'),
        ):
            with self.subTest(name):
                self.audit = Path(self.folder.name) / f'{code}-{len(name)}.jsonl'
                # No key is in the environment: reaching the key would answer key_environment_missing.
                result = self.call(request | {'audit_path': str(self.audit)} | extra, key=False)
                self.assertEqual((code, extra.get('completion_limit')), (result['error']['code'], result.get('completion_limit')))
                records = self.records()
                self.assertEqual([('refused', False, code)],
                                 [(record['event'], record['dispatched'], record['code']) for record in records])
                self.assertNotIn('reservation_id', records[0])
                self.assertNotIn('reserved_tokens', records[0])
                self.assertNotIn('合成', self.audit.read_text(encoding='utf-8'))
        self.assertEqual(self.bodies, [])

    def test_prepare_that_names_an_audit_file_or_a_key_is_refused_and_writes_nothing(self):
        endpoint, _ = self.serve(200)
        request = self.request(endpoint)
        for name, dropped in (('audit file', 'api_key_env'), ('key', 'audit_path')):
            with self.subTest(name):
                offline = {field: value for field, value in request.items() if field != dropped}
                result = self.call(offline | {'prepare': True, 'completion_limit': 2048})
                self.assertEqual(result.get('error', {}).get('code'), 'invalid_prepare_request', result)
        self.assertEqual(([], False), (self.bodies, self.audit.exists()))

    def test_no_operation_that_leaves_is_sent_without_a_limit(self):
        endpoint, _ = self.serve(200)
        # The key is in the environment and the server is listening: the limit is all these requests lack.
        for index, (name, request) in enumerate((
            ('judge', self.request(endpoint)),
            ('draft', self.conversation(endpoint, operation='draft', variant='V3')),
            ('draft through the tool', self.conversation(endpoint, operation='tool', tool='draft_reply', variant='V2')),
            ('chat', self.conversation(endpoint, operation='chat')),
            ('agent', self.conversation(endpoint, operation='agent')),
        )):
            with self.subTest(name):
                self.audit = Path(self.folder.name) / f'unbounded-{index}.jsonl'
                result = self.call(request | {'audit_path': str(self.audit)})
                self.assertEqual('completion_limit_required', (result.get('error') or {}).get('code'), result)
                self.assertNotIn('completion_limit', result)
                self.assertEqual([('refused', False, 'completion_limit_required')],
                                 [(record['event'], record['dispatched'], record['code']) for record in self.records()])
                # The same request with a limit and a hold is sent, so nothing else stood in its way.
                self.assertTrue(self.call(self.reserved(request) | {'audit_path': str(self.audit)})['ok'])
                self.assertEqual(len(self.bodies), 1)
                self.bodies.clear()

    def test_what_the_bridge_answers_itself_needs_no_limit(self):
        history = [{'message_id': 'earlier_1', 'contact_id': 'synthetic-contact', 'timestamp': 1, 'is_owner': False,
                    'text': '合成甲问周末有空吗'}]
        result = self.call({'id': 'synthetic-audit-3', 'operation': 'tool', 'tool': 'search_history', 'history': history,
                            'case': {'contact_id': 'synthetic-contact', 'as_of': 20, 'query': '周末', 'context': []}}, key=False)
        self.assertEqual((True, ['earlier_1']), (result.get('ok'), [item['message_id'] for item in result['result']]), result)
        self.assertFalse(self.audit.exists())

    def test_banned_model_is_refused_before_audit_or_dispatch(self):
        endpoint, observed = self.serve(200)
        # A hold with room to spare for the two bytes the longer model name adds to the body.
        request = self.reserved(self.request(endpoint), spare=100)
        request['model'] = 'gpt-5.6-sol'
        result = self.call(request)
        self.assertEqual(result['error']['code'], 'audit_unavailable')
        self.assertEqual(observed, [])
        self.assertFalse(self.audit.exists())

    def test_invalid_audit_destination_prevents_dispatch(self):
        endpoint, observed = self.serve(200)
        request = self.reserved(self.request(endpoint))
        request['audit_path'] = str(Path(self.folder.name) / 'missing-parent' / 'audit.jsonl')
        result = self.call(request)
        self.assertEqual(result['error']['code'], 'audit_unavailable')
        self.assertEqual(observed, [])

    def test_wire_faults_and_policy_refusals_keep_distinct_safe_causes(self):
        for mode, code, detail, reason in (
            ('closed', 'transport_failed', 'incomplete_message', None),
            ('bad_status', 'transport_failed', 'http_parse_status', None),
            ('oversize', 'generation_refused', None, 'E1_RESPONSE_TOO_LARGE'),
            ('redirect', 'generation_refused', None, 'E1_CROSS_ORIGIN_REDIRECT'),
        ):
            with self.subTest(mode=mode):
                self.audit = Path(self.folder.name) / (mode + '.jsonl')
                class Handler(http.server.BaseHTTPRequestHandler):
                    def do_POST(self):
                        self.rfile.read(int(self.headers['Content-Length']))
                        self.close_connection = True
                        if mode == 'bad_status':
                            self.wfile.write(b'HTTP/1.1 XYZ private-wire-marker\r\n\r\n')
                        elif mode == 'oversize':
                            self.send_response(200)
                            self.send_header('Content-Length', str(4 * 1024 * 1024 + 1))
                            self.end_headers()
                            self.wfile.write(b'x' * (4 * 1024 * 1024 + 1))
                        elif mode == 'redirect':
                            self.send_response(302)
                            self.send_header('Location', 'http://127.0.0.1:1/private-wire-marker')
                            self.send_header('Content-Length', '0')
                            self.end_headers()
                    def log_message(self, *_):
                        pass
                server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    result = self.call(self.reserved(self.request(f'http://127.0.0.1:{server.server_port}')))
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=2)
                self.assertEqual(result['error']['code'], code)
                if detail:
                    self.assertEqual(result['error'].get('transport_detail'), detail)
                    self.assertEqual(self.records()[-1].get('transport_detail'), detail)
                if reason:
                    self.assertEqual(result['error'].get('reason_code'), reason)
                    self.assertEqual(self.records()[-1]['reason_code'], reason)
                self.assertNotIn('private-wire-marker', json.dumps(result))
                self.assertNotIn('private-wire-marker', self.audit.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
