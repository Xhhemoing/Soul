"""D2 and the D4 estimate over the real Rust bridge and a loopback socket; never the live endpoint."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest

import stability
from run import Bridge
from test_stability import synthetic_sets, synthetic_source

BINARY = Path(__file__).resolve().parents[3] / 'target/debug/examples/replay_eval_bridge.exe'


class StageWireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BINARY.is_file():
            raise unittest.SkipTest('Rust bridge must be built explicitly by main agent')

    def setUp(self):
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                outer.requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                body = json.dumps({'choices': [{'message': {'content': '{"human":"A"}'}}],
                                   'usage': {'prompt_tokens': 10, 'completion_tokens': 4}}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.endpoint = f'http://127.0.0.1:{self.server.server_port}'
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_d2_reaches_the_socket_as_redacted_primary_judge_requests(self):
        _, cases, history = synthetic_sets(self.root, question='合成甲问{:02d}')
        source = synthetic_source(self.root, cases, history)
        folder = self.root / 'session'
        folder.mkdir()
        budget = stability.session_budget(folder / 'ledger.jsonl')
        bridge = Bridge(BINARY, budget, folder, synthetic_endpoint=self.endpoint,
                        identifiers={'names': ['合成甲'], 'accounts': []})
        report = stability.d2(source, bridge, folder)
        self.assertEqual(40, len(self.requests))
        self.assertEqual({'gpt-6-sol'}, {request['model'] for request in self.requests})
        for request in self.requests:
            body = json.dumps(request, ensure_ascii=False)
            self.assertNotIn('合成甲', body)
            self.assertIn(stability.ASSISTANT_SENTENCE, body)
        self.assertEqual((40 * 14, 0), (budget.used, budget.reserved))
        self.assertEqual(('completed', False, .5, 0), (report['status'], report['passed'],
                                                       report['metrics']['choose_real']['value'],
                                                       report['metrics']['swap_consistency']['value']))

    def test_the_v0_estimate_only_prepares_and_counts_an_oversized_verify(self):
        _, cases, history = synthetic_sets(self.root, count=2)
        history.append({'id': 'large', 'conversation_id': 'g', 'sender_scope': 'third_party', 'sender_id': 'peer',
                        'text': 'x' * (1024 * 1024), 'occurred_at': '2026-01-01T00:00:45Z'})
        bridge = Bridge(BINARY, stability.PrepareOnly(), self.root, synthetic_endpoint=self.endpoint,
                        identifiers={'names': [], 'accounts': []})
        budget = stability.v0_budget(cases, history, bridge, [{'prompt_per_byte': .5, 'completion': 100}])
        self.assertEqual([], self.requests)
        self.assertEqual({'verify': {'INPUT_TOO_LARGE': 1}}, budget['refused_calls'])
        self.assertEqual({'draft': 2, 'blind': 4, 'quality': 2, 'extract': 2, 'verify': 2}, budget['calls'])
        self.assertTrue(all(value > 0 for value in budget['expected_tokens'].values()))
        self.assertEqual({'expected': False, 'conservative': False, 'reservations': False}, budget['fits_author_limit'])
        self.assertGreater(budget['largest_reservation'], stability.COMPLETION_LIMIT + stability.GATEWAY_TOKEN_MARGIN)
        self.assertFalse((self.root / 'bridge-audit.jsonl').exists())


if __name__ == '__main__':
    unittest.main()
