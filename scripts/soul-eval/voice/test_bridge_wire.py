"""Real Rust egress over controlled loopback; never the D124 live endpoint."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

from evaluation import GENERATOR, PRIMARY_JUDGE, SECOND_JUDGE
from run import Bridge, Budget, StopRun

BINARY = Path(__file__).resolve().parents[3] / 'target/debug/examples/replay_eval_bridge.exe'


class WireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BINARY.is_file():
            raise unittest.SkipTest('Rust bridge must be built explicitly by main agent')

    def setUp(self):
        self.requests = []
        self.audit_observed = []
        self.audit_folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.audit_folder.cleanup)
        self.audit_path = Path(self.audit_folder.name) / 'bridge-audit.jsonl'
        self.status = 200
        self.content = None
        self.raw_response = None
        self.usage_extra = {}
        self.close_connection_early = False
        # The status line and headers arrive, the announced body does not, and the connection closes.
        self.cut_body_short = False
        self.redirect_to = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                value = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                outer.requests.append((self.path, value))
                outer.audit_observed.append(
                    [json.loads(line) for line in outer.audit_path.read_text(encoding='utf-8').splitlines()]
                    if outer.audit_path.exists() else [])
                if outer.close_connection_early:
                    self.close_connection = True
                    return
                instruction = value['messages'][0]['content']
                content = '{"human":"A"}' if '盲判' in instruction else '收到，合成回复。'
                if outer.content is not None:
                    content = outer.content
                body = (outer.raw_response if outer.raw_response is not None else
                        json.dumps({'choices': [{'message': {'content': content}}],
                                    'usage': {'prompt_tokens': 10, 'completion_tokens': 4,
                                              **outer.usage_extra}}).encode())
                self.send_response(outer.status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body) + (64 if outer.cut_body_short else 0)))
                if outer.redirect_to is not None:
                    self.send_header('Location', outer.redirect_to)
                self.end_headers()
                if outer.cut_body_short:
                    self.close_connection = True
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # The bounded client may stop reading an oversized fixture.

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.endpoint = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, operation='draft', **changes):
        return {'operation': operation, 'authorized_d124': True, 'completion_limit': 2048,
                'id': 'synthetic-request', 'audit_path': str(self.audit_path),
                'material': {'text': '合成问题'}, 'names': [], 'accounts': [], **changes}

    def dispatch(self, request):
        result = subprocess.run([str(BINARY), '--dispatch', '--synthetic-endpoint', self.endpoint],
                                input=json.dumps(request), capture_output=True, text=True,
                                encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 0)
        return json.loads(result.stdout)

    def test_prepare_is_offline_dispatch_uses_production_redaction_and_model(self):
        request = self.request(material={'text': '合成甲 13800138000'}, names=['合成甲'])
        for mode in ['--prepare', '--dispatch']:
            result = subprocess.run([str(BINARY), mode, '--synthetic-endpoint', self.endpoint],
                                    input=json.dumps(request), capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0)
            self.assertTrue(json.loads(result.stdout)['ok'])
            if mode == '--prepare':
                self.assertEqual(self.requests, [])
                self.assertFalse(self.audit_path.exists())
        path, value = self.requests[0]
        self.assertEqual(path, '/v1/chat/completions')
        self.assertEqual(value['model'], 'gpt-6.1-sol')
        self.assertEqual(value['model'], GENERATOR)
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
        request = self.request(material={'nested': [{'text': '合成"甲 ORG\\alice'}]},
                               names=['合成"甲'], accounts=['ORG\\alice'])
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
        self.assertEqual([r[1]['model'] for r in self.requests], [PRIMARY_JUDGE, SECOND_JUDGE])
        for operation in ['quality', 'extract', 'verify']:
            self.assertTrue(self.dispatch(self.request(operation, material={'candidate': '合成回复'}))['ok'])
        self.assertEqual([r[1]['model'] for r in self.requests[2:]], [PRIMARY_JUDGE] * 3)
        self.assertIn('回复质量裁判', self.requests[2][1]['messages'][0]['content'])

    def test_the_former_name_of_the_quality_operation_is_refused_with_no_socket_and_no_audit_line(self):
        for mode in ('--prepare', '--dispatch'):
            with self.subTest(mode=mode):
                result = subprocess.run([str(BINARY), mode, '--synthetic-endpoint', self.endpoint],
                                        input=json.dumps(self.request('score', material={'candidate': '合成回复'})),
                                        capture_output=True, text=True, encoding='utf-8', timeout=15)
                self.assertEqual(result.returncode, 0)
                value = json.loads(result.stdout)
                self.assertEqual((False, 'INVALID_OPERATION', False),
                                 (value.get('ok'), value.get('code'), value.get('dispatched')))
        self.assertEqual(self.requests, [])
        self.assertFalse(self.audit_path.exists())

    def test_dispatch_metadata_is_durable_before_the_socket(self):
        value = self.dispatch(self.request('blind', material={'A': '合成甲', 'B': '合成乙'}))
        self.assertTrue(value['ok'])
        self.assertTrue(value['dispatched'])
        self.assertEqual(value['http_status'], 200)
        self.assertIsInstance(value['elapsed_ms'], int)
        self.assertEqual(self.audit_observed[0][-1]['event'], 'dispatch')
        records = [json.loads(line) for line in self.audit_path.read_text(encoding='utf-8').splitlines()]
        self.assertEqual([row['event'] for row in records], ['dispatch', 'result'])
        self.assertEqual(records[-1]['model'], 'gpt-6-sol')
        self.assertNotIn('合成甲', json.dumps(records, ensure_ascii=False))

    def test_bad_audit_path_and_declined_approval_never_open_a_socket(self):
        bad = str(Path(self.audit_folder.name) / 'missing-parent' / 'audit.jsonl')
        value = self.dispatch(self.request(audit_path=bad))
        self.assertEqual(value['code'], 'AUDIT_UNAVAILABLE')
        self.assertFalse(value['dispatched'])
        value = self.dispatch(self.request(authorized_d124=False))
        self.assertEqual(value['code'], 'APPROVAL_REFUSED')
        self.assertFalse(value['dispatched'])
        self.assertEqual(self.requests, [])

    def test_http_failure_has_status_without_response_body_in_audit(self):
        self.status = 503
        self.content = 'private-synthetic-response'
        value = self.dispatch(self.request('blind'))
        self.assertEqual((value['ok'], value['code'], value['http_status']), (False, 'HTTP_ERROR', 503))
        self.assertFalse(value['scoreable'])
        self.assertIsNone(value['usage'])
        self.assertNotIn(self.content, json.dumps(value))
        self.assertNotIn(self.content, self.audit_path.read_text(encoding='utf-8'))

    def test_closed_response_has_safe_transport_metadata(self):
        self.close_connection_early = True
        value = self.dispatch(self.request('blind'))
        self.assertEqual(value['code'], 'TRANSPORT_FAILED')
        self.assertIsNone(value['http_status'])
        self.assertIn(value['error']['transport_phase'], ('connect', 'response', 'unknown'))
        self.assertIn(value['error']['transport_detail'],
                      ('incomplete_message', 'channel_closed', 'unexpected_eof', 'unknown'))
        self.assertNotIn(self.endpoint, json.dumps(value))

    def test_a_closed_response_is_held_and_the_same_request_is_sent_again_after_the_cooldown(self):
        self.close_connection_early = True
        waits = []

        def cooled(seconds):
            waits.append(seconds)
            self.close_connection_early = False

        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            budget = Budget(200000, folder / 'ledger.jsonl')
            bridge = Bridge(BINARY, budget, folder, self.endpoint, sleep=cooled)
            reply = bridge.call({'case_id': 'c1'}, 'blind', {'A': '合成甲', 'B': '合成乙'})
            self.assertEqual({'human': 'A'}, json.loads(reply))
            ledger = [json.loads(line) for line in (folder / 'ledger.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual([('dispatch_reserved', 'blind-00001'), ('transport_failed', 'blind-00001'),
                              ('dispatch_reserved', 'blind-00002'), ('result', 'blind-00002')],
                             [(event['event'], event['operation']) for event in ledger])
            held = ledger[0]['tokens']
            self.assertEqual((held, held, held, 14), tuple(event['tokens'] for event in ledger))
            self.assertEqual((14, 0, held, False), (budget.used, budget.reserved, budget.held, budget.stopped))
            first = json.loads((folder / '00001-response.json').read_text(encoding='utf-8'))
            self.assertEqual((False, 'TRANSPORT_FAILED', None, None),
                             (first['ok'], first['code'], first['usage'], first['http_status']))
            # The connection closed before any response began: this is what the runner sends again.
            self.assertIn(first['error']['transport_phase'], ('connect', 'unknown'))
        self.assertEqual([30], waits)
        # The same redacted body went to the same path twice; nothing else was sent.
        self.assertEqual(2, len(self.requests))
        self.assertEqual(self.requests[0], self.requests[1])

    def test_a_refused_status_whose_body_is_cut_short_stops_the_runner_without_another_socket(self):
        # soul-egress reads the body before it looks at the status, so the 401 is lost and the bridge reports
        # a transport failure in the response phase. The runner does not take that for "no reply" (D134).
        self.status, self.cut_body_short = 401, True
        waits = []
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            budget = Budget(200000, folder / 'ledger.jsonl')
            bridge = Bridge(BINARY, budget, folder, self.endpoint, sleep=waits.append)
            with self.assertRaisesRegex(StopRun, '^TRANSPORT_FAILED$'):
                bridge.call({'case_id': 'c1'}, 'blind', {'A': '合成甲', 'B': '合成乙'})
            with self.assertRaisesRegex(StopRun, '^RUN_ALREADY_STOPPED$'):
                bridge.call({'case_id': 'c1'}, 'blind', {'A': '合成甲', 'B': '合成乙'})
            first = json.loads((folder / '00001-response.json').read_text(encoding='utf-8'))
            self.assertEqual(('TRANSPORT_FAILED', None, None, 'response'),
                             (first['code'], first['usage'], first['http_status'], first['error']['transport_phase']))
            ledger = [json.loads(line) for line in (folder / 'ledger.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual(['dispatch_reserved', 'stop'], [event['event'] for event in ledger])
            self.assertEqual((0, ledger[0]['tokens'], 0, True), (budget.used, budget.reserved, budget.held, budget.stopped))
            self.assertFalse((folder / '00002-request.json').exists())
        self.assertEqual((1, []), (len(self.requests), waits))

    def test_cross_origin_redirect_is_refused_without_following_it(self):
        self.status = 302
        self.redirect_to = 'http://127.0.0.1:1/private-wire-marker'
        value = self.dispatch(self.request('blind'))
        self.assertEqual(value['code'], 'GENERATION_REFUSED')
        self.assertEqual(value['error']['reason_code'], 'E1_CROSS_ORIGIN_REDIRECT')
        self.assertEqual(len(self.requests), 1)
        self.assertNotIn('private-wire-marker', json.dumps(value))
        self.assertNotIn('private-wire-marker', self.audit_path.read_text(encoding='utf-8'))

    def test_oversized_response_is_refused_without_exposing_body(self):
        self.raw_response = b'x' * (4 * 1024 * 1024 + 1)
        value = self.dispatch(self.request('blind'))
        self.assertEqual(value['code'], 'GENERATION_REFUSED')
        self.assertEqual(value['error']['reason_code'], 'E1_RESPONSE_TOO_LARGE')
        self.assertIsNone(value['usage'])
        self.assertFalse(value['scoreable'])

    def test_endpoint_output_and_usage_extensions_do_not_leak_identifiers(self):
        self.content = '合成甲 ORG\\alice 13800138000'
        self.usage_extra = {'provider_private': 'synthetic-private-usage'}
        for operation in ('draft', 'blind'):
            with self.subTest(operation=operation):
                value = self.dispatch(self.request(operation, names=['合成甲'], accounts=['ORG\\alice']))
                self.assertTrue(value['ok'])
                text = json.dumps(value, ensure_ascii=False)
                for marker in ('合成甲', 'ORG', '13800138000', 'synthetic-private-usage'):
                    self.assertNotIn(marker, text)
                    self.assertNotIn(marker, self.audit_path.read_text(encoding='utf-8'))

    def test_empty_draft_is_settled_but_never_reaches_a_judge(self):
        self.content = ''
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            budget = Budget(200000, folder / 'ledger.jsonl')
            bridge = Bridge(BINARY, budget, folder, self.endpoint)
            with self.assertRaisesRegex(StopRun, '^DEGRADED_REPLY$'):
                bridge.call({'case_id': 'c1'}, 'draft', {'text': '合成问题'})
            self.assertEqual((budget.used, budget.reserved), (14, 0))
            self.assertEqual(len(self.requests), 1)

    def test_structured_judge_text_cannot_restore_escaped_identifiers(self):
        self.content = json.dumps({'claims': [{'text': '合成"甲 ORG\\alice'}],
                                   '合成"甲': '合成甲'})
        value = self.dispatch(self.request('extract', names=['合成"甲', '合成甲'],
                                           accounts=['ORG\\alice']))
        self.assertTrue(value['ok'])
        decoded = json.dumps(json.loads(value['text']), ensure_ascii=False)
        self.assertNotIn('合成', decoded)
        self.assertNotIn('ORG', decoded)

    def test_invalid_judge_reply_keeps_known_usage(self):
        self.content = ''
        value = self.dispatch(self.request('blind'))
        self.assertEqual(value['code'], 'REPLY_INVALID')
        self.assertFalse(value['scoreable'])
        self.assertEqual(value['usage']['prompt_tokens'] + value['usage']['completion_tokens'], 14)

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
