"""Real Rust egress over controlled loopback; never the D124 live endpoint."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

from run import Bridge, Budget, StopRun

BINARY = Path(__file__).resolve().parents[3] / 'target/debug/examples/replay_eval_bridge.exe'


class WireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BINARY.is_file():
            raise unittest.SkipTest('Rust bridge must be built explicitly by main agent')

    def setUp(self):
        self.requests = []
        self.status = 200
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                value = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                outer.requests.append((self.path, value))
                instruction = value['messages'][0]['content']
                content = '{"human":"A"}' if '盲判' in instruction else '收到，合成回复。'
                body = json.dumps({'choices': [{'message': {'content': content}}],
                                   'usage': {'prompt_tokens': 10, 'completion_tokens': 4}}).encode()
                self.send_response(outer.status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.endpoint = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_prepare_is_offline_dispatch_uses_production_redaction_and_model(self):
        request = {'operation': 'draft', 'authorized_d124': True, 'completion_limit': 2048,
                   'material': {'text': '合成甲 13800138000'}, 'names': ['合成甲'], 'accounts': []}
        for mode in ['--prepare', '--dispatch']:
            result = subprocess.run([str(BINARY), mode, '--synthetic-endpoint', self.endpoint],
                                    input=json.dumps(request), capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0)
            self.assertTrue(json.loads(result.stdout)['ok'])
            if mode == '--prepare':
                self.assertEqual(self.requests, [])
        path, value = self.requests[0]
        self.assertEqual(path, '/v1/chat/completions')
        self.assertEqual(value['model'], 'gpt-6.1-sol')
        self.assertEqual(value['max_completion_tokens'], 2048)
        self.assertNotIn('合成甲', json.dumps(value, ensure_ascii=False))
        self.assertNotIn('13800138000', json.dumps(value))
        self.assertIn('CURRENT_OWNER', value['messages'][1]['content'])

    def test_401_stops_the_runner_before_another_socket(self):
        self.status = 401
        with tempfile.TemporaryDirectory() as folder:
            budget = Budget(200000, Path(folder) / 'ledger.jsonl')
            bridge = Bridge(BINARY, budget, Path(folder), self.endpoint)
            with self.assertRaisesRegex(StopRun, 'HTTP_401'):
                bridge.call({'case_id': 'c1'}, 'blind', {'A': '合成甲', 'B': '合成乙'})
            with self.assertRaises(StopRun):
                bridge.call({'case_id': 'c2'}, 'blind', {'A': '合成甲', 'B': '合成乙'})
            self.assertEqual(len(self.requests), 1)

    def test_json_escaped_registered_identifiers_do_not_reach_the_socket(self):
        request = {'operation': 'draft', 'authorized_d124': True, 'completion_limit': 2048,
                   'material': {'nested': [{'text': '合成"甲 ORG\\alice'}]},
                   'names': ['合成"甲'], 'accounts': ['ORG\\alice']}
        result = subprocess.run([str(BINARY), '--dispatch', '--synthetic-endpoint', self.endpoint],
                                input=json.dumps(request), capture_output=True, text=True, encoding='utf-8')
        self.assertTrue(json.loads(result.stdout)['ok'])
        body = json.dumps(self.requests[0][1], ensure_ascii=False)
        self.assertNotIn('合成', body)
        self.assertNotIn('ORG', body)

    def test_two_judges_only_use_author_selected_models(self):
        with tempfile.TemporaryDirectory() as folder:
            bridge = Bridge(BINARY, Budget(200000, Path(folder) / 'ledger.jsonl'), Path(folder), self.endpoint)
            for operation in ['blind', 'blind_second']:
                self.assertEqual(json.loads(bridge.call({'case_id': 'c'}, operation,
                                  {'A': '合成甲', 'B': '合成乙'})), {'human': 'A'})
        self.assertEqual([r[1]['model'] for r in self.requests], ['gpt-6-sol', 'gpt-6.1-sol'])

    def test_cli_retains_calibration_failure_reason_and_stops(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sets = root / 'sets'
            sets.mkdir()
            case = {'case_id': 'c1', 'contact_hash': 'synthetic', 'conversation_id': 'g', 'reference': '合成真实回复',
                    'occurred_at': '2026-01-01T00:00:02Z',
                    'context': [{'sender_id': 'peer', 'sender_scope': 'third_party',
                                 'text': '合成问题', 'message_ids': ['p1'], 'end_at': '2026-01-01T00:00:01Z'}]}
            history = {'id': 'h1', 'conversation_id': 'g', 'sender_scope': 'self', 'text': '另一条合成真实回复',
                       'occurred_at': '2026-01-01T00:00:00Z'}
            (sets / 'dev.jsonl').write_text(json.dumps(case) + '\n', encoding='utf-8')
            (sets / 'history.jsonl').write_text(json.dumps(history) + '\n', encoding='utf-8')
            command = ['python', '-B', str(Path(__file__).with_name('run.py')),
                       '--track', 'reply', '--variants', 'V0', '--split', 'dev',
                       '--sets-dir', str(sets), '--run-dir', str(root / 'run'),
                       '--bridge', str(BINARY), '--synthetic-endpoint', self.endpoint,
                       '--max-tokens', '3000000', '--calibrate']
            result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=30)
            self.assertEqual(result.returncode, 2)
            with (root / 'run/completion.json').open(encoding='utf-8') as stream:
                completion = json.load(stream)
            self.assertEqual(completion['code'], 'CALIBRATION_FAILED')
            self.assertEqual(len(self.requests), 2)


if __name__ == '__main__':
    unittest.main()
