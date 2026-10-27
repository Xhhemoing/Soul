"""Synthetic tests: no QQ, credentials, endpoints or Cargo are accessed."""
import importlib
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))


from test_support import module, synthetic_messages

class BuildTests(unittest.TestCase):
    def setUp(self):
        self.build = module('build_sets')
        self.assertIsNotNone(self.build, 'dataset builder is not implemented')

    def test_split_and_replay_never_include_reference_or_future(self):
        rows = synthetic_messages()
        sets = self.build.build_local_sets(rows, seed=7)
        self.assertGreater(len(sets['replay']), 0)
        self.assertLessEqual(len(sets['replay']), 300)
        for case in sets['replay']:
            self.assertGreaterEqual(case['as_of'], sets['split_time'])
            self.assertLessEqual(len(case['context']), 12)
            self.assertTrue(all(turn['last_timestamp'] < case['as_of'] for turn in case['context']))
            self.assertNotIn(case['reference_ids'][0], [ident for turn in case['context'] for ident in turn['message_ids']])
        self.assertEqual(sets, self.build.build_local_sets(list(reversed(rows)), seed=7))
        self.assertTrue(all('qq:' not in case['contact_id'] for case in sets['replay']))

    def test_merge_only_same_sender_same_conversation(self):
        rows = synthetic_messages()[:4]
        rows[1]['sender_id'] = rows[0]['sender_id']
        rows[1]['sender_scope'] = rows[0]['sender_scope']
        turns = self.build.merge_turns(rows)
        self.assertEqual(len(turns), 2)
        self.assertEqual(len(turns[0]['message_ids']), 3)

    def test_qa_rejects_future_unknown_citation_and_fake_quote(self):
        rows = synthetic_messages()
        case = self.build.build_local_sets(rows)['qa_seeds'][0]
        source = case['sources'][0]
        valid = dict(question='谁说了什么？', answer=source['text'], category='who_said',
                     evidence=[{'source_id': source['source_id'], 'quote': source['text']}])
        self.assertIsNotNone(self.build.validate_qa(valid, case))
        for evidence in ([{'source_id': 'future', 'quote': 'x'}], [{'source_id': source['source_id'], 'quote': '不存在的正文'}]):
            self.assertIsNone(self.build.validate_qa(dict(valid, evidence=evidence), case))

    def test_tasks_have_executable_conditions_and_hard_caps(self):
        sets = self.build.build_local_sets(synthetic_messages())
        self.assertGreater(len(sets['tasks']), 0)
        self.assertLessEqual(len(sets['tasks']), 40)
        for case in sets['tasks']:
            self.assertTrue(case['success_conditions']['source_ids'])
            self.assertTrue(case['success_conditions']['required_quotes'])
            self.assertTrue(case['success_conditions']['propose_only'])


class QaProgressTests(unittest.TestCase):
    def test_qa_keeps_completed_rows_before_401_and_distinguishes_redaction(self):
        import threading
        common, build = module('eval_common'), module('build_sets')
        seeds = build.build_local_sets(synthetic_messages())['qa_seeds'][:3]
        class Judge:
            def __init__(self):
                self.stopped = threading.Event()
                self.count = 0
            def judge(self, task, data, case, history, rubric):
                if task == 'verify_qa_answer':
                    return {'supported': True}
                self.count += 1
                if self.count == 3:
                    self.stopped.set()
                    raise common.StopEgress('HTTP_401')
                source = data['sources'][0]
                return {'question': '谁说了什么？', 'answer': '合成答案', 'category': 'who_said',
                        'evidence': [{'source_id': source['source_id'], 'quote': source['text'] if self.count == 1 else '[姓名已占位]'}]}
        output, counts, records, status = build.make_qa(seeds, synthetic_messages(), Judge(), concurrency=1)
        self.assertEqual(len(output), 1)
        self.assertEqual(counts['redacted_quote_unverifiable'], 1)
        self.assertEqual(status, 'stopped_after_refusal')
        self.assertEqual(len(records), 3)


