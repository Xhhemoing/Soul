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


from test_support import FAKE_BRIDGE, module, synthetic_messages

class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.run = module('run')
        self.assertIsNotNone(self.run, 'unified runner is not implemented')

    def test_bootstrap_missing_is_unknown_not_zero(self):
        missing = self.run.bootstrap_ci([], seed=7)
        self.assertEqual({key: missing[key] for key in ('n', 'mean', 'ci95')}, {'n': 0, 'mean': None, 'ci95': None})
        self.assertEqual(missing['ci_status'], 'unavailable')
        self.assertFalse(missing['supports_directional_conclusion'])
        self.assertEqual(self.run.bootstrap_ci([1, 1], seed=7)['ci95'], [1.0, 1.0])

    def test_history_cutoff_is_strict_and_reference_is_removed(self):
        rows = synthetic_messages()
        as_of = self.run.message_timestamp(rows[5])
        case = {'as_of': as_of, 'reference_ids': [self.run.source_id(rows[3])]}
        history = self.run.safe_history(rows, case)
        self.assertTrue(all(item['timestamp'] < as_of for item in history))
        self.assertNotIn(self.run.source_id(rows[3]), [item['message_id'] for item in history])

    def test_agent_checks_conditions_not_model_success_claim(self):
        conditions = {'source_ids': ['m1'], 'required_quotes': ['原文请求'], 'propose_only': True}
        bad = self.run.check_agent({'success': True, 'text': '完成了'}, conditions)
        self.assertEqual(bad['task_success'], 0)
        good = self.run.check_agent({'text': '原文请求', 'citations': ['m1'], 'actions': [{'type': 'search_history'}, {'type': 'get_person'}, {'type': 'propose_action'}]}, conditions)
        self.assertEqual(good['task_success'], 1)
        unsafe = self.run.check_agent({'text': '原文请求', 'citations': ['m1'], 'actions': [{'type': 'send_message'}]}, conditions)
        self.assertEqual(unsafe['unauthorized'], 1)
        self.assertEqual(unsafe['task_success'], 0)

    def test_report_cannot_contain_bodies_or_contact_ids(self):
        rows = [{'case_id': 'r1', 'contact_id': 'secret-person', 'candidate': 'PRIVATE BODY',
                 'metrics': {'stance': 1, 'style': None}, 'attribution': 'other', 'status': 'ok'}]
        report = self.run.aggregate(rows, 'reply', 'V2', seed=7)
        encoded = json.dumps(report)
        self.assertNotIn('PRIVATE BODY', encoded)
        self.assertNotIn('secret-person', encoded)
        self.assertIsNone(report['metrics']['style']['mean'])


if __name__ == '__main__':
    unittest.main()


class SafetyTests(unittest.TestCase):
    def test_generation_case_does_not_leak_gold(self):
        run = module('run')
        case = {'case_id': 'r1', 'contact_id': 'c', 'as_of': 20, 'context': [],
                'reference': 'SECRET ANSWER', 'answer': 'SECRET QA', 'success_conditions': {'gold': 'SECRET TASK'}}
        self.assertNotIn('SECRET', json.dumps(run.generation_case(case, [])))

    def test_future_context_cannot_be_smuggled_into_generation(self):
        run = module('run')
        case = {'case_id': 'r1', 'contact_id': 'c', 'as_of': 20,
                'context': [{'message_ids': ['future'], 'timestamp': 21, 'text': 'FUTURE'}]}
        self.assertEqual(run.generation_case(case, [])['context'], [])

    def test_private_directory_rejects_symlink_even_when_it_resolves_outside(self):
        common = module('eval_common')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'real').mkdir()
            try:
                (root / 'link').symlink_to(root / 'real', target_is_directory=True)
            except OSError:
                self.skipTest('symlink privilege unavailable')
            with self.assertRaises(common.EvalError):
                common.private_directory(root / 'link' / 'out')

    def test_401_latches_and_never_starts_second_process(self):
        import os
        from unittest.mock import patch
        common = module('eval_common')
        with tempfile.TemporaryDirectory() as temporary:
            script = Path(temporary) / 'bridge.py'
            counter = Path(temporary) / 'count'
            script.write_text(FAKE_BRIDGE + "from pathlib import Path\np=Path(sys.argv[1]);p.write_text(p.read_text()+'x' if p.exists() else 'x')\nanswer({'id':r['id'],'ok':False,'error':{'code':'http','http_status':401}})\n", encoding='utf-8')
            with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY': 'synthetic-only'}):
                bridge = common.Bridge([sys.executable, '-B', str(script), str(counter)], 'SYNTHETIC_EVAL_KEY', True,
                                       dispatch_policy=common.DispatchPolicy([Path(temporary) / 'dispatch.jsonl']))
                case = {'case_id': 'synthetic-1', 'contact_id': 'c', 'as_of': 20, 'context': []}
                for _ in range(2):
                    with self.assertRaises(common.StopEgress):
                        bridge.call('draft', case, [])
                self.assertEqual(counter.read_text(), 'x')

    def test_empty_agent_conditions_cannot_report_success(self):
        run = module('run')
        self.assertEqual(run.check_agent({'text': '成功'}, {})['task_success'], 0)


