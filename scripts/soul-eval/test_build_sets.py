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
                source = case['sources'][0]
                return {'question': '谁说了什么？', 'answer': '合成答案', 'category': 'who_said',
                        'evidence': [{'source_id': source['source_id'], 'quote': source['text'] if self.count == 1 else '[姓名已占位]'}]}
        output, counts, records, status = build.make_qa(seeds, synthetic_messages(), Judge(), concurrency=1)
        self.assertEqual(len(output), 1)
        self.assertEqual(counts['redacted_quote_unverifiable'], 1)
        self.assertEqual(status, 'stopped_after_refusal')
        self.assertEqual(len(records), 3)

if __name__ == '__main__':
    unittest.main()
