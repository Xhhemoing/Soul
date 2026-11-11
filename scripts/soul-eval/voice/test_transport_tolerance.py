"""Synthetic checks for D134: a dispatch that got no reply is held, cooled down and sent again, within fixed stops."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import random
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import evaluation
import run
import stability
from run import Budget, StopRun
from test_stability import actual_reply, synthetic_sets, synthetic_source, write_jsonl

MATERIAL = {'A': '合成甲', 'B': '合成乙'}
# What the Rust bridge answers when the connection was reset before any response began.
UNANSWERED = {'ok': False, 'code': 'TRANSPORT_FAILED', 'scoreable': False, 'dispatched': True, 'http_status': None,
              'elapsed_ms': 7, 'usage': None, 'source': None, 'degraded': None,
              'error': {'code': 'transport_failed', 'http_status': None, 'status': None, 'transport_type': 'reset',
                        'transport_phase': 'unknown', 'transport_detail': 'incomplete_message'}}
USAGE = {'prompt_tokens': 10, 'completion_tokens': 4}
STATE_KEYS = ('tokens', 'reserved', 'held', 'calls', 'dispatches', 'transport_failures',
              'consecutive_transport_failures', 'stopped', 'stop_code')


def answered(**changes):
    return {'ok': True, 'text': '{"human":"A"}', 'scoreable': True, 'source': 'user_endpoint', 'degraded': None,
            'usage': USAGE, **changes}


def refused(code, **changes):
    return {'ok': False, 'code': code, 'scoreable': False, 'usage': None, **changes}


def failure(**error):
    """A transport failure whose error metadata differs from UNANSWERED in ``error``."""
    return UNANSWERED | {'error': UNANSWERED['error'] | error}


def line(kind, number, tokens, case='c1'):
    return {'event': kind, 'case_id': case, 'operation': f'blind-{number:05d}', 'tokens': tokens}


def events(ledger):
    return [json.loads(text) for text in Path(ledger).read_text(encoding='utf-8').splitlines()]


def counts(budget):
    return (budget.used, budget.reserved, budget.held, budget.dispatches, budget.transport_failures,
            budget.consecutive_transport_failures)


class BridgeCase(unittest.TestCase):
    """run.Bridge over a scripted bridge process: ``answer(n)`` is what the n-th dispatch gets back."""

    def setUp(self):
        # Only the injected wait may be used: a real sleep fails the test instead of taking 30 seconds.
        patcher = patch('time.sleep', side_effect=AssertionError('the injected wait was not used'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def scenario(self, answer, maximum=100_000, reservation=90, refused_preparations=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder, self.steps, self.requests, self.ledger_at_wait = Path(temp.name), [], [], []

        def wait(seconds):
            self.steps.append(('wait', seconds))
            self.ledger_at_wait.append([event['event'] for event in events(self.folder / 'ledger.jsonl')])

        def invoke(request, dispatch):
            number = int(request['id'].removeprefix('replay-'))
            self.steps.append(('dispatch' if dispatch else 'prepare', number))
            if not dispatch:
                if number in (refused_preparations or {}):
                    return refused_preparations[number]
                return {'ok': True, 'reservation_tokens': reservation(number) if callable(reservation) else reservation}
            self.requests.append(request)
            return answer(len(self.requests))

        bridge = run.Bridge('unused', Budget(maximum, self.folder / 'ledger.jsonl'), self.folder,
                            synthetic_endpoint='http://127.0.0.1:9', sleep=wait)
        if answer is not None:
            patcher = patch.object(bridge, 'invoke', side_effect=invoke)
            patcher.start()
            self.addCleanup(patcher.stop)
        return bridge

    def judge(self, bridge, calls):
        """The fixed code that stopped ``calls`` judgments, or None when every one of them was answered."""
        try:
            for index in range(calls):
                bridge.call({'case_id': f'c{index}'}, 'blind', MATERIAL)
        except StopRun as stop:
            return str(stop)
        return None

    def ledger(self):
        return events(self.folder / 'ledger.jsonl')


class ResendTests(BridgeCase):
    def test_one_unanswered_dispatch_is_held_cooled_down_and_sent_again_as_a_new_request(self):
        bridge = self.scenario(lambda n: UNANSWERED if n == 1 else answered(), reservation=lambda n: (90, 70)[n - 1])
        self.assertEqual('{"human":"A"}', bridge.call({'case_id': 'c1'}, 'blind', MATERIAL))
        self.assertEqual([line('dispatch_reserved', 1, 90), line('transport_failed', 1, 90),
                          line('dispatch_reserved', 2, 70), line('result', 2, 14)], self.ledger())
        # The whole first reservation stays held; it is neither released nor counted as zero.
        self.assertEqual((14, 0, 90, 2, 1, 0), counts(bridge.budget))
        self.assertEqual(({}, False), (bridge.budget.pending, bridge.budget.stopped))
        # The failure is in the ledger before the wait, and the wait is over before the next process starts.
        self.assertEqual([('prepare', 1), ('dispatch', 1), ('wait', 30), ('prepare', 2), ('dispatch', 2)], self.steps)
        self.assertEqual([['dispatch_reserved', 'transport_failed']], self.ledger_at_wait)
        first, second = self.requests
        self.assertEqual(('replay-00001', 'replay-00002'), (first['id'], second['id']))
        self.assertEqual({k: v for k, v in first.items() if k != 'id'}, {k: v for k, v in second.items() if k != 'id'})
        self.assertEqual(('blind', MATERIAL), (second['operation'], second['material']))
        self.assertEqual(['00001-request.json', '00001-response.json', '00002-request.json', '00002-response.json',
                          'ledger.jsonl'], sorted(path.name for path in self.folder.iterdir()))
        saved = [json.loads((self.folder / f'0000{n}-{kind}.json').read_text(encoding='utf-8'))
                 for n in (1, 2) for kind in ('request', 'response')]
        self.assertEqual([first, UNANSWERED, second, answered()], saved)

    def test_a_failure_while_connecting_or_before_a_whole_response_head_arrived_is_sent_again(self):
        # The phases and details of a connection that was refused, timed out, closed or reset without a reply.
        for changes in ({'transport_phase': 'connect', 'transport_type': 'connect', 'transport_detail': 'unknown'},
                        {'transport_phase': 'unknown'}, {'transport_phase': 'unknown', 'transport_detail': 'unknown'},
                        {'transport_phase': 'unknown', 'transport_type': 'timeout', 'transport_detail': 'canceled'},
                        {'transport_phase': 'unknown', 'transport_detail': 'channel_closed'}):
            with self.subTest(changes):
                bridge = self.scenario(lambda n: failure(**changes) if n == 1 else answered())
                self.assertEqual('{"human":"A"}', bridge.call({'case_id': 'c1'}, 'blind', MATERIAL))
                self.assertEqual((14, 0, 90, 2, 1, 0), counts(bridge.budget))
                self.assertEqual([('wait', 30)], [step for step in self.steps if step[0] == 'wait'])

    def test_three_unanswered_dispatches_in_a_row_stop_the_run_before_a_fourth(self):
        bridge = self.scenario(lambda n: UNANSWERED)
        with self.assertRaisesRegex(StopRun, '^CONSECUTIVE_TRANSPORT_FAILURES$'):
            bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
        steps = [('prepare', 1), ('dispatch', 1), ('wait', 30), ('prepare', 2), ('dispatch', 2), ('wait', 30),
                 ('prepare', 3), ('dispatch', 3)]
        self.assertEqual(steps, self.steps)
        ledger = self.ledger()
        self.assertEqual([line(kind, n, 90) for n in (1, 2, 3) for kind in ('dispatch_reserved', 'transport_failed')],
                         ledger[:-1])
        # The stop line says what is used, still in flight and held for good.
        self.assertEqual({'event': 'stop', 'code': 'CONSECUTIVE_TRANSPORT_FAILURES', 'used': 0, 'reserved': 0,
                          'held': 270, 'max_tokens': 100_000}, ledger[-1])
        self.assertEqual((0, 0, 270, 3, 3, 3), counts(bridge.budget))
        self.assertTrue(bridge.budget.stopped)
        with self.assertRaisesRegex(StopRun, '^RUN_ALREADY_STOPPED$'):
            bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
        self.assertEqual(steps, self.steps)
        self.assertFalse((self.folder / '00004-request.json').exists())

    def test_an_answer_ends_a_run_of_unanswered_dispatches(self):
        bridge = self.scenario(lambda n: UNANSWERED if n in (1, 2, 4, 5) else answered())
        self.assertIsNone(self.judge(bridge, 2))
        self.assertEqual((28, 0, 360, 6, 4, 0), counts(bridge.budget))
        self.assertEqual([('wait', 30)] * 4, [step for step in self.steps if step[0] == 'wait'])
        bridge = self.scenario(lambda n: UNANSWERED if n in (1, 2, 4, 5, 6) else answered())
        self.assertEqual('CONSECUTIVE_TRANSPORT_FAILURES', self.judge(bridge, 2))
        self.assertEqual((14, 0, 450, 6, 5, 3), counts(bridge.budget))

    def test_after_twenty_dispatches_more_than_a_tenth_unanswered_stops_the_run(self):
        # (unanswered dispatches, the dispatch the run stops at): 3/20, 3/21 after a tolerated 2/19, 3/29.
        for unanswered, last in (({5, 12, 20}, 20), ({5, 19, 21}, 21), ({2, 9, 29}, 29)):
            with self.subTest(unanswered=unanswered):
                bridge = self.scenario(lambda n: UNANSWERED if n in unanswered else answered())
                self.assertEqual('TRANSPORT_FAILURE_RATE', self.judge(bridge, 40))
                self.assertEqual(last, len(self.requests))
                self.assertEqual((last, 3, 1, True), (*counts(bridge.budget)[3:], bridge.budget.stopped))
                self.assertEqual([('wait', 30)] * 2, [step for step in self.steps if step[0] == 'wait'])
                ledger = self.ledger()
                self.assertEqual(('stop', 'TRANSPORT_FAILURE_RATE'), (ledger[-1]['event'], ledger[-1]['code']))
                self.assertEqual(('transport_failed', f'blind-{last:05d}'), (ledger[-2]['event'], ledger[-2]['operation']))

    def test_the_share_is_judged_after_an_answered_dispatch_too(self):
        # Three of the first nineteen dispatches got no reply; the twentieth is answered and makes it 3/20.
        # The main evaluation stack judges every ledger line the same way (dispatch_policy.py).
        bridge = self.scenario(lambda n: UNANSWERED if n in {5, 12, 19} else answered())
        self.assertEqual('TRANSPORT_FAILURE_RATE', self.judge(bridge, 40))
        self.assertEqual(20, len(self.requests))
        self.assertEqual((17 * 14, 0, 270, 20, 3, 0, True), (*counts(bridge.budget), bridge.budget.stopped))
        ledger = self.ledger()
        self.assertEqual(('stop', 'TRANSPORT_FAILURE_RATE'), (ledger[-1]['event'], ledger[-1]['code']))
        self.assertEqual(line('result', 20, 14, 'c16'), ledger[-2])
        self.assertEqual([('wait', 30)] * 3, [step for step in self.steps if step[0] == 'wait'])
        self.assertFalse((self.folder / '00021-request.json').exists())

    def test_exactly_a_tenth_unanswered_or_fewer_than_twenty_dispatches_do_not_stop_the_run(self):
        # (unanswered dispatches, judgments asked, dispatches made): 2/20 and 3/30 are exactly a tenth;
        # 2/10 and 2/19 are above a tenth but below twenty dispatches.
        for unanswered, calls, dispatches in (({5, 20}, 25, 27), ({2, 9, 30}, 30, 33), ({3, 9}, 8, 10),
                                              ({5, 19}, 18, 20)):
            with self.subTest(unanswered=unanswered):
                bridge = self.scenario(lambda n: UNANSWERED if n in unanswered else answered())
                self.assertIsNone(self.judge(bridge, calls))
                self.assertEqual(dispatches, len(self.requests))
                self.assertEqual((14 * calls, 0, 90 * len(unanswered), dispatches, len(unanswered), 0),
                                 counts(bridge.budget))
                self.assertFalse(bridge.budget.stopped)
                self.assertNotIn('stop', [event['event'] for event in self.ledger()])

    def test_three_in_a_row_is_the_reported_reason_when_the_share_is_also_passed(self):
        bridge = self.scenario(lambda n: UNANSWERED if n in (18, 19, 20) else answered())
        self.assertEqual('CONSECUTIVE_TRANSPORT_FAILURES', self.judge(bridge, 40))
        self.assertEqual(20, len(self.requests))

    def test_a_held_reservation_counts_against_the_limit_of_the_request_sent_again(self):
        # 14 used + 90 held + 90 for the resend pass 190; without the held 90 the resend would fit.
        bridge = self.scenario(lambda n: UNANSWERED if n == 2 else answered(), maximum=190)
        bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
        with self.assertRaisesRegex(StopRun, '^TOKEN_LIMIT_BEFORE_DISPATCH$'):
            bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
        self.assertEqual([('prepare', 1), ('dispatch', 1), ('prepare', 2), ('dispatch', 2), ('wait', 30), ('prepare', 3)],
                         self.steps)
        ledger = self.ledger()
        self.assertEqual([line('dispatch_reserved', 1, 90), line('result', 1, 14), line('dispatch_reserved', 2, 90),
                          line('transport_failed', 2, 90)], ledger[:-1])
        self.assertEqual(('stop', 'TOKEN_LIMIT_BEFORE_DISPATCH'), (ledger[-1]['event'], ledger[-1]['code']))
        self.assertEqual((14, 0, 90, 2, 1, 1), counts(bridge.budget))

    def test_a_failure_the_ledger_could_not_record_is_not_followed_by_a_wait_or_another_process(self):
        bridge = self.scenario(lambda n: UNANSWERED)
        record = bridge.budget.record

        def failing(value):
            if value['event'] == 'transport_failed':
                raise OSError('synthetic disk failure')
            record(value)

        with patch.object(bridge.budget, 'record', side_effect=failing), self.assertRaises(OSError):
            bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
        self.assertEqual([('prepare', 1), ('dispatch', 1)], self.steps)
        self.assertEqual([line('dispatch_reserved', 1, 90)], self.ledger())
        self.assertEqual((0, 90, 0, {('c1', 'blind-00001'): 90}),
                         (bridge.budget.used, bridge.budget.reserved, bridge.budget.held, bridge.budget.pending))

    def test_a_preparation_refused_for_the_request_sent_again_stops_without_a_second_dispatch(self):
        bridge = self.scenario(lambda n: UNANSWERED, refused_preparations={2: refused('APPROVAL_REFUSED')})
        with self.assertRaisesRegex(StopRun, '^APPROVAL_REFUSED$'):
            bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
        self.assertEqual([('prepare', 1), ('dispatch', 1), ('wait', 30), ('prepare', 2)], self.steps)
        self.assertEqual(['dispatch_reserved', 'transport_failed', 'stop'], [event['event'] for event in self.ledger()])


class ImmediateStopTests(BridgeCase):
    def stopped_at_once(self, bridge, code, settled):
        with self.assertRaisesRegex(StopRun, f'^{code}$'):
            bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
        with self.assertRaisesRegex(StopRun, '^RUN_ALREADY_STOPPED$'):
            bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
        ledger = events(self.folder / 'ledger.jsonl')
        self.assertEqual(['dispatch_reserved'] + ['result'] * settled + ['stop'], [event['event'] for event in ledger])
        self.assertEqual(code, ledger[-1]['code'])
        self.assertEqual((0, 1, 0, 0), counts(bridge.budget)[2:])
        self.assertEqual(0 if settled else 90, bridge.budget.reserved)
        self.assertFalse((self.folder / '00002-request.json').exists())

    def test_every_other_failed_or_unusable_answer_stops_at_the_first_dispatch_without_a_wait(self):
        known = {'usage': USAGE}
        for code, answer, settled in (
                ('HTTP_401', refused('HTTP_401', http_status=401), 0),
                ('APPROVAL_REFUSED', refused('APPROVAL_REFUSED', dispatched=False), 0),
                ('HTTP_ERROR', refused('HTTP_ERROR', http_status=503), 0),
                ('TRANSPORT_REFUSED', refused('TRANSPORT_REFUSED'), 0),
                ('BRIDGE_FAILED', refused('TRANSPORT_FAILED_AGAIN'), 0),
                ('BRIDGE_FAILED', 'TRANSPORT_FAILED', 0),
                ('USAGE_UNKNOWN', answered(usage=None), 0),
                ('USAGE_UNKNOWN', answered(usage=None, code='TRANSPORT_FAILED'), 0),
                ('USAGE_EXCEEDED_RESERVATION', answered(usage={'prompt_tokens': 90, 'completion_tokens': 1}), 1),
                ('DEGRADED_REPLY', answered(source='tone_template', degraded='reply_empty', scoreable=False), 1),
                ('UNSCORABLE_REPLY', answered(scoreable=False), 1),
                ('REPLY_INVALID', refused('REPLY_INVALID', **known), 1),
                ('REPLY_INVALID', answered(text=' '), 1),
                # No reply is the only tolerated case; an answer whose usage came back is settled and stops as before.
                ('TRANSPORT_FAILED', UNANSWERED | known, 1),
                # A response that began and broke off is not "no reply": soul-egress reads the body before it
                # looks at the status, so a 401 whose body was cut short arrives here as this failure.
                ('TRANSPORT_FAILED', failure(transport_phase='response'), 0),
                ('TRANSPORT_FAILED', failure(transport_phase='body'), 0),
                ('TRANSPORT_FAILED', failure(transport_phase=None), 0),
                ('TRANSPORT_FAILED', UNANSWERED | {'error': {'code': 'transport_failed'}}, 0),
                ('TRANSPORT_FAILED', UNANSWERED | {'error': None}, 0),
                ('TRANSPORT_FAILED', {key: value for key, value in UNANSWERED.items() if key != 'error'}, 0),
                # Bytes that were not a response head did come back, whatever they were.
                ('TRANSPORT_FAILED', failure(transport_detail='http_parse'), 0),
                ('TRANSPORT_FAILED', failure(transport_detail='http_parse_status'), 0),
                # The same metadata under another code, or without a plain refusal, is not "no reply" either.
                ('HTTP_401', UNANSWERED | {'code': 'HTTP_401'}, 0),
                ('BRIDGE_FAILED', UNANSWERED | {'code': 'TRANSPORT_FAILED_AGAIN'}, 0),
                ('TRANSPORT_FAILED', UNANSWERED | {'ok': None}, 0),
                # Any status, and any usage that is not plainly absent, is something that came back.
                ('TRANSPORT_FAILED', UNANSWERED | {'http_status': 401}, 0),
                ('TRANSPORT_FAILED', UNANSWERED | {'http_status': 0}, 0),
                ('TRANSPORT_FAILED', failure(http_status=401), 0),
                ('TRANSPORT_FAILED', failure(http_status=0), 0),
                ('TRANSPORT_FAILED', failure(status=503), 0),
                ('TRANSPORT_FAILED', failure(status=0), 0),
                ('TRANSPORT_FAILED', UNANSWERED | {'usage': {}}, 0),
                ('TRANSPORT_FAILED', UNANSWERED | {'usage': {'prompt_tokens': 10}}, 0),
                ('TRANSPORT_FAILED', UNANSWERED | {'usage': {'prompt_tokens': -1, 'completion_tokens': 4}}, 0),
                ('TRANSPORT_FAILED', UNANSWERED | {'usage': '14'}, 0)):
            with self.subTest(code=code, answer=answer):
                bridge = self.scenario(lambda n: answer)
                self.stopped_at_once(bridge, code, settled)
                self.assertEqual([('prepare', 1), ('dispatch', 1)], self.steps)

    def test_a_failed_bridge_process_stops_at_the_first_dispatch_without_a_wait(self):
        prepared = SimpleNamespace(returncode=0, stdout=json.dumps({'ok': True, 'reservation_tokens': 90}))
        for name, outcome in (('exit code', SimpleNamespace(returncode=1, stdout=json.dumps(UNANSWERED))),
                              ('unreadable output', SimpleNamespace(returncode=0, stdout='not json')),
                              ('timeout', subprocess.TimeoutExpired('bridge', 180))):
            with self.subTest(name):
                # The real Bridge.invoke over a scripted process; a failed process is never read as "no reply".
                bridge, modes = self.scenario(None), []

                def process(command, **_):
                    modes.append(command[1])
                    if command[1] == '--prepare':
                        return prepared
                    if isinstance(outcome, Exception):
                        raise outcome
                    return outcome

                with patch('run.subprocess.run', side_effect=process):
                    self.stopped_at_once(bridge, 'BRIDGE_PROCESS_FAILED', 0)
                self.assertEqual((['--prepare', '--dispatch'], []), (modes, self.steps))

    def test_a_refused_preparation_or_a_request_over_the_limit_never_dispatches(self):
        for code, changes in (('PREPARATION_REFUSED', {'refused_preparations': {1: refused('NOT_A_FIXED_CODE')}}),
                              ('ORIGIN_REFUSED', {'refused_preparations': {1: refused('ORIGIN_REFUSED')}}),
                              ('TOKEN_LIMIT_BEFORE_DISPATCH', {'maximum': 89})):
            with self.subTest(code=code):
                bridge = self.scenario(lambda n: UNANSWERED, **changes)
                with self.assertRaisesRegex(StopRun, f'^{code}$'):
                    bridge.call({'case_id': 'c1'}, 'blind', MATERIAL)
                self.assertEqual([('prepare', 1)], self.steps)
                self.assertEqual([('stop', code)], [(event['event'], event['code']) for event in self.ledger()])


class BudgetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ledger = Path(temp.name) / 'ledger.jsonl'

    def test_no_reply_keeps_its_whole_reservation_out_of_reach_for_the_rest_of_the_run(self):
        budget = Budget(100, self.ledger)
        budget.reserve('c1', 'blind-00001', 60)
        run.settle_response(budget, 'c1', 'blind-00001', UNANSWERED)
        self.assertEqual((0, 0, 60, 1, 1, 1), counts(budget))
        self.assertEqual(({}, False), (budget.pending, budget.stopped))
        self.assertEqual([line('dispatch_reserved', 1, 60), line('transport_failed', 1, 60)], events(self.ledger))
        budget.reserve('c1', 'blind-00002', 40)
        budget.settle('c1', 'blind-00002', 40)
        self.assertEqual((40, 0, 60, 2, 1, 0), counts(budget))
        with self.assertRaisesRegex(StopRun, '^TOKEN_LIMIT_BEFORE_DISPATCH$'):
            budget.reserve('c1', 'blind-00003', 1)
        self.assertEqual(['dispatch_reserved', 'transport_failed', 'dispatch_reserved', 'result', 'stop'],
                         [event['event'] for event in events(self.ledger)])

    def test_a_held_reservation_leaves_exactly_the_rest_of_the_limit(self):
        for amount, fits in ((40, True), (41, False)):
            with self.subTest(amount=amount):
                self.ledger.unlink(missing_ok=True)
                budget = Budget(100, self.ledger)
                budget.reserve('c1', 'blind-00001', 60)
                run.settle_response(budget, 'c1', 'blind-00001', UNANSWERED)
                if fits:
                    budget.reserve('c1', 'blind-00002', amount)
                    self.assertEqual((0, 40, 60), (budget.used, budget.reserved, budget.held))
                else:
                    with self.assertRaisesRegex(StopRun, '^TOKEN_LIMIT_BEFORE_DISPATCH$'):
                        budget.reserve('c1', 'blind-00002', amount)
                    self.assertEqual(['dispatch_reserved', 'transport_failed', 'stop'],
                                     [event['event'] for event in events(self.ledger)])

    def test_a_held_reservation_cannot_be_settled_or_given_up_later(self):
        for answer in (answered(usage={'prompt_tokens': 0, 'completion_tokens': 0}), UNANSWERED):
            with self.subTest(answer=answer['ok']):
                self.ledger.unlink(missing_ok=True)
                budget = Budget(100, self.ledger)
                budget.reserve('c1', 'blind-00001', 60)
                run.settle_response(budget, 'c1', 'blind-00001', UNANSWERED)
                with self.assertRaisesRegex(StopRun, '^INVALID_USAGE$'):
                    run.settle_response(budget, 'c1', 'blind-00001', answer)
                self.assertEqual((0, 0, 60, True), (budget.used, budget.reserved, budget.held, budget.stopped))
                self.assertEqual(['dispatch_reserved', 'transport_failed', 'stop'],
                                 [event['event'] for event in events(self.ledger)])


class LedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ledger = Path(temp.name) / 'ledger.jsonl'

    def write(self, *lines, maximum=1000):
        write_jsonl(self.ledger, [{'event': 'session', 'max_tokens': maximum}, *lines])

    def state(self, *lines, maximum=1000):
        self.write(*lines, maximum=maximum)
        return stability.ledger_state(self.ledger, maximum)

    def session(self, dispatches, unanswered, tokens=60, usage=14):
        """A settled session: every dispatch got a result, or no reply when its number is in ``unanswered``."""
        return [line(kind, n, amount) for n in range(1, dispatches + 1)
                for kind, amount in (('dispatch_reserved', tokens),
                                     ('transport_failed', tokens) if n in unanswered else ('result', usage))]

    def test_a_held_reservation_is_reported_apart_from_an_unsettled_one(self):
        lines = [line('dispatch_reserved', 1, 60), line('transport_failed', 1, 60),
                 line('dispatch_reserved', 2, 70), line('result', 2, 40)]
        self.assertEqual({'tokens': 40, 'reserved': 0, 'held': 60, 'max_tokens': 1000, 'calls': 2, 'dispatches': 2,
                          'transport_failures': 1, 'consecutive_transport_failures': 0, 'stopped': False,
                          'stop_code': None}, self.state(*lines))
        state = self.state(*lines, line('dispatch_reserved', 3, 50))
        self.assertEqual((40, 50, 60, 3, 3, 1, 0, False, None), tuple(state[key] for key in STATE_KEYS))
        with self.assertRaisesRegex(ValueError, '^SESSION_HAS_UNSETTLED_REQUEST$'):
            stability.session_budget(self.ledger, 1000)

    def test_a_session_left_with_only_held_reservations_continues_with_its_counts(self):
        self.write(*self.session(4, {2}))
        budget = stability.session_budget(self.ledger, 1000)
        self.assertEqual((42, 0, 60, 4, 1, 0), counts(budget))
        self.assertEqual(({}, False), (budget.pending, budget.stopped))
        budget.reserve('c1', 'blind-00005', 1000 - 42 - 60)
        budget.settle('c1', 'blind-00005', 1)
        with self.assertRaisesRegex(StopRun, '^TOKEN_LIMIT_BEFORE_DISPATCH$'):
            stability.session_budget(self.ledger, 1000).reserve('c1', 'blind-00006', 1000 - 43 - 60 + 1)

    def test_a_run_of_failures_and_the_share_of_failures_carry_over_into_the_next_stage(self):
        # (earlier dispatches, the unanswered ones, the run of failures they end with,
        #  what one more unanswered dispatch does)
        for dispatches, unanswered, streak, code in ((3, {2, 3}, 2, 'CONSECUTIVE_TRANSPORT_FAILURES'),
                                                     (3, {1, 3}, 1, None),
                                                     (19, {5, 12}, 0, 'TRANSPORT_FAILURE_RATE'),
                                                     (19, {12}, 0, None), (18, {5, 12}, 0, None)):
            with self.subTest(dispatches=dispatches, unanswered=unanswered):
                self.write(*self.session(dispatches, unanswered), maximum=3000)
                budget = stability.session_budget(self.ledger, 3000)
                self.assertEqual((dispatches, len(unanswered), streak), counts(budget)[3:])
                budget.reserve('c1', f'blind-{dispatches + 1:05d}', 60)
                if code:
                    with self.assertRaisesRegex(StopRun, f'^{code}$'):
                        run.settle_response(budget, 'c1', f'blind-{dispatches + 1:05d}', UNANSWERED)
                    self.assertEqual((True, code), tuple(stability.ledger_state(self.ledger, 3000)[key]
                                                         for key in ('stopped', 'stop_code')))
                else:
                    run.settle_response(budget, 'c1', f'blind-{dispatches + 1:05d}', UNANSWERED)
                    self.assertFalse(budget.stopped)
                    self.assertEqual((dispatches + 1, len(unanswered) + 1, streak + 1), counts(budget)[3:])

    def test_a_ledger_past_a_threshold_is_stopped_even_when_the_stop_line_was_never_written(self):
        consecutive = [line(kind, n, 60) for n in (1, 2, 3) for kind in ('dispatch_reserved', 'transport_failed')]
        later = [line('dispatch_reserved', 4, 60), line('result', 4, 14)]
        for name, lines, code in (('three in a row', consecutive, 'CONSECUTIVE_TRANSPORT_FAILURES'),
                                  ('an answer after three in a row', consecutive + later,
                                   'CONSECUTIVE_TRANSPORT_FAILURES'),
                                  ('an answer and a single failure after three in a row', consecutive + later
                                   + [line('dispatch_reserved', 5, 60), line('transport_failed', 5, 60)],
                                   'CONSECUTIVE_TRANSPORT_FAILURES'),
                                  ('three of twenty', self.session(20, {5, 12, 20}), 'TRANSPORT_FAILURE_RATE'),
                                  ('an answer that makes it three of twenty', self.session(20, {5, 12, 19}),
                                   'TRANSPORT_FAILURE_RATE'),
                                  ('answers after three of twenty', self.session(20, {5, 12, 20})
                                   + [line(kind, n, amount) for n in range(21, 41)
                                      for kind, amount in (('dispatch_reserved', 60), ('result', 14))],
                                   'TRANSPORT_FAILURE_RATE')):
            for stop in ([], [{'event': 'stop', 'code': code, 'used': 0, 'reserved': 0, 'max_tokens': 3000}]):
                with self.subTest(name, stop_recorded=bool(stop)):
                    state = self.state(*lines, *stop, maximum=3000)
                    self.assertEqual((True, code), (state['stopped'], state['stop_code']))
                    with self.assertRaisesRegex(ValueError, '^SESSION_ALREADY_STOPPED$'):
                        stability.session_budget(self.ledger, 3000)

    def test_usage_above_the_reservation_is_the_reason_when_the_same_answer_also_passes_the_share(self):
        self.write(*self.session(19, {5, 12, 19}), maximum=3000)
        budget = stability.session_budget(self.ledger, 3000)
        budget.reserve('c1', 'blind-00020', 60)
        with self.assertRaisesRegex(StopRun, '^USAGE_EXCEEDED_RESERVATION$'):
            run.settle_response(budget, 'c1', 'blind-00020', answered(usage={'prompt_tokens': 60, 'completion_tokens': 1}))
        written = self.ledger.read_text(encoding='utf-8').splitlines()
        self.assertEqual(['result', 'stop'], [json.loads(text)['event'] for text in written[-2:]])
        # The recorded stop line is the reason. Where a crash left none, usage above the reservation comes
        # before the share of failures, as in the budget; a recorded reason is never replaced by either.
        other = json.dumps({'event': 'stop', 'code': 'HTTP_401', 'used': 0, 'reserved': 0, 'max_tokens': 3000})
        for name, lines, code in (('recorded', written, 'USAGE_EXCEEDED_RESERVATION'),
                                  ('not recorded', written[:-1], 'USAGE_EXCEEDED_RESERVATION'),
                                  ('another reason recorded', written[:-1] + [other], 'HTTP_401')):
            with self.subTest(name):
                self.ledger.write_text(''.join(text + '\n' for text in lines), encoding='utf-8')
                state = stability.ledger_state(self.ledger, 3000)
                self.assertEqual((True, code, 20, 3, 0), tuple(state[key] for key in (
                    'stopped', 'stop_code', 'dispatches', 'transport_failures', 'consecutive_transport_failures')))
        # The same holds for a share passed without usage above the reservation.
        self.write(*self.session(20, {5, 12, 20}), json.loads(other), maximum=3000)
        self.assertEqual('HTTP_401', stability.ledger_state(self.ledger, 3000)['stop_code'])

    def test_a_ledger_within_the_thresholds_is_not_stopped(self):
        for name, lines, streak in (('two in a row, an answer, one more', self.session(4, {1, 2, 4}), 1),
                                    ('two of twenty', self.session(20, {5, 20}), 1),
                                    ('three of thirty', self.session(30, {5, 12, 30}), 1),
                                    ('three of nineteen', self.session(19, {5, 12, 19}), 1)):
            with self.subTest(name):
                state = self.state(*lines, maximum=3000)
                self.assertEqual((False, None, streak),
                                 (state['stopped'], state['stop_code'], state['consecutive_transport_failures']))
                stability.session_budget(self.ledger, 3000)

    def test_a_failure_line_must_name_one_pending_reservation_in_full(self):
        reserved, held = line('dispatch_reserved', 1, 60), line('transport_failed', 1, 60)
        for name, lines in (('never reserved', [held]),
                            ('another request', [reserved, line('transport_failed', 2, 60)]),
                            ('another case', [reserved, line('transport_failed', 1, 60, case='c2')]),
                            ('less than reserved', [reserved, line('transport_failed', 1, 59)]),
                            ('more than reserved', [reserved, line('transport_failed', 1, 61)]),
                            ('zero', [reserved, line('transport_failed', 1, 0)]),
                            ('not a number', [reserved, line('transport_failed', 1, '60')]),
                            ('no amount', [reserved, {k: v for k, v in held.items() if k != 'tokens'}]),
                            ('already settled', [reserved, line('result', 1, 14), held]),
                            ('held twice', [reserved, held, held]),
                            ('settled after it was held', [reserved, held, line('result', 1, 14)]),
                            ('reserved again', [reserved, held, reserved])):
            with self.subTest(name):
                self.write(*lines)
                for read in (stability.ledger_state, stability.session_budget):
                    with self.assertRaisesRegex(ValueError, '^INVALID_SESSION_LEDGER$'):
                        read(self.ledger, 1000)

    def test_a_held_reservation_counts_in_the_limit_a_ledger_must_keep(self):
        lines = [line('dispatch_reserved', 1, 60), line('transport_failed', 1, 60)]
        state = self.state(*lines, line('dispatch_reserved', 2, 40), maximum=100)
        self.assertEqual((0, 40, 60), tuple(state[key] for key in ('tokens', 'reserved', 'held')))
        self.write(*lines, line('dispatch_reserved', 2, 41), maximum=100)
        with self.assertRaisesRegex(ValueError, '^INVALID_SESSION_LEDGER$'):
            stability.ledger_state(self.ledger, 100)

    def test_a_ledger_reads_back_as_the_budget_that_wrote_it_and_is_stopped_exactly_when_that_budget_stopped(self):
        rng, codes, folder = random.Random(134), [], self.ledger.parent
        # Chosen unanswered dispatches, then seeded ones. With {3, 9, 15} the share passes a tenth when the
        # twentieth dispatch is answered: it is judged after every dispatch, answered or not, by both.
        chosen = {(): None, (1, 2, 3): 'CONSECUTIVE_TRANSPORT_FAILURES', (5, 12, 20): 'TRANSPORT_FAILURE_RATE',
                  (5, 20): None, (3, 9, 15): 'TRANSPORT_FAILURE_RATE', (3, 9, 30): None}
        seeded = [tuple(n for n in range(1, 46) if rng.random() < share) for share in (.03, .1, .2, .4) * 20]
        with patch('os.fsync'):
            for trial, unanswered in enumerate([*chosen, *seeded]):
                ledger = folder / f'{trial}.jsonl'
                budget, code = stability.session_budget(ledger, 3000), None
                for n in range(1, 46):
                    slot = f'blind-{n:05d}'
                    budget.reserve('c1', slot, 60)
                    try:
                        run.settle_response(budget, 'c1', slot, UNANSWERED if n in unanswered else answered())
                    except StopRun as stop:
                        code = str(stop)
                        break
                    self.assertEqual((*counts(budget)[:3], n, *counts(budget)[3:], False, None),
                                     tuple(stability.ledger_state(ledger, 3000)[key] for key in STATE_KEYS))
                codes.append(code)
                if code is None:
                    self.assertEqual(counts(budget), counts(stability.session_budget(ledger, 3000)))
                    continue
                written = ledger.read_text(encoding='utf-8').splitlines()
                self.assertEqual({'event': 'stop', 'code': code}, {k: json.loads(written[-1])[k] for k in ('event', 'code')})
                # With the stop line, and as a crash between the failure line and the stop line leaves it.
                for kept in (written, written[:-1]):
                    ledger.write_text(''.join(text + '\n' for text in kept), encoding='utf-8')
                    state = stability.ledger_state(ledger, 3000)
                    self.assertEqual((*counts(budget)[:3], n, *counts(budget)[3:], True, code),
                                     tuple(state[key] for key in STATE_KEYS))
                    with self.assertRaisesRegex(ValueError, '^SESSION_ALREADY_STOPPED$'):
                        stability.session_budget(ledger, 3000)
        self.assertEqual(list(chosen.values()), codes[:len(chosen)])
        # The seeded trials reach both stops and also finish without one.
        self.assertEqual({None, 'CONSECUTIVE_TRANSPORT_FAILURES', 'TRANSPORT_FAILURE_RATE'}, set(codes))
        self.assertGreaterEqual(min(codes.count(code) for code in set(codes)), 8)


class StageTests(unittest.TestCase):
    """stability.main over a scripted bridge process; ``unanswered`` holds the dispatches that get no reply."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lab = self.root / 'lab'
        self.lab.mkdir()
        _, cases, history = synthetic_sets(self.lab, name='reply-sets')
        synthetic_source(self.lab, cases, history)
        self.identifiers = self.root / 'identifiers.json'
        self.identifiers.write_text(json.dumps({'names': [], 'accounts': []}), encoding='utf-8')
        self.unanswered, self.requests, self.waits, outer = set(), [], [], self

        def invoke(bridge, request, dispatch):
            if not dispatch:
                # Each numbered request reserves its own amount, so a held amount names the request it came from.
                number = request['id'].removeprefix('replay-')
                return {'ok': True, 'reservation_tokens': 70000 + (int(number) if number.isdigit() else 0),
                        'completion_limit': 2048}
            outer.requests.append(request)
            if len(outer.requests) in outer.unanswered:
                return UNANSWERED
            return answered(text=json.dumps({'human': actual_reply(request['material'])}),
                            usage={'prompt_tokens': 4000, 'completion_tokens': 900})

        for patcher in (patch('stability.LAB', self.lab), patch.object(run.Bridge, 'invoke', invoke),
                        patch('time.sleep', side_effect=self.waits.append)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def stage(self, stage, session, prior=None):
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            code = stability.main(['--stage', stage, '--session-dir', str(self.lab / session), '--bridge', 'unused',
                                   '--endpoint', 'http://127.0.0.1:9/v1', '--identifiers', str(self.identifiers),
                                   '--max-tokens', '1500000',
                                   *(['--prior-session', str(self.lab / prior)] if prior else [])])
        return code, stderr.getvalue()

    def read(self, session, name):
        return json.loads((self.lab / session / name).read_text(encoding='utf-8'))

    def ledger(self, session):
        return events(self.lab / session / 'ledger.jsonl')

    def snapshot(self, session):
        return {path.name: path.read_text(encoding='utf-8') for path in (self.lab / session).iterdir()}

    def totals(self, session):
        return self.read(session, 'completion.json')['session']['ledger']

    def handwritten(self, session, lines):
        (self.lab / session).mkdir()
        write_jsonl(self.lab / session / 'ledger.jsonl', [{'event': 'session', 'max_tokens': 1500000}, *lines])

    def settled(self, dispatches, unanswered):
        return [line(kind, n, amount, 'c00') for n in range(1, dispatches + 1)
                for kind, amount in (('dispatch_reserved', 70000),
                                     ('transport_failed', 70000) if n in unanswered else ('result', 4900))]

    def test_a_session_with_unanswered_dispatches_runs_d1_to_d4_and_reports_them_per_stage(self):
        session, keys = 'calibration-03-r2', ('status', 'new_calls', 'dispatches', 'transport_failures', 'held_tokens',
                                              'tokens')
        self.unanswered = {7, 130}
        self.assertEqual((0, ''), self.stage('D1', session))
        d1 = self.read(session, 'D1.json')
        self.assertEqual(('completed', 80, 81, 1, 70007, 80 * 4900), tuple(d1[key] for key in keys))
        self.assertEqual(80, sum(len(row[field]) - 1 for row in d1['rows'] for field in ('original', 'swapped')))
        self.assertEqual((81, [30]), (len(self.requests), self.waits))
        failed, again = self.requests[6:8]
        self.assertEqual(('replay-00007', 'replay-00008'), (failed['id'], again['id']))
        self.assertEqual({k: v for k, v in failed.items() if k != 'id'}, {k: v for k, v in again.items() if k != 'id'})
        self.assertEqual({'tokens': 80 * 4900, 'reserved': 0, 'held': 70007, 'max_tokens': 1500000, 'calls': 81,
                          'dispatches': 81, 'transport_failures': 1, 'consecutive_transport_failures': 0,
                          'stopped': False, 'stop_code': None}, self.totals(session))
        # The next stage opens the session from its ledger alone.
        self.assertEqual((0, ''), self.stage('D2', session))
        self.assertEqual(('completed', 40, 40, 0, 0, 40 * 4900), tuple(self.read(session, 'D2.json')[key] for key in keys))
        self.assertEqual('replay-00082', self.requests[81]['id'])
        self.assertEqual((0, ''), self.stage('D3', session))
        self.assertEqual(('completed', 120, 121, 1, 70130, 120 * 4900),
                         tuple(self.read(session, 'D3.json')[key] for key in keys))
        self.assertEqual((242, [30, 30]), (len(self.requests), self.waits))
        ledger = self.ledger(session)
        self.assertEqual([f'blind-{n:05d}' for n in range(1, 243)],
                         [event['operation'] for event in ledger if event['event'] == 'dispatch_reserved'])
        failures = [index for index, event in enumerate(ledger) if event['event'] == 'transport_failed']
        self.assertEqual([('blind-00007', 70007), ('blind-00130', 70130)],
                         [(ledger[index]['operation'], ledger[index]['tokens']) for index in failures])
        for index in failures:
            self.assertEqual(ledger[index - 1] | {'event': 'transport_failed'}, ledger[index])
        self.assertEqual((0, ''), self.stage('D4', session))
        d4 = self.read(session, 'D4.json')
        self.assertEqual((True, 240), (d4['passed'], d4['v0_budget_estimate']['basis']['observed_blind_calls']))
        totals = {'tokens': 240 * 4900, 'reserved': 0, 'held': 70007 + 70130, 'max_tokens': 1500000, 'calls': 242,
                  'dispatches': 242, 'transport_failures': 2, 'consecutive_transport_failures': 0, 'stopped': False,
                  'stop_code': None}
        self.assertEqual((totals, totals), (d4['session_ledger'], self.totals(session)))
        self.assertEqual(242, len(self.requests))
        # The V0 estimate says that it leaves no room for dispatches that get no reply.
        self.assertEqual(1, sum('no reply' in text for text in d4['v0_budget_estimate']['assumptions']))
        # The unanswered dispatch neither dropped nor repeated a judgment: a clean session votes the same.
        self.unanswered = set()
        self.assertEqual((0, ''), self.stage('D1', 'calibration-03-r3'))
        clean = self.read('calibration-03-r3', 'D1.json')
        self.assertEqual(('completed', 80, 80, 0, 0, 80 * 4900), tuple(clean[key] for key in keys))
        self.assertEqual((clean['rows'], clean['metrics']), (d1['rows'], d1['metrics']))

    def test_three_unanswered_dispatches_in_a_row_stop_the_stage_and_close_its_session(self):
        session = 'calibration-03-r2'
        self.unanswered = {5, 6, 7}
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED CONSECUTIVE_TRANSPORT_FAILURES\n'), self.stage('D1', session))
        self.assertEqual((7, [30, 30]), (len(self.requests), self.waits))
        completion = self.read(session, 'completion.json')
        self.assertEqual(('stopped', 'D1', 'CONSECUTIVE_TRANSPORT_FAILURES', {'D1': 'running'}),
                         (completion['status'], completion['stage'], completion['code'], completion['session']['stages']))
        self.assertEqual({'tokens': 4 * 4900, 'reserved': 0, 'held': 70005 + 70006 + 70007, 'max_tokens': 1500000,
                          'calls': 7, 'dispatches': 7, 'transport_failures': 3, 'consecutive_transport_failures': 3,
                          'stopped': True, 'stop_code': 'CONSECUTIVE_TRANSPORT_FAILURES'}, self.totals(session))
        self.assertEqual('stop', self.ledger(session)[-1]['event'])
        before = self.snapshot(session)
        self.unanswered = set()
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED SESSION_ALREADY_STOPPED\n'), self.stage('D2', session))
        self.assertEqual((before, 7), (self.snapshot(session), len(self.requests)))

    def test_the_share_of_failures_is_counted_over_the_whole_session_not_the_stage(self):
        # Nineteen earlier dispatches; the first one of this stage is the twentieth and gets no reply.
        for session, earlier, outcome in (('calibration-03-two', {5, 12}, (2, 'DIAGNOSTIC_STOPPED TRANSPORT_FAILURE_RATE\n')),
                                          ('calibration-03-one', {12}, (0, ''))):
            with self.subTest(earlier=earlier):
                self.handwritten(session, self.settled(19, earlier))
                start = len(self.requests)
                self.unanswered = {start + 1}
                self.assertEqual(outcome, self.stage('D2', session))
                self.assertEqual('replay-00020', self.requests[start]['id'])
                totals = self.totals(session)
                if outcome[0]:
                    self.assertEqual(1, len(self.requests) - start)
                    self.assertEqual((20, 3, True, 'TRANSPORT_FAILURE_RATE'), tuple(
                        totals[key] for key in ('dispatches', 'transport_failures', 'stopped', 'stop_code')))
                else:
                    self.assertEqual(41, len(self.requests) - start)
                    self.assertEqual((60, 2, 2 * 70000 + 20, False), tuple(
                        totals[key] for key in ('dispatches', 'transport_failures', 'held', 'stopped')))
                    self.assertEqual((40, 41, 1, 70020), tuple(self.read(session, 'D2.json')[key] for key in (
                        'new_calls', 'dispatches', 'transport_failures', 'held_tokens')))

    def test_a_session_left_with_only_held_reservations_can_go_on_so_it_does_not_lend_its_d2(self):
        first, second = 'calibration-03-r2', 'calibration-03-r3'
        self.unanswered = {3}
        self.assertEqual((0, ''), self.stage('D2', first))
        self.assertEqual((1, 70003, 0, False), tuple(self.totals(first)[key] for key in (
            'transport_failures', 'held', 'reserved', 'stopped')))
        before, sent = self.snapshot(first), len(self.requests)
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED PRIOR_SESSION_STILL_USABLE\n'), self.stage('D3', second, prior=first))
        self.assertEqual((before, sent), (self.snapshot(first), len(self.requests)))
        self.assertFalse((self.lab / second).exists())
        # The session itself goes on to D3 with what it holds.
        self.assertEqual((0, ''), self.stage('D3', first))
        self.assertEqual((sent + 120, 70003), (len(self.requests), self.totals(first)['held']))

    def test_an_answered_dispatch_that_makes_the_session_three_of_twenty_stops_the_stage(self):
        session = 'calibration-03-answered'
        self.handwritten(session, self.settled(19, {5, 12, 19}))
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED TRANSPORT_FAILURE_RATE\n'), self.stage('D2', session))
        self.assertEqual((1, []), (len(self.requests), self.waits))
        self.assertEqual({'tokens': 17 * 4900, 'reserved': 0, 'held': 3 * 70000, 'max_tokens': 1500000, 'calls': 20,
                          'dispatches': 20, 'transport_failures': 3, 'consecutive_transport_failures': 0,
                          'stopped': True, 'stop_code': 'TRANSPORT_FAILURE_RATE'}, self.totals(session))
        # The stage is left running; the vote of the dispatch that stopped the run is not counted.
        report = self.read(session, 'D2.json')
        self.assertEqual(('running', []), (report['status'], report['rows']))
        self.assertEqual(('result', 'stop'), tuple(event['event'] for event in self.ledger(session)[-2:]))
        before = self.snapshot(session)
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED SESSION_ALREADY_STOPPED\n'), self.stage('D3', session))
        self.assertEqual((before, 1), (self.snapshot(session), len(self.requests)))

    def test_a_ledger_that_passed_a_threshold_or_misnames_a_failure_refuses_the_next_stage(self):
        three = [line(kind, n, 70000, 'c00') for n in (1, 2, 3) for kind in ('dispatch_reserved', 'transport_failed')]
        for session, lines, code in (
                ('calibration-03-row', three, 'SESSION_ALREADY_STOPPED'),
                ('calibration-03-share', self.settled(20, {5, 12, 20}), 'SESSION_ALREADY_STOPPED'),
                ('calibration-03-answered', self.settled(20, {5, 12, 19}), 'SESSION_ALREADY_STOPPED'),
                ('calibration-03-unsettled', self.settled(3, {2}) + [line('dispatch_reserved', 4, 70000, 'c00')],
                 'SESSION_HAS_UNSETTLED_REQUEST'),
                ('calibration-03-unknown', [line('transport_failed', 1, 70000, 'c00')], 'INVALID_SESSION_LEDGER'),
                ('calibration-03-amount', [line('dispatch_reserved', 1, 70000, 'c00'),
                                           line('transport_failed', 1, 69999, 'c00')], 'INVALID_SESSION_LEDGER')):
            with self.subTest(session=session):
                self.handwritten(session, lines)
                before = self.snapshot(session)
                self.assertEqual((2, f'DIAGNOSTIC_STOPPED {code}\n'), self.stage('D2', session))
                self.assertEqual(before, self.snapshot(session))
        self.assertEqual(([], []), (self.requests, self.waits))


class RunCommandTests(unittest.TestCase):
    """run.main over a scripted bridge process, one case through evaluation.evaluate."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        sets = self.root / 'sets'
        sets.mkdir()
        write_jsonl(sets / 'dev.jsonl', [{
            'case_id': 'c1', 'contact_hash': 'e' * 64, 'conversation_id': 'g1', 'occurred_at': '2026-01-01T00:00:10Z',
            'reference': '合成真人回复', 'context': [{'sender_id': 'p', 'sender_scope': 'third_party', 'text': '合成问题',
                                                 'message_ids': ['m2'], 'end_at': '2026-01-01T00:00:05Z'}]}])
        write_jsonl(sets / 'history.jsonl', [{'id': 'm1', 'conversation_id': 'g1', 'sender_scope': 'self',
                                              'text': '合成旧回复', 'occurred_at': '2026-01-01T00:00:01Z'}])
        (self.root / 'calibration.json').write_text(json.dumps({
            'passed': True, 'human_controls_outside_context': True, 'dev_case_ids': ['c1'], 'synthetic': True,
            'primary_judge': evaluation.PRIMARY_JUDGE, 'second_judge': evaluation.SECOND_JUDGE}), encoding='utf-8')
        replies = {'draft': '合成回复', 'blind': json.dumps({'human': 'A'}), 'extract': json.dumps({'claims': []}),
                   'quality': json.dumps({'stance': 1, 'style': 3, 'assistant_tone': 0,
                                          'attribution': 'missing_owner_fact'})}
        self.unanswered, self.operations, self.waits, outer = set(), [], [], self

        def invoke(bridge, request, dispatch):
            if not dispatch:
                return {'ok': True, 'reservation_tokens': 90}
            outer.operations.append(request['operation'])
            return (UNANSWERED if len(outer.operations) in outer.unanswered
                    else answered(text=replies[request['operation']]))

        for patcher in (patch.object(run.Bridge, 'invoke', invoke), patch('time.sleep', side_effect=self.waits.append)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def evaluate(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            code = run.main(['--track', 'reply', '--variants', 'V0', '--split', 'dev', '--sets-dir', str(self.root / 'sets'),
                             '--run-dir', str(self.root / 'run'), '--bridge', 'unused', '--max-tokens', '1000',
                             '--synthetic-endpoint', 'http://127.0.0.1:9',
                             '--calibration', str(self.root / 'calibration.json')])
        completion = json.loads((self.root / 'run' / 'completion.json').read_text(encoding='utf-8'))
        return code, stderr.getvalue(), completion

    def test_an_evaluation_with_one_unanswered_dispatch_completes_and_reports_what_is_held(self):
        self.unanswered = {2}
        code, stderr, completion = self.evaluate()
        self.assertEqual((0, ''), (code, stderr))
        self.assertEqual((['draft', 'blind', 'blind', 'quality', 'extract'], [30]), (self.operations, self.waits))
        self.assertEqual(('completed', 4 * 14, 90, 5, 1, 1000), tuple(completion[key] for key in (
            'status', 'tokens', 'held', 'dispatches', 'transport_failures', 'max_tokens')))
        report = json.loads((self.root / 'run' / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual(4 * 14, report['variants']['V0']['cases'][0]['tokens'])

    def test_an_evaluation_stopped_by_three_unanswered_dispatches_reports_the_fixed_code_and_what_is_held(self):
        self.unanswered = {2, 3, 4}
        code, stderr, completion = self.evaluate()
        self.assertEqual((2, 'EVALUATION_STOPPED CONSECUTIVE_TRANSPORT_FAILURES\n'), (code, stderr))
        self.assertEqual((['draft', 'blind', 'blind', 'blind'], [30, 30]), (self.operations, self.waits))
        self.assertEqual(('stopped', 'CONSECUTIVE_TRANSPORT_FAILURES', 14, 0, 270, 4, 3), tuple(completion[key] for key in (
            'status', 'code', 'tokens', 'reserved', 'held', 'dispatches', 'transport_failures')))
        self.assertFalse((self.root / 'run' / 'report.json').exists())


if __name__ == '__main__':
    unittest.main()
