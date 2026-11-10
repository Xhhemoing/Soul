"""Ordinary budgets: synthetic inputs, real production bridge, loopback only."""
import contextlib
import http.server
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import eval_common as common
import run
from test_support import FakeBridgeProcesses

HERE = Path(__file__).resolve().parent
BRIDGE = HERE.parents[1] / 'target/debug/examples/soul_eval_bridge.exe'


class OrdinaryBudgetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='e-2-', dir=tempfile.gettempdir())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sets = self.root / 'sets'
        self.sets.mkdir()
        self.history = self.root / 'history.jsonl'
        rows = [{'type': 'message', 'id': '1', 'occurred_at': '2025-01-01T00:00:00Z',
                 'sender_scope': 'third_party', 'conversation_id': 'synthetic-contact',
                 'sender_id': 'synthetic-peer', 'text': '合成约定周五碰面'}]
        self.history.write_text(''.join(json.dumps(row) + '\n' for row in [
            {'format': 'soul-import-v1', 'version': 1}, *rows]), encoding='utf-8')
        common.write_jsonl(self.sets / 'source-map.jsonl', common.source_map(common.normalize_messages(rows)))
        case = {'case_id': 'reply-1', 'contact_id': 'c_a', 'as_of': 1735689660,
                'context': [{'message_ids': ['m_a']}], 'reference': '好', 'reference_ids': [],
                'question': '合成约定是什么', 'answer': '周五碰面', 'source_ids': ['m_a'],
                'evidence': [], 'kind': 'find_last_request',
                'success_conditions': {'source_ids': ['m_a'], 'required_quotes': ['周五'], 'propose_only': True}}
        self.cases = [case, dict(case, case_id='reply-2')]
        for filename in ('replay.jsonl', 'selfqa.jsonl', 'tasks.jsonl'):
            common.write_jsonl(self.sets / filename, self.cases)
        self.observed = []
        self.mode = 'ok'
        self.usage = {'total_tokens': 5}
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                owner.observed.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))).get('model'))
                if owner.mode == 'disconnect':
                    self.close_connection = True
                    return
                content = json.dumps({'human_choice': 'A', 'stance': 1, 'style': 3, 'assistant_tone': 0,
                    'assertions': [], 'answer_correct': 1, 'hallucination': 0, 'refusal': 0})
                body = json.dumps({'choices': [{'message': {'content': content}}],
                                   **({'usage': owner.usage} if owner.usage is not None else {})}).encode('utf-8')
                self.send_response(int(owner.mode) if owner.mode in ('401', '403') else 200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.endpoint = f'http://127.0.0.1:{server.server_port}'

    def argv(self, output, track='reply', extra=()):
        return ['--track', track, '--sets', str(self.sets), '--history', str(self.history), '--out', str(output),
                '--bridge-command', json.dumps([str(BRIDGE)]), '--key-env', 'SYNTHETIC_E2_KEY',
                '--approved-egress', '--concurrency', '1', *extra]

    def cli(self, name, track='reply', extra=()):
        self.assertTrue(BRIDGE.is_file(), 'main session must provide the existing production bridge')
        out = self.root / name
        # Execute the real run.py CLI in a child. Only the endpoint constant is
        # patched to this controlled listener; no production configuration read.
        launch = ("import sys,runpy; sys.path.insert(0,sys.argv.pop(1)); "
                  "import eval_common; eval_common.ENDPOINT=sys.argv.pop(1); "
                  "sys.argv[0]=sys.argv.pop(1); runpy.run_path(sys.argv[0],run_name='__main__')")
        result = subprocess.run([sys.executable, '-B', '-c', launch, str(HERE), self.endpoint,
            str(HERE / 'run.py'), *self.argv(out, track, extra)], capture_output=True, text=True,
            encoding='utf-8', timeout=45, env=dict(os.environ, SYNTHETIC_E2_KEY='synthetic-only'))
        return result, out

    def test_cli_budget_blocks_next_generation_or_judge_all_tracks(self):
        for track in ('reply', 'chat', 'agent'):
            with self.subTest(track=track):
                before = len(self.observed)
                # Each request holds its body, the completion limit and 65,536 before it is sent. One fits in
                # 140,000; after it used 70,000 the next one cannot.
                self.usage = {'total_tokens': 70000}
                result, out = self.cli('limit-' + track, track, ['--token-limit', '140000', '--variants', 'V2', 'V3'])
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertTrue(result.stdout, result.stderr)
                reports = json.loads(result.stdout)
                self.assertEqual(len(reports), 1)
                budget = reports[0]['dispatch_budget']
                self.assertEqual((budget['token_limit'], budget['known_tokens'], budget['usage_known']), (140000, 70000, 1))
                self.assertEqual(budget['reserved_tokens'], 0)
                self.assertEqual(reports[0]['stop_reason'], 'TOKEN_LIMIT')
                self.assertEqual(len(self.observed) - before, 1)
                ledger = [json.loads(line) for line in (out / 'dispatch.jsonl').read_text(encoding='utf-8').splitlines()]
                self.assertEqual(sum(row['event'] == 'dispatch' for row in ledger), 1)

    def test_cross_variants_share_budget_and_include_judges(self):
        # Five requests of 70,000 each fit in 400,000 with the fifth one's hold; a sixth does not.
        self.usage = {'total_tokens': 70000}
        result, out = self.cli('variants', extra=['--token-limit', '400000', '--limit', '1', '--variants', 'V2', 'V3'])
        self.assertEqual(result.returncode, 2, result.stderr)
        reports = json.loads(result.stdout)
        self.assertEqual(len(reports), 2)
        self.assertEqual(reports[0]['completed'], 1)
        self.assertEqual(reports[0]['dispatch_budget']['known_tokens'], 280000)
        self.assertEqual(reports[1]['dispatch_budget']['known_tokens'], 350000)
        self.assertEqual(len(self.observed), 5)
        models = json.loads((out / 'reply-V2.private.jsonl').read_text(encoding='utf-8').splitlines()[0])['source']['models']
        self.assertEqual(models, common.models())
        self.assertEqual(self.observed, [models['generator'], *[models['judge']] * 3, models['generator']])

    def test_first_transport_failure_starts_no_next_case_or_variant(self):
        self.mode = 'disconnect'
        result, out = self.cli('transport', extra=['--token-limit', '3000000', '--variants', 'V2', 'V3'])
        self.assertEqual(result.returncode, 1, result.stderr)
        reports = json.loads(result.stdout)
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]['bridge_fatal_code'], 'BRIDGE_TRANSPORT_FAILED')
        self.assertEqual(len(self.observed), 1)
        budget = reports[0]['dispatch_budget']
        self.assertIsNone(budget['known_tokens'])
        self.assertEqual((budget['usage_known'], budget['usage_missing'], budget['attempts']), (0, 1, 1))

    def test_default_budget_and_missing_usage_stays_unknown(self):
        self.usage = None
        result, out = self.cli('unknown', extra=['--limit', '1'])
        self.assertEqual(result.returncode, 0, result.stderr)
        budget = json.loads(result.stdout)[0]['dispatch_budget']
        self.assertEqual(budget['token_limit'], 3000000)
        self.assertIsNone(budget['known_tokens'])
        self.assertEqual((budget['usage_known'], budget['usage_missing']), (0, 4))
        # Unknown is not nothing: the report shows that each of the four still holds what it reserved.
        ledger = [json.loads(line) for line in (out / 'dispatch.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual(budget['reserved_tokens'], sum(row['reserved_tokens'] for row in ledger if row['event'] == 'dispatch'))
        self.assertGreater(budget['reserved_tokens'], 4 * (65536 + common.COMPLETION_LIMIT))

    def test_auth_refusal_still_stops_after_one_request(self):
        for status in ('401', '403'):
            self.mode = status
            before = len(self.observed)
            result, _ = self.cli('http-' + status, extra=['--token-limit', '3000000'])
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(json.loads(result.stdout)[0]['stop_reason'], 'HTTP_' + status)
            self.assertEqual(len(self.observed) - before, 1)

    def test_token_limit_positive_and_structured_explicitly_rejected(self):
        for value in ('0', '-1', '1.5', 'true', '3000001'):
            with self.subTest(value=value), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    run.main(self.argv(self.root / 'invalid', extra=['--token-limit', value]))
                self.assertEqual(caught.exception.code, 2)
        for mode in ('--paired-reply', '--context-eval', '--speaker-eval', '--judge-calibration'):
            for value in ('100', '3000000'):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr), patch.object(run, 'private_directory') as filesystem:
                    code = run.main(self.argv(self.root / 'structured', extra=[mode, '--token-limit', value]))
                self.assertEqual(code, 1)
                self.assertIn('TOKEN_LIMIT_REQUIRES_ORDINARY_TRACK', stderr.getvalue())
                filesystem.assert_not_called()
        self.assertEqual(self.observed, [])

    def test_ordinary_first_transport_is_fatal_but_structured_can_dispatch_again(self):
        class Process:
            returncode = 0
            def communicate(self, request, timeout):
                return json.dumps({'id': json.loads(request)['id'], 'ok': False,
                                   'error': {'code': 'transport_failed', 'transport_type': 'connect'}}), ''

        with patch.dict(os.environ, SYNTHETIC_E2_KEY='synthetic-only'):
            for ordinary in (True, False):
                with self.subTest(ordinary=ordinary), patch.object(common.subprocess, 'Popen', FakeBridgeProcesses(Process)) as fake:
                    policy = common.DispatchPolicy([self.root / ('ordinary' if ordinary else 'structured') / 'dispatch.jsonl'])
                    bridge = common.Bridge([str(BRIDGE)], 'SYNTHETIC_E2_KEY', True, dispatch_policy=policy,
                                           **({'stop_on_first_transport_failure': True} if ordinary else {}))
                    for index in range(2):
                        with self.assertRaisesRegex(common.EvalError, 'BRIDGE_TRANSPORT_FAILED'):
                            bridge.call('draft', {'case_id': 'synthetic-' + str(index)}, [])
                    self.assertEqual(fake.started, 1 if ordinary else 2)
                    self.assertEqual(bridge.fatal_code, 'BRIDGE_TRANSPORT_FAILED' if ordinary else None)

    def test_late_inflight_success_cannot_clear_ordinary_fatal(self):
        entered, release = threading.Event(), threading.Event()
        class Process:
            returncode = 0
            def communicate(self, request, timeout):
                frame = json.loads(request)
                if frame['id'] == 'slow-success':
                    entered.set()
                    if not release.wait(5):
                        raise AssertionError('test synchronization timeout')
                    return json.dumps({'id': frame['id'], 'ok': True, 'text': 'synthetic'}), ''
                return json.dumps({'id': frame['id'], 'ok': False, 'error': {'code': 'transport_failed'}}), ''

        with patch.dict(os.environ, SYNTHETIC_E2_KEY='synthetic-only'), \
                patch.object(common.subprocess, 'Popen', FakeBridgeProcesses(Process)) as fake:
            policy = common.DispatchPolicy([self.root / 'dispatch.jsonl'])
            bridge = common.Bridge([str(BRIDGE)], 'SYNTHETIC_E2_KEY', True, dispatch_policy=policy,
                                   stop_on_first_transport_failure=True)
            completed = []
            thread = threading.Thread(target=lambda: completed.append(bridge.call('draft', {'case_id': 'slow-success'}, [])))
            thread.start()
            self.assertTrue(entered.wait(5))
            try:
                with self.assertRaisesRegex(common.EvalError, 'BRIDGE_TRANSPORT_FAILED'):
                    bridge.call('draft', {'case_id': 'transport'}, [])
            finally:
                release.set()
                thread.join(5)
            self.assertEqual(len(completed), 1)
            with self.assertRaisesRegex(common.EvalError, 'BRIDGE_TRANSPORT_FAILED'):
                bridge.call('draft', {'case_id': 'never-start'}, [])
            self.assertEqual(fake.started, 2)

    def test_approval_denial_keeps_next_process_blocked(self):
        process = SimpleNamespace(returncode=0, communicate=lambda request, timeout: (
            json.dumps({'id': json.loads(request)['id'], 'ok': False, 'error': {'code': 'approval_required'}}), ''))
        with patch.dict(os.environ, SYNTHETIC_E2_KEY='synthetic-only'), \
                patch.object(common.subprocess, 'Popen', FakeBridgeProcesses(lambda: process)) as fake:
            bridge = common.Bridge([str(BRIDGE)], 'SYNTHETIC_E2_KEY', True,
                dispatch_policy=common.DispatchPolicy([self.root / 'dispatch.jsonl']), stop_on_first_transport_failure=True)
            for index in range(2):
                with self.assertRaises(common.StopEgress):
                    bridge.call('draft', {'case_id': 'synthetic-' + str(index)}, [])
            self.assertEqual((fake.started, bridge.stop_reason), (1, 'APPROVAL_DENIED'))

    def test_structured_thresholds_stay_within_the_d124_run_limit(self):
        import paired_reply
        import context_eval
        import speaker_eval
        import judge_calibration
        actual_bridge = common.Bridge
        captured = []
        def create(*args, **kwargs):
            bridge = actual_bridge(*args, **kwargs)
            captured.append(bridge)
            return bridge
        args = SimpleNamespace(c12_cache=None, resume_from=None, resume=False,
            bridge_command=json.dumps([str(BRIDGE)]), key_env='SYNTHETIC_E2_KEY', approved_egress=True,
            seed=20261027, max_completed=40, rubric_version='v1')
        with patch.dict(os.environ, SYNTHETIC_E2_KEY='synthetic-only'), patch.object(run, 'Bridge', side_effect=create), \
                patch.object(paired_reply, 'run_paired', return_value={'paired_n': 1}), \
                patch.object(context_eval, 'run_context_eval', return_value={'triple_n': 1, 'inherited_interrupted_unknown': 0}), \
                patch.object(speaker_eval, 'run_speaker_eval', return_value={'paired_n': 1, 'cases': 1}), \
                patch.object(judge_calibration, 'run_judge_calibration', return_value={'complete_cases': 40}), \
                contextlib.redirect_stdout(io.StringIO()):
            for mode, limit in [('paired_reply', 3000000), ('context_eval', 3000000),
                                ('speaker_eval', 3000000), ('judge_calibration', 1000000)]:
                for name in ('paired_reply', 'context_eval', 'speaker_eval', 'judge_calibration'):
                    setattr(args, name, name == mode)
                self.assertEqual(run._run_structured(args, self.root / mode, [{}], [], None), 0)
                bridge = captured[-1]
                self.assertEqual((bridge.dispatch_policy.token_limit, bridge.dispatch_policy.cooldown_seconds), (limit, 30))
                self.assertFalse(bridge.stop_on_first_transport_failure)


if __name__ == '__main__':
    unittest.main()
