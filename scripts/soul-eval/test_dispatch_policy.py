"""Synthetic, local metadata only: dispatch admission and failure accounting."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from test_support import module


class DispatchPolicyTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'dispatch.jsonl'
        self.common = module('eval_common')

    def policy(self, limit=4500000):
        self.assertTrue(hasattr(self.common, 'DispatchPolicy'), 'ledger admission policy missing')
        return self.common.DispatchPolicy([self.path], token_limit=limit)

    def append(self, code=None, status=200, tokens=10, kind=None):
        index = len(self.path.read_text(encoding='utf-8').splitlines()) if self.path.exists() else 0
        base = dict(request_id=f'synthetic-{index}', case_id=f'case-{index}', purpose='evaluation', model='gpt-5.6-sol')
        usage = {'total_tokens': tokens} if tokens is not None else None
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(base | dict(event='dispatch', dispatch_intent=True, dispatched=False, http_status=None, usage=None))+'\n')
            stream.write(json.dumps(base | dict(event='result', dispatched=True, http_status=status, usage=usage, code=code, transport_type=kind, elapsed_ms=12))+'\n')

    def test_single_transport_does_not_stop_but_three_consecutive_do(self):
        policy = self.policy()
        self.append('transport_failed', None, None, 'timeout')
        policy.before_dispatch()
        self.append('transport_failed', None, None, 'reset')
        policy.before_dispatch()
        self.append('transport_failed', None, None, 'tls')
        with self.assertRaisesRegex(self.common.StopEgress, 'CONSECUTIVE_TRANSPORT_FAILURES'):
            policy.before_dispatch()
        self.assertEqual(policy.snapshot()['transport_types'], {'timeout': 1, 'connect': 0, 'reset': 1, 'tls': 1, 'other': 0})

    def test_success_breaks_failure_streak(self):
        policy = self.policy()
        for _ in range(2): self.append('transport_failed', None, None)
        self.append()
        self.append('transport_failed', None, None)
        policy.before_dispatch()
        self.assertEqual(policy.snapshot()['consecutive_transport_failures'], 1)

    def test_rate_stops_at_twenty_only_when_above_ten_percent(self):
        policy = self.policy()
        for index in range(19):
            self.append('transport_failed', None, None) if index in (0, 5, 10) else self.append()
        policy.before_dispatch()
        self.append()
        with self.assertRaisesRegex(self.common.StopEgress, 'TRANSPORT_FAILURE_RATE'):
            policy.before_dispatch()
        self.assertEqual(policy.snapshot()['attempts'], 20)

    def test_exact_ten_percent_continues(self):
        policy = self.policy()
        for index in range(20):
            self.append('transport_failed', None, None) if index in (0, 5) else self.append()
        policy.before_dispatch()

    def test_auth_and_approval_latch_without_further_dispatch(self):
        for status, code, reason in ((401, 'http_status', 'HTTP_401'), (403, 'http_status', 'HTTP_403'), (None, 'approval_required', 'APPROVAL_DENIED')):
            with self.subTest(status=status, code=code):
                self.path.unlink(missing_ok=True)
                policy = self.policy()
                self.append(code, status, None)
                with self.assertRaisesRegex(self.common.StopEgress, reason): policy.before_dispatch()

    def test_known_token_limit_checked_before_next_dispatch_and_missing_not_zero(self):
        policy = self.policy(limit=100)
        self.append(tokens=99)
        self.append('transport_failed', None, None)
        policy.before_dispatch()
        self.append(tokens=1)
        with self.assertRaisesRegex(self.common.StopEgress, 'TOKEN_LIMIT'):
            policy.before_dispatch()
        stats = policy.snapshot()
        self.assertEqual((stats['known_tokens'], stats['usage_known'], stats['usage_missing']), (100, 2, 1))

    def test_safe_egress_refusal_reason_survives_ledger_and_bridge(self):
        for reason in ('E1_CROSS_ORIGIN_REDIRECT', 'E1_RESPONSE_TOO_LARGE'):
            with self.subTest(reason=reason):
                self.path.unlink(missing_ok=True)
                self.append('generation_refused', None, None)
                rows = [json.loads(line) for line in self.path.read_text(encoding='utf-8').splitlines()]
                rows[-1]['reason_code'] = reason
                self.path.write_text(''.join(json.dumps(row)+'\n' for row in rows), encoding='utf-8')
                with self.assertRaisesRegex(self.common.StopEgress, reason):
                    self.policy().before_dispatch()
                script = Path(self.folder.name) / 'refusal.py'
                script.write_text("import json,sys\nr=json.loads(sys.stdin.readline())\nprint(json.dumps({'id':r['id'],'ok':False,'error':{'code':'generation_refused','reason_code':sys.argv[1]}}))\n", encoding='utf-8')
                with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY':'synthetic-only'}):
                    bridge = self.common.Bridge([sys.executable, '-B', str(script), reason], 'SYNTHETIC_EVAL_KEY', True)
                    with self.assertRaisesRegex(self.common.StopEgress, reason):
                        bridge.call('draft', {'case_id':'synthetic'}, [])
                    self.assertTrue(bridge.stopped.is_set())

    def test_inherited_ledger_counts_toward_limit_and_duplicate_paths_rejected(self):
        self.append(tokens=100)
        policy = self.policy(limit=100)
        with self.assertRaisesRegex(self.common.StopEgress, 'TOKEN_LIMIT'): policy.before_dispatch()
        with self.assertRaises(self.common.EvalError): self.common.DispatchPolicy([self.path, self.path])

    def test_missing_inherited_ledger_is_not_silently_treated_as_zero(self):
        self.assertTrue(hasattr(self.common, 'DispatchPolicy'))
        policy = self.common.DispatchPolicy([Path(self.folder.name)/'missing-old.jsonl', self.path])
        with self.assertRaisesRegex(self.common.EvalError, 'DISPATCH_LEDGER_INVALID'):
            policy.before_dispatch()

    def test_bridge_single_transport_is_not_fatal_and_403_is(self):
        script = Path(self.folder.name) / 'bridge.py'
        script.write_text("import json,sys\nr=json.loads(sys.stdin.readline())\nprint(json.dumps({'id':r['id'],'ok':False,'error':{'code':'transport_failed','transport_type':'timeout'}}))\n", encoding='utf-8')
        with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY': 'synthetic-only'}):
            bridge = self.common.Bridge([sys.executable, '-B', str(script)], 'SYNTHETIC_EVAL_KEY', True, dispatch_policy=self.policy())
            with self.assertRaisesRegex(self.common.EvalError, 'BRIDGE_TRANSPORT_FAILED'): bridge.call('draft', {'case_id':'synthetic'}, [])
            self.assertIsNone(bridge.fatal_code)
            script.write_text("import json,sys\nr=json.loads(sys.stdin.readline())\nprint(json.dumps({'id':r['id'],'ok':False,'error':{'code':'http_status','http_status':403}}))\n", encoding='utf-8')
            with self.assertRaisesRegex(self.common.StopEgress, 'HTTP_403'): bridge.call('draft', {'case_id':'synthetic'}, [])
            self.assertTrue(bridge.stopped.is_set())

    def test_budget_blocks_process_creation_after_mock_usage_is_settled(self):
        policy = self.policy(limit=100)
        self.append(tokens=99)
        script = Path(self.folder.name) / 'ledger_bridge.py'
        counter = Path(self.folder.name) / 'starts'
        script.write_text('''import json,sys
from pathlib import Path
r=json.loads(sys.stdin.readline())
p=Path(sys.argv[1]);p.write_text(p.read_text()+'x' if p.exists() else 'x',encoding='utf-8')
base=dict(request_id='new-mock-request',case_id=r['id'],model=r['model'])
with Path(r['audit_path']).open('a',encoding='utf-8') as f:
 f.write(json.dumps(base|dict(event='dispatch',http_status=None,usage=None))+'\\n')
 f.write(json.dumps(base|dict(event='result',http_status=200,usage={'total_tokens':1}))+'\\n')
print(json.dumps({'id':r['id'],'ok':True,'text':'synthetic','usage':{'total_tokens':1}}))
''', encoding='utf-8')
        with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY': 'synthetic-only'}):
            bridge = self.common.Bridge([sys.executable, '-B', str(script), str(counter)], 'SYNTHETIC_EVAL_KEY', True,
                                        audit_path=self.path, dispatch_policy=policy)
            self.assertEqual(bridge.call('draft', {'case_id':'synthetic'}, [])['text'], 'synthetic')
            with self.assertRaisesRegex(self.common.StopEgress, 'EGRESS_STOPPED'):
                bridge.call('draft', {'case_id':'synthetic-next'}, [])
        self.assertEqual(counter.read_text(encoding='utf-8'), 'x')
        self.assertEqual(bridge.stop_reason, 'TOKEN_LIMIT')

    def test_broken_bridge_protocol_exit_and_wrapper_timeout_fail_closed(self):
        for fault, body, reason in (
                ('protocol', "print('not-json')", 'BRIDGE_PROTOCOL_ERROR'),
                ('exit', "print(json.dumps({'id':r['id'],'ok':True,'text':'synthetic'}));sys.exit(1)", 'BRIDGE_EXIT_FAILED'),
                ('timeout', 'time.sleep(5)', 'BRIDGE_TIMEOUT')):
            with self.subTest(fault=fault):
                script = Path(self.folder.name) / f'{fault}.py'
                counter = Path(self.folder.name) / f'{fault}-starts'
                script.write_text("import json,sys,time\nfrom pathlib import Path\nr=json.loads(sys.stdin.readline())\np=Path(sys.argv[1]);p.write_text(p.read_text()+'x' if p.exists() else 'x',encoding='utf-8')\n"+body+'\n', encoding='utf-8')
                with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY':'synthetic-only'}):
                    bridge = self.common.Bridge([sys.executable,'-B',str(script),str(counter)], 'SYNTHETIC_EVAL_KEY', True,
                                                timeout=1 if fault == 'timeout' else 10, dispatch_policy=self.policy())
                    for _ in range(2):
                        with self.assertRaisesRegex(self.common.EvalError, reason):
                            bridge.call('draft', {'case_id':'synthetic'}, [])
                self.assertEqual(counter.read_text(encoding='utf-8'), 'x')

    def test_transport_cooldown_waits_remaining_time_before_next_case(self):
        class Clock:
            now = 100.0
            waits = []
            def sleep(self, seconds):
                self.waits.append(seconds)
                self.now += seconds
        clock = Clock()
        self.assertTrue(hasattr(self.common.DispatchPolicy, 'before_case'), 'case cooldown missing')
        self.append('transport_failed', None, None, 'connect')
        lines=[json.loads(line) for line in self.path.read_text(encoding='utf-8').splitlines()]
        lines[-1]['timestamp_ms']=95000
        self.path.write_text(''.join(json.dumps(row)+'\n' for row in lines), encoding='utf-8')
        policy=self.common.DispatchPolicy([self.path],cooldown_seconds=30,clock=lambda:clock.now,sleep=clock.sleep)
        policy.before_case()
        self.assertEqual(clock.waits, [25.0])
        policy.before_dispatch()
        self.assertEqual(clock.waits, [25.0])

    def test_resume_cooldown_uses_ledger_but_auth_or_three_failures_stop_without_sleep(self):
        self.assertTrue(hasattr(self.common.DispatchPolicy, 'before_case'), 'case cooldown missing')
        for _ in range(3):self.append('transport_failed',None,None,'reset')
        waits=[]
        policy=self.common.DispatchPolicy([self.path],cooldown_seconds=30,clock=lambda:100,sleep=waits.append)
        with self.assertRaisesRegex(self.common.StopEgress,'CONSECUTIVE_TRANSPORT_FAILURES'):
            policy.before_case()
        self.assertEqual(waits,[])

    def test_cooldown_rechecks_auth_after_wait_before_admitting(self):
        self.assertTrue(hasattr(self.common.DispatchPolicy, 'before_case'), 'case cooldown missing')
        self.append('transport_failed',None,None,'reset')
        def wait(_):self.append('http_status',403,None)
        policy=self.common.DispatchPolicy([self.path],cooldown_seconds=30,clock=lambda:100,sleep=wait)
        with self.assertRaisesRegex(self.common.StopEgress,'HTTP_403'):
            policy.before_case()


if __name__ == '__main__':
    unittest.main()