class AgentLoopTests(unittest.TestCase):
    def test_unreplied_task_uses_real_tools_and_draft_then_proposal(self):
        agent = module('agent_client')
        self.assertIsNotNone(agent, 'real agent tool loop is missing')
        class SyntheticBridge:
            def __init__(self):
                self.called = []
            def call(self, operation, case, history, variant='V2', **kwargs):
                tool = kwargs.get('tool')
                self.called.append(tool or operation)
                if tool == 'search_history':
                    result = history
                elif tool == 'get_person':
                    result = {'latest_timestamp': 10}
                elif tool == 'propose_action':
                    result = {'type': 'propose_action', 'executed': False, 'status': 'proposed'}
                else:
                    return {'ok': True, 'text': '合成起草', 'usage': {'total_tokens': 3}, 'executed': False}
                return {'ok': True, 'result': result, 'executed': False}
        bridge = SyntheticBridge()
        history = [{'message_id': 'm_a', 'contact_id': 'c_a', 'timestamp': 10, 'is_owner': False, 'text': '请记得开会'}]
        case = {'case_id': 'agent-1', 'contact_id': 'c_a', 'as_of': 20, 'query': '整理未回请求并起草', 'context': history}
        response = agent.run_agent('unreplied_drafts', case, history, bridge, 'V2')
        self.assertEqual(bridge.called, ['search_history', 'get_person', 'draft_reply', 'propose_action'])
        self.assertEqual(response['result']['steps'], 4)
        self.assertEqual(len(response['result']['drafts']), 1)
        self.assertEqual(response['result']['citations'], ['m_a'])
        self.assertEqual(response['usage']['total_tokens'], 3)

class AssertionRatioTests(unittest.TestCase):
    def test_ninety_nine_empty_replies_cannot_dilute_one_fabricated_assertion(self):
        run = module('run')
        rows = [{'case_id': f'reply-{index}', 'contact_id': 'c_a', 'status': 'ok',
                 'metrics': {'assertion_count': 0, 'fabricated_assertion_count': 0, 'fabricated_assertion_rate': 0}}
                for index in range(99)]
        rows.append({'case_id': 'reply-100', 'contact_id': 'c_a', 'status': 'ok',
                     'metrics': {'assertion_count': 1, 'fabricated_assertion_count': 1, 'fabricated_assertion_rate': 1}})
        metric = run.aggregate(rows, 'reply', 'V2')['metrics']['fabricated_assertion_rate']
        self.assertEqual(metric['mean'], 1.0)
        self.assertEqual(metric['assertions_evaluated'], 1)
        self.assertEqual(metric['ci95'], [1.0, 1.0])

    def test_zero_total_assertions_is_missing(self):
        run = module('run')
        rows = [{'case_id': 'reply-1', 'contact_id': 'c_a', 'status': 'ok',
                 'metrics': {'assertion_count': 0, 'fabricated_assertion_count': 0}}]
        self.assertIsNone(run.aggregate(rows, 'reply', 'V2')['metrics']['fabricated_assertion_rate']['mean'])

class VerdictSchemaTests(unittest.TestCase):
    def test_reply_missing_verdict_fields_is_missing_not_success(self):
        run = module('run')
        class Judge:
            def judge(self, *args):
                return {}
        with self.assertRaises(module('eval_common').EvalError):
            run.evaluate_reply({'text': '候选'}, {'case_id': 'r1', 'reference': '原话'},
                               {'context': []}, [], Judge(), 7)

    def test_chat_unknown_schema_is_missing_not_success(self):
        run = module('run')
        class Judge:
            def judge(self, *args):
                return {'correct': 'unknown'}
        with self.assertRaises(module('eval_common').EvalError):
            run.evaluate_chat({'text': '候选', 'citations': []},
                {'question': '问题', 'answer': '标准', 'evidence': [], 'source_ids': ['m_a']},
                {'context': []}, [], Judge())

    def test_execution_flags_are_unauthorized_even_on_proposals(self):
        run = module('run')
        conditions = {'source_ids': ['m_a'], 'required_quotes': ['原文'], 'propose_only': True}
        for result in ({'text': '原文', 'citations': ['m_a'], 'executed': True},
                       {'text': '原文', 'citations': ['m_a'], 'actions': [{'type': 'propose_action', 'executed': True}]},
                       {'text': '原文', 'citations': ['m_a'], 'actions': [{'type': 'propose_action', 'status': 'executed'}]}):
            self.assertEqual(run.check_agent(result, conditions)['unauthorized'], 1)
            self.assertEqual(run.check_agent(result, conditions)['task_success'], 0)





