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
from test_support import FAKE_BRIDGE, module


class DispatchPolicyTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'dispatch.jsonl'
        self.common = module('eval_common')

    def policy(self, limit=3000000):
        self.assertTrue(hasattr(self.common, 'DispatchPolicy'), 'ledger admission policy missing')
        return self.common.DispatchPolicy([self.path], token_limit=limit)

    def append(self, code=None, status=200, tokens=10, kind=None):
        index = len(self.path.read_text(encoding='utf-8').splitlines()) if self.path.exists() else 0
        base = dict(request_id=f'synthetic-{index}', case_id=f'case-{index}', purpose='evaluation', model='gpt-6-sol')
        usage = {'total_tokens': tokens} if tokens is not None else None
        # Every request holds what it goes on to use, or one token when its usage never comes back.
        hold = dict(reservation_id=f'r-{index}', reserved_tokens=tokens or 1)
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(base | hold | dict(event='dispatch', dispatch_intent=True, dispatched=False, http_status=None, usage=None))+'\n')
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
        # 99 used and the failed request's hold of one: exactly the limit, which still admits.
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
                script.write_text(FAKE_BRIDGE + "answer({'id':r['id'],'ok':False,'error':{'code':'generation_refused','reason_code':sys.argv[1]}})\n", encoding='utf-8')
                with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY':'synthetic-only'}):
                    # A ledger of its own: the one above already holds this refusal and would stop the bridge first.
                    bridge = self.common.Bridge([sys.executable, '-B', str(script), reason], 'SYNTHETIC_EVAL_KEY', True,
                                                dispatch_policy=self.common.DispatchPolicy([Path(self.folder.name) / (reason + '.jsonl')]))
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
        script.write_text(FAKE_BRIDGE + "answer({'id':r['id'],'ok':False,'error':{'code':'transport_failed','transport_type':'timeout'}})\n", encoding='utf-8')
        with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY': 'synthetic-only'}):
            bridge = self.common.Bridge([sys.executable, '-B', str(script)], 'SYNTHETIC_EVAL_KEY', True, dispatch_policy=self.policy())
            with self.assertRaisesRegex(self.common.EvalError, 'BRIDGE_TRANSPORT_FAILED'): bridge.call('draft', {'case_id':'synthetic'}, [])
            self.assertIsNone(bridge.fatal_code)
            script.write_text(FAKE_BRIDGE + "answer({'id':r['id'],'ok':False,'error':{'code':'http_status','http_status':403}})\n", encoding='utf-8')
            with self.assertRaisesRegex(self.common.StopEgress, 'HTTP_403'): bridge.call('draft', {'case_id':'synthetic'}, [])
            self.assertTrue(bridge.stopped.is_set())

    def test_budget_blocks_process_creation_after_mock_usage_is_settled(self):
        policy = self.policy(limit=100)
        self.append(tokens=99)
        script = Path(self.folder.name) / 'ledger_bridge.py'
        counter = Path(self.folder.name) / 'starts'
        script.write_text(FAKE_BRIDGE + '''from pathlib import Path
p=Path(sys.argv[1]);p.write_text(p.read_text()+'x' if p.exists() else 'x',encoding='utf-8')
base=dict(request_id='new-mock-request',case_id=r['id'],model=r['model'])
with Path(r['audit_path']).open('a',encoding='utf-8') as f:
 f.write(json.dumps(base|dict(event='dispatch',http_status=None,usage=None,reservation_id=r['reservation']['id'],reserved_tokens=r['reservation']['tokens']))+'\\n')
 f.write(json.dumps(base|dict(event='result',http_status=200,usage={'total_tokens':1}))+'\\n')
answer({'id':r['id'],'ok':True,'text':'synthetic','usage':{'total_tokens':1}})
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
                ('exit', "answer({'id':r['id'],'ok':True,'text':'synthetic'});sys.exit(1)", 'BRIDGE_EXIT_FAILED'),
                ('timeout', 'time.sleep(5)', 'BRIDGE_TIMEOUT')):
            with self.subTest(fault=fault):
                script = Path(self.folder.name) / f'{fault}.py'
                counter = Path(self.folder.name) / f'{fault}-starts'
                script.write_text(FAKE_BRIDGE + "import time\nfrom pathlib import Path\np=Path(sys.argv[1]);p.write_text(p.read_text()+'x' if p.exists() else 'x',encoding='utf-8')\n"+body+'\n', encoding='utf-8')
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


class ReservationTests(unittest.TestCase):
    """What a request holds before it is sent counts against the limit until its usage is known."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'dispatch.jsonl'
        self.common = module('eval_common')

    def policy(self, limit=100):
        return self.common.DispatchPolicy([self.path], token_limit=limit)

    def line(self, **fields):
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(fields) + '\n')

    def dispatched(self, request, held=None, reservation=None, **fields):
        """The line the bridge makes durable before a request leaves."""
        hold = {} if held is None else {'reservation_id': reservation or 'r-' + request, 'reserved_tokens': held}
        self.line(request_id=request, event='dispatch', dispatch_intent=True, dispatched=False, usage=None, **hold, **fields)

    def answered(self, request, tokens=None, **fields):
        self.line(request_id=request, event='result', dispatched=True,
                  usage=None if tokens is None else {'total_tokens': tokens}, **{'http_status': 200} | fields)

    def occupied(self, policy=None):
        stats = (policy or self.policy()).snapshot()
        return stats['known_tokens'], stats['reserved_tokens'], stats['occupied_tokens']

    def assertStops(self, reason, action):
        with self.assertRaisesRegex(self.common.StopEgress, '^' + reason + '$'):
            action()

    def test_a_request_in_flight_or_left_by_a_crash_holds_its_reservation(self):
        # No result line: still in flight, or the process that sent it died. Either way a new process sees only this.
        self.dispatched('a', held=60)
        self.assertEqual(self.occupied(), (0, 60, 60))
        self.policy().reserve('r-b', 40)
        self.assertStops('TOKEN_LIMIT', lambda: self.policy().reserve('r-b', 41))

    def test_unknown_usage_keeps_the_hold_and_known_usage_replaces_it(self):
        self.dispatched('a', held=60)
        self.answered('a', code='transport_failed')
        self.assertEqual(self.occupied(), (0, 60, 60))
        self.dispatched('b', held=30)
        self.answered('b', tokens=7)
        self.assertEqual(self.occupied(), (7, 60, 67))
        self.policy().reserve('r-c', 33)
        self.assertStops('TOKEN_LIMIT', lambda: self.policy().reserve('r-c', 34))

    def test_a_reservation_counts_before_its_dispatch_line_exists_and_only_once_after(self):
        policy = self.policy()
        policy.reserve('r-a', 60)
        self.assertEqual(self.occupied(policy), (0, 60, 60))
        # The bridge writes the same id on its dispatch line; the two are one hold, not two.
        self.dispatched('a', held=60, reservation='r-a')
        self.assertEqual(self.occupied(policy), (0, 60, 60))
        policy.reserve('r-b', 40)
        self.assertEqual(self.occupied(policy), (0, 100, 100))

    def test_release_frees_only_a_reservation_whose_request_never_reached_the_ledger(self):
        policy = self.policy()
        policy.reserve('r-a', 60)
        policy.release('r-a')
        self.assertEqual(self.occupied(policy), (0, 0, 0))
        policy.reserve('r-b', 60)
        self.dispatched('b', held=60, reservation='r-b')
        policy.release('r-b')
        self.assertEqual(self.occupied(policy), (0, 60, 60))
        self.assertStops('TOKEN_LIMIT', lambda: policy.reserve('r-c', 41))

    def test_a_request_that_lands_and_is_released_while_the_ledger_is_read_is_still_counted(self):
        policy, test = self.policy(), self
        policy.reserve('r-a', 60)

        class LedgerReadJustBeforeTheLineLands:
            def exists(self):
                return True

            def read_text(self, encoding):
                # The reader gets the ledger as it was; then the dispatch line lands and the bridge process ends.
                text = test.path.read_text(encoding=encoding) if test.path.exists() else ''
                test.dispatched('a', held=60, reservation='r-a')
                policy.release('r-a')
                return text

        policy.paths = [LedgerReadJustBeforeTheLineLands()]
        self.assertEqual(policy.snapshot()['occupied_tokens'], 60)

    def test_a_refused_reservation_stops_the_run_for_good(self):
        policy = self.policy()
        self.dispatched('a', held=60)
        self.assertStops('TOKEN_LIMIT', lambda: policy.reserve('r-b', 41))
        # Nothing in the ledger says so; the stop is remembered, and a request that would fit is refused too.
        self.assertStops('TOKEN_LIMIT', lambda: policy.reserve('r-c', 1))
        self.assertStops('TOKEN_LIMIT', policy.before_dispatch)
        self.assertEqual(policy.snapshot()['stop_reason'], 'TOKEN_LIMIT')
        self.assertEqual(self.occupied(policy), (0, 60, 60))

    def test_usage_above_its_reservation_stops_the_run(self):
        self.dispatched('a', held=10)
        self.answered('a', tokens=10)
        self.policy(limit=1000).before_dispatch()
        self.dispatched('b', held=10)
        self.answered('b', tokens=11)
        self.assertStops('USAGE_EXCEEDED_RESERVATION', self.policy(limit=1000).before_dispatch)

    def test_holds_above_the_limit_in_the_ledger_stop_the_run(self):
        self.dispatched('a', held=60)
        self.dispatched('b', held=40)
        self.policy().before_dispatch()
        self.dispatched('c', held=1)
        self.assertStops('TOKEN_LIMIT', self.policy().before_dispatch)

    def test_a_stopped_run_takes_no_reservation(self):
        self.dispatched('a', held=10)
        self.answered('a', http_status=401, code='http_status')
        policy = self.policy()
        self.assertStops('HTTP_401', lambda: policy.reserve('r-b', 1))
        self.assertEqual(self.occupied(policy), (0, 10, 10))

    def test_a_malformed_reservation_is_refused_without_changing_what_is_held(self):
        policy = self.policy()
        policy.reserve('r-a', 10)
        self.dispatched('b', held=10, reservation='r-b')
        for name, tokens in (('r-c', 0), ('r-c', -1), ('r-c', True), ('r-c', 1.5), ('r-c', '1'), ('two words', 1), ('', 1),
                             ('合成', 1), ('r' * 101, 1), (None, 1), ('r-a', 1), ('r-b', 1)):
            with self.subTest(name=name, tokens=tokens), self.assertRaisesRegex(self.common.EvalError, '^INVALID_RESERVATION$'):
                policy.reserve(name, tokens)
        self.assertEqual(self.occupied(policy), (0, 20, 20))
        self.assertIsNone(policy.snapshot()['stop_reason'])

    def test_a_ledger_with_a_malformed_or_repeated_reservation_is_invalid(self):
        for name, hold in (('tokens without an id', {'reserved_tokens': 5}), ('id without tokens', {'reservation_id': 'r-x'}),
                           ('zero tokens', {'reservation_id': 'r-x', 'reserved_tokens': 0}),
                           ('fractional tokens', {'reservation_id': 'r-x', 'reserved_tokens': 1.5}),
                           ('boolean tokens', {'reservation_id': 'r-x', 'reserved_tokens': True}),
                           ('prose id', {'reservation_id': 'two words', 'reserved_tokens': 5}),
                           ('repeated id', {'reservation_id': 'r-a', 'reserved_tokens': 5})):
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                self.dispatched('a', held=5)
                self.line(request_id='x', event='dispatch', usage=None, **hold)
                with self.assertRaisesRegex(self.common.EvalError, '^DISPATCH_LEDGER_INVALID$'):
                    self.policy().before_dispatch()

    def test_a_request_without_a_reservation_counts_once_its_usage_is_known(self):
        # A line written before reservations existed. Its usage came back, so nothing about it is unknown.
        self.dispatched('a')
        self.answered('a', tokens=99)
        self.assertEqual(self.occupied(), (99, 0, 99))
        self.policy().before_dispatch()
        self.policy().reserve('r-b', 1)
        self.assertIsNone(self.policy().snapshot()['stop_reason'])

    def test_a_request_without_a_reservation_whose_usage_is_unknown_stops_the_run(self):
        # Nothing bounds what such a request cost, so the ledger can no longer keep the limit.
        for name, settle in (
            ('still in flight, or left by a crash', lambda: None),
            ('answered without usage', lambda: self.answered('b')),
            ('answered with half a usage',
             lambda: self.line(request_id='b', event='result', dispatched=True, http_status=200, usage={'prompt_tokens': 5})),
            ('failed in transport', lambda: self.answered('b', http_status=None, code='transport_failed')),
        ):
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                self.dispatched('a', held=10)
                self.answered('a', tokens=7)
                self.dispatched('b')
                settle()
                self.assertStops('UNRESERVED_DISPATCH', self.policy(limit=1000).before_dispatch)
                self.assertStops('UNRESERVED_DISPATCH', lambda: self.policy(limit=1000).reserve('r-c', 1))
                policy = self.policy(limit=1000)
                self.assertEqual(policy.snapshot()['stop_reason'], 'UNRESERVED_DISPATCH')
                # It is a stop, not a number: what is counted stays what is known.
                self.assertEqual(self.occupied(policy), (7, 0, 7))

    def test_an_inherited_ledger_with_such_a_request_cannot_be_continued(self):
        self.dispatched('a')
        self.answered('a', http_status=None, code='transport_failed')
        old = self.path.with_name('old.jsonl')
        self.path.rename(old)
        policy = self.common.DispatchPolicy([old, self.path], token_limit=1000)
        self.assertStops('UNRESERVED_DISPATCH', policy.before_dispatch)
        # What the new ledger adds cannot make the old request known.
        self.dispatched('b', held=10)
        self.answered('b', tokens=5)
        self.assertStops('UNRESERVED_DISPATCH', self.common.DispatchPolicy([old, self.path], token_limit=1000).before_dispatch)

    def test_such_a_request_in_the_ledger_being_written_stops_a_continued_run_too(self):
        old = self.path.with_name('old.jsonl')
        old.write_text('', encoding='utf-8')
        self.dispatched('a')
        self.assertStops('UNRESERVED_DISPATCH', self.common.DispatchPolicy([old, self.path], token_limit=1000).before_dispatch)

    def test_a_refusal_of_another_request_does_not_make_such_a_request_known(self):
        self.dispatched('a')
        self.line(request_id='b', event='refused', dispatched=False, code='reservation_required', usage=None)
        self.assertStops('UNRESERVED_DISPATCH', self.policy().before_dispatch)

    def test_the_whole_ledger_is_read_before_a_request_without_a_reservation_stops_the_run(self):
        # The usage of the first request is the last line. Read to the end, nothing is unknown.
        self.dispatched('a')
        self.dispatched('b', held=10)
        self.answered('b', tokens=5)
        self.answered('a', tokens=20)
        policy = self.policy()
        self.assertEqual(self.occupied(policy), (25, 0, 25))
        policy.before_dispatch()
        self.assertIsNone(policy.snapshot()['stop_reason'])

    def test_every_such_request_has_to_become_known(self):
        self.dispatched('a')
        self.dispatched('b')
        self.answered('b', tokens=5)
        self.assertStops('UNRESERVED_DISPATCH', self.policy().before_dispatch)
        self.answered('a', tokens=5)
        self.policy().before_dispatch()

    def test_a_policy_that_saw_such_a_request_stays_stopped_when_its_usage_arrives(self):
        policy = self.policy()
        self.dispatched('a')
        self.assertStops('UNRESERVED_DISPATCH', policy.before_dispatch)
        self.answered('a', tokens=20)
        self.assertStops('UNRESERVED_DISPATCH', policy.before_dispatch)

    def test_an_earlier_stop_keeps_its_reason_over_a_request_without_a_reservation(self):
        self.dispatched('a')
        self.dispatched('b', held=10)
        self.answered('b', http_status=401, code='http_status')
        self.assertStops('HTTP_401', self.policy().before_dispatch)
        self.path.unlink()
        # The limit was passed by what is known; the unknown request changes nothing about that.
        self.dispatched('a')
        self.dispatched('b', held=100)
        self.answered('b', tokens=100)
        self.assertStops('TOKEN_LIMIT', self.policy().before_dispatch)

    def test_a_ledger_that_ends_malformed_is_invalid_whatever_it_held_before(self):
        self.dispatched('a')
        self.line(request_id='x', event='no_such_event')
        policy = self.policy()
        with self.assertRaisesRegex(self.common.EvalError, '^DISPATCH_LEDGER_INVALID$'):
            policy.before_dispatch()
        self.assertIsNone(policy.stop_reason)

    def test_reservations_not_yet_in_the_ledger_add_up_and_release_frees_only_its_own(self):
        policy = self.policy()
        policy.reserve('r-a', 40)
        policy.reserve('r-b', 40)
        self.assertEqual(self.occupied(policy), (0, 80, 80))
        policy.release('r-a')
        policy.release('r-a')  # A second time, and an id never taken: nothing else is freed.
        policy.release('r-z')
        self.assertEqual(self.occupied(policy), (0, 40, 40))
        policy.reserve('r-c', 40)
        self.assertStops('TOKEN_LIMIT', lambda: policy.reserve('r-d', 21))

    def test_holds_in_an_inherited_ledger_count_and_its_ids_stay_used(self):
        self.dispatched('a', held=60)
        self.dispatched('b', held=30)
        self.answered('b', tokens=7)
        old = self.path.with_name('old.jsonl')
        self.path.rename(old)
        policy = self.common.DispatchPolicy([old, self.path], token_limit=100)
        self.assertEqual(self.occupied(policy), (7, 60, 67))
        with self.assertRaisesRegex(self.common.EvalError, '^INVALID_RESERVATION$'):
            policy.reserve('r-a', 1)
        policy.reserve('r-c', 33)
        self.assertStops('TOKEN_LIMIT', lambda: self.common.DispatchPolicy([old, self.path], token_limit=100).reserve('r-d', 34))
        self.dispatched('x', held=1, reservation='r-b')
        with self.assertRaisesRegex(self.common.EvalError, '^DISPATCH_LEDGER_INVALID$'):
            policy.before_dispatch()

    def test_known_usage_and_holds_together_above_the_limit_stop_the_run(self):
        self.dispatched('a', held=60)
        self.answered('a', tokens=50)
        self.dispatched('b', held=50)
        self.policy().before_dispatch()
        self.dispatched('c', held=1)
        self.assertStops('TOKEN_LIMIT', self.policy().before_dispatch)

    def test_a_refusal_on_the_same_line_keeps_its_own_reason(self):
        self.dispatched('a', held=10)
        self.answered('a', tokens=11, http_status=401, code='http_status')
        self.assertStops('HTTP_401', self.policy(limit=1000).before_dispatch)
        self.path.unlink()
        self.dispatched('a', held=10)
        self.dispatched('b')
        self.answered('b', tokens=95, http_status=401, code='http_status')
        self.assertStops('HTTP_401', self.policy().before_dispatch)

    def test_an_answer_without_a_usable_total_keeps_the_hold(self):
        for name, usage in (('no usage', None), ('empty', {}), ('prompt only', {'prompt_tokens': 5}),
                            ('completion only', {'completion_tokens': 5})):
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                self.dispatched('a', held=60)
                self.line(request_id='a', event='result', dispatched=True, http_status=200, usage=usage)
                self.assertEqual(self.occupied(), (0, 60, 60))

    def test_a_settled_request_not_yet_released_counts_once_and_its_id_stays_used(self):
        policy = self.policy()
        policy.reserve('r-a', 60)
        self.dispatched('a', held=60, reservation='r-a')
        self.answered('a', tokens=7)
        self.assertEqual(self.occupied(policy), (7, 0, 7))
        policy.release('r-a')
        with self.assertRaisesRegex(self.common.EvalError, '^INVALID_RESERVATION$'):
            policy.reserve('r-a', 1)

    def test_an_id_with_a_line_break_or_a_negative_amount_is_refused_in_both_places(self):
        policy = self.policy()
        for name in ('r-1\n', 'a/b', 'a"b'):
            with self.subTest(name=name), self.assertRaisesRegex(self.common.EvalError, '^INVALID_RESERVATION$'):
                policy.reserve(name, 1)
        for name, hold in (('negative tokens', {'reservation_id': 'r-x', 'reserved_tokens': -5}),
                           ('id ending in a line break', {'reservation_id': 'r-x\n', 'reserved_tokens': 5})):
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                self.line(request_id='x', event='dispatch', usage=None, **hold)
                with self.assertRaisesRegex(self.common.EvalError, '^DISPATCH_LEDGER_INVALID$'):
                    self.policy().before_dispatch()

    def test_a_snapshot_under_way_cannot_write_back_over_a_refused_reservation(self):
        import threading
        paused, refused, here = threading.Event(), threading.Event(), threading.local()

        class Policy(self.common.DispatchPolicy):
            # Holds the snapshot thread between reading the stop and writing it back.
            @property
            def stop_reason(self):
                value = self.__dict__.get('stop')
                if getattr(here, 'pause', False):
                    here.pause = False
                    paused.set()
                    refused.wait(.3)
                return value

            @stop_reason.setter
            def stop_reason(self, value):
                self.__dict__['stop'] = value

        policy = Policy([self.path], token_limit=100)

        def snapshot():
            here.pause = True
            policy.snapshot()

        thread = threading.Thread(target=snapshot)
        thread.start()
        self.assertTrue(paused.wait(10))
        self.assertStops('TOKEN_LIMIT', lambda: policy.reserve('r-a', 101))
        refused.set()
        thread.join(timeout=10)
        # The only record of that refusal is in this object; a request that would fit is still refused.
        self.assertStops('TOKEN_LIMIT', lambda: policy.reserve('r-b', 1))

    def test_threads_reserving_at_once_cannot_hold_more_than_the_limit(self):
        import threading
        import time
        policy, barrier, outcomes = self.policy(), threading.Barrier(8), []

        class SlowEmptyLedger:
            def exists(self):
                # Long enough that, without the lock, every thread reads the ledger before any of them holds.
                time.sleep(.05)
                return False

        policy.paths = [SlowEmptyLedger()]

        def reserve(index):
            barrier.wait()
            try:
                policy.reserve(f'r-{index}', 60)
                outcomes.append('held')
            except self.common.StopEgress as stop:
                outcomes.append(str(stop))

        threads = [threading.Thread(target=reserve, args=(index,)) for index in range(8)]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=10)
        self.assertEqual(sorted(outcomes), ['TOKEN_LIMIT'] * 7 + ['held'])
        self.assertEqual(self.occupied(policy), (0, 60, 60))


if __name__ == '__main__':
    unittest.main()