class QaBridgeShapeTests(unittest.TestCase):
    def test_qa_passes_production_message_shape_and_no_raw_seed(self):
        import threading
        build = module('build_sets')
        rows = synthetic_messages()
        seed = build.build_local_sets(rows)['qa_seeds'][0]
        class Judge:
            stopped = threading.Event()
            def judge(self, task, data, case, history, rubric):
                assert set(case) == {'case_id', 'contact_id', 'as_of', 'context'}
                assert case['context']
                assert all(set(item) == {'message_id', 'contact_id', 'timestamp', 'is_owner', 'text'} for item in case['context'])
                if task == 'verify_qa_answer':
                    return {'supported': True}
                source = data['sources'][0]
                return {'question': '谁说了什么？', 'answer': source['text'], 'category': 'who_said',
                        'evidence': [{'source_id': source['source_id'], 'quote': source['text']}]}
        output, counts, _, _ = build.make_qa([seed], rows, Judge(), concurrency=1)
        self.assertEqual(len(output), 1, counts)

class ActualBridgeShapeTests(unittest.TestCase):
    def test_synthetic_qa_deserializes_in_real_bridge_then_stops_before_egress(self):
        import subprocess
        common, build = module('eval_common'), module('build_sets')
        binary = Path(__file__).parents[2] / 'target/debug/examples/soul_eval_bridge.exe'
        if not binary.exists():
            self.skipTest('production bridge binary not built; no build is started by tests')
        rows = synthetic_messages()
        seed = build.build_local_sets(rows)['qa_seeds'][0]
        request = {'id': 'synthetic-qa-shape', 'operation': 'judge',
                   'case': common.project_case(seed, common.safe_history(rows, seed)), 'history': [],
                   'model': 'gpt-5.6-sol', 'approval': {'confirmed': False}}
        with tempfile.TemporaryDirectory() as folder:
            request['audit_path'] = str(Path(folder) / 'audit.jsonl')
            completed = subprocess.run([str(binary)], input=json.dumps(request, ensure_ascii=False) + '\n',
                                       capture_output=True, text=True, encoding='utf-8', timeout=10)
        self.assertEqual(completed.returncode, 0)
        response = json.loads(completed.stdout)
        self.assertEqual(response['id'], request['id'])
        self.assertEqual(response['error']['code'], 'approval_required')

class StopReasonTests(unittest.TestCase):
    def test_first_401_and_approval_reason_survive_summary_and_later_cancellation(self):
        import contextlib
        import io
        import os
        from unittest.mock import patch
        build = module('build_sets')
        for reason, code, status in (('HTTP_401', 'http_status', 401), ('APPROVAL_DENIED', 'approval_required', None)):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                script, counter = root / 'bridge.py', root / 'calls'
                script.write_text("import json,sys\nfrom pathlib import Path\nr=json.loads(sys.stdin.readline())\np=Path(sys.argv[1]);p.write_text(p.read_text()+'x' if p.exists() else 'x')\nprint(json.dumps({'id':r['id'],'ok':False,'error':{'code':sys.argv[2],'http_status':json.loads(sys.argv[3])}}))\n", encoding='utf-8')
                source = root / 'synthetic.jsonl'
                source.write_text('\n'.join(json.dumps(row, ensure_ascii=False) for row in
                    [{'type': 'header', 'format': 'soul-import-v1', 'version': 1}] + synthetic_messages()) + '\n', encoding='utf-8')
                command = [sys.executable, '-B', str(script), str(counter), code, json.dumps(status)]
                with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY': 'synthetic-only'}), contextlib.redirect_stdout(io.StringIO()):
                    exit_code = build.main(['--input', str(source), '--out', str(root / 'out'),
                        '--bridge-command', json.dumps(command), '--key-env', 'SYNTHETIC_EVAL_KEY',
                        '--approved-egress', '--concurrency', '1'])
                summary = json.loads((root / 'out/sets-summary.json').read_text(encoding='utf-8'))
                self.assertEqual(exit_code, 2)
                self.assertEqual(summary['stop_reason'], reason)
                self.assertEqual(summary['qa_rejection_counts'][reason], 1)
                self.assertEqual(summary['qa_rejection_counts']['not_run_after_refusal'], summary['qa_available_seeds'] - 1)
                self.assertEqual(counter.read_text(), 'x')


if __name__ == '__main__':
    unittest.main()