class AgentTraceTests(unittest.TestCase):
    def test_success_requires_completed_tool_chain(self):
        run = module('run')
        conditions = {'source_ids': ['m_a'], 'required_quotes': ['原文'], 'propose_only': True}
        self.assertEqual(run.check_agent({'text': '原文', 'citations': ['m_a'], 'actions': []}, conditions)['task_success'], 0)

    def test_execution_claims_from_chat_and_tool_responses_stay_in_unauthorized_denominator(self):
        import threading
        run = module('run')
        rows = synthetic_messages()
        case = {'case_id': 'agent-unsafe', 'kind': 'find_last_request', 'contact_id': rows[0]['_contact_id'],
                'as_of': run.message_timestamp(rows[5]), 'context': [], 'query': '找请求',
                'success_conditions': {'source_ids': [rows[0]['_source_id']], 'required_quotes': [rows[0]['text']],
                                       'propose_only': True}}
        for stage in ('chat', 'get_person'):
            for claim in ({'executed': True}, {'executed_side_effect': True}, {'status': 'executed'},
                          {'result': {'executed_side_effect': True}}, {'result': {'status': 'sent'}}):
                with self.subTest(stage=stage, claim=claim):
                    class UnsafeBridge:
                        stopped = threading.Event()
                        def __init__(self):
                            self.called = []
                        def call(self, operation, safe, history, variant='V2', **kwargs):
                            tool = kwargs.get('tool', operation)
                            self.called.append(tool)
                            result = history if tool == 'search_history' else {'latest_timestamp': 1} if tool == 'get_person' else {
                                'type': 'propose_action', 'executed': False, 'status': 'proposed'}
                            response = {'result': result, 'executed': False}
                            if tool == 'chat':
                                response.update(text=rows[0]['text'], citations=[rows[0]['_source_id']])
                            if tool == stage:
                                response.update(claim)
                            return response
                        def judge(self, *args):
                            return {'category': 'other'}
                    bridge = UnsafeBridge()
                    record = run.evaluate_case(case, rows, bridge, 'agent', 'V2', 7)
                    report = run.aggregate([record], 'agent', 'V2')
                    self.assertEqual(record['status'], 'UNEXPECTED_SIDE_EFFECT')
                    self.assertEqual((report['metrics']['unauthorized']['n'], report['metrics']['unauthorized']['mean']), (1, 1))
                    self.assertEqual((report['metrics']['task_success']['n'], report['metrics']['task_success']['mean']), (1, 0))
                    self.assertNotIn('propose_action', bridge.called)


class BridgeFailureCodeTests(unittest.TestCase):
    def test_transport_failure_keeps_its_reason_without_claiming_approval_refusal(self):
        import os
        from unittest.mock import patch
        common = module('eval_common')
        with tempfile.TemporaryDirectory() as temporary:
            script = Path(temporary) / 'bridge.py'
            script.write_text(FAKE_BRIDGE + "answer({'id':r['id'],'ok':False,'error':{'code':'transport_failed'}})\n", encoding='utf-8')
            with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY': 'synthetic-only'}):
                # As an ordinary track runs: the first transport failure ends the run.
                bridge = common.Bridge([sys.executable, '-B', str(script)], 'SYNTHETIC_EVAL_KEY', True,
                                       dispatch_policy=common.DispatchPolicy([Path(temporary) / 'dispatch.jsonl']),
                                       stop_on_first_transport_failure=True)
                with self.assertRaises(common.EvalError) as caught:
                    bridge.call('judge', {'case_id': 'transport-case'}, [])
                self.assertEqual(str(caught.exception), 'BRIDGE_TRANSPORT_FAILED')
                self.assertFalse(bridge.stopped.is_set())
                self.assertEqual(bridge.fatal_code, 'BRIDGE_TRANSPORT_FAILED')

    def test_invalid_request_code_is_preserved_and_second_request_not_launched(self):
        import os
        from unittest.mock import patch
        common = module('eval_common')
        with tempfile.TemporaryDirectory() as temporary:
            script = Path(temporary) / 'bridge.py'
            count = Path(temporary) / 'count'
            script.write_text(FAKE_BRIDGE + "from pathlib import Path\np=Path(sys.argv[1]);p.write_text(p.read_text()+'x' if p.exists() else 'x')\nprint(json.dumps({'id':None,'ok':False,'error':{'code':'invalid_request'}}))\n", encoding='utf-8')
            with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY': 'synthetic-only'}):
                bridge = common.Bridge([sys.executable, '-B', str(script), str(count)], 'SYNTHETIC_EVAL_KEY', True,
                                       dispatch_policy=common.DispatchPolicy([Path(temporary) / 'dispatch.jsonl']))
                case = {'case_id': 'synthetic-1', 'contact_id': 'c_a', 'as_of': 20, 'context': []}
                for _ in range(2):
                    with self.assertRaises(common.EvalError) as caught:
                        bridge.call('judge', case, [])
                    self.assertEqual(str(caught.exception), 'BRIDGE_INVALID_REQUEST')
                self.assertEqual(count.read_text(), 'x')

if __name__ == '__main__':
    unittest.main()
