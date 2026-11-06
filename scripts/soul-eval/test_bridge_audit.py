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

    def call(self, request):
        with patch.dict(os.environ, {'SYNTHETIC_AUDIT_KEY': 'synthetic-only'}):
            result = subprocess.run([str(BRIDGE)], input=json.dumps(request, ensure_ascii=False) + '\n',
                                    text=True, encoding='utf-8', capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        return json.loads(result.stdout)

    def serve(self, status):
        observed = []
        audit = self.audit

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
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
        result = self.call(self.request(endpoint))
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
        result = self.call(self.request(endpoint))
        self.assertEqual(result['error']['http_status'], 401)
        self.assertEqual(observed[0][0]['event'], 'dispatch')
        final = self.records()[-1]
        self.assertEqual((final['http_status'], final['code']), (401, 'http_status'))

    def test_approval_refusal_is_not_counted_as_a_dispatch(self):
        endpoint, observed = self.serve(200)
        result = self.call(self.request(endpoint, approved=False))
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
        result = self.call(self.request(f'http://127.0.0.1:{port}'))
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

    def test_banned_model_is_refused_before_audit_or_dispatch(self):
        endpoint, observed = self.serve(200)
        request = self.request(endpoint)
        request['model'] = 'gpt-5.6-sol'
        result = self.call(request)
        self.assertEqual(result['error']['code'], 'audit_unavailable')
        self.assertEqual(observed, [])
        self.assertFalse(self.audit.exists())

    def test_invalid_audit_destination_prevents_dispatch(self):
        endpoint, observed = self.serve(200)
        request = self.request(endpoint)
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
                    result = self.call(self.request(f'http://127.0.0.1:{server.server_port}'))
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
