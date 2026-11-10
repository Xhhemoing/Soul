"""Append-only synthetic ledgers and admission recovery; no endpoint is called."""
import json
import http.server
import math
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import eval_common
from test_support import FakeBridgeProcesses


LOG_ROOT = Path('E:/Project/Soul-longrun-logs') if os.name == 'nt' else Path(tempfile.gettempdir())


class DispatchRecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='e-1-recovery-', dir=LOG_ROOT)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / 'dispatch.jsonl'

    def append(self, event, request_id, *, path=None, **fields):
        # Match the production writer: append one complete event, flush, sync.
        with (path or self.path).open('a', encoding='utf-8') as stream:
            stream.write(json.dumps({'event': event, 'request_id': request_id, **fields}) + '\n')
            stream.flush()
            os.fsync(stream.fileno())

    def intent(self, request_id, held=1, **kwargs):
        # The bridge sends nothing without a reservation, so every dispatch line carries one.
        self.append('dispatch', request_id, reservation_id='r-' + request_id, reserved_tokens=held, **kwargs)

    def result(self, request_id, *, failed=False, **kwargs):
        self.append('result', request_id, code='transport_failed' if failed else None, **kwargs)

    def policy(self, *, paths=None, limit=1000000, **kwargs):
        return eval_common.DispatchPolicy(paths or [self.path], token_limit=limit, **kwargs)

    def assert_bridge_blocked(self, reason, *, paths=None, limit=1000000, invalid=False):
        # Both policy and Bridge are fresh; no earlier in-memory latch is reused.
        policy = self.policy(paths=paths, limit=limit)
        with patch.dict(os.environ, {'SYNTHETIC_RECOVERY_KEY': 'synthetic-only'}), patch.object(
                eval_common.subprocess, 'Popen', side_effect=AssertionError('must not start')) as popen:
            bridge = eval_common.Bridge(['synthetic-never-start'], 'SYNTHETIC_RECOVERY_KEY', approved=True,
                                        dispatch_policy=policy)
            with self.assertRaisesRegex(eval_common.EvalError if invalid else eval_common.StopEgress, '^' + reason + '$'):
                bridge.call('draft', {'case_id': 'synthetic-restart'}, [])
            popen.assert_not_called()
            if not invalid:
                self.assertEqual(bridge.stop_reason, reason)
                self.assertTrue(bridge.stopped.is_set())

    def test_three_failures_remain_stopped_after_late_success_and_new_intents(self):
        for index in range(4):
            self.intent(str(index), dispatched=False)
        for index in range(3):
            self.result(str(index), failed=True)
        self.assertEqual(self.policy().snapshot()['stop_reason'], 'CONSECUTIVE_TRANSPORT_FAILURES')
        self.result('3', http_status=200)
        self.intent('new-in-flight')
        stats = self.policy().snapshot()
        self.assertEqual(stats['consecutive_transport_failures'], 0)
        self.assertEqual(stats['stop_reason'], 'CONSECUTIVE_TRANSPORT_FAILURES')
        self.assert_bridge_blocked('CONSECUTIVE_TRANSPORT_FAILURES')

    def test_failure_rate_prefix_cannot_be_diluted_by_late_intents_or_results(self):
        for index in range(20):
            self.intent(str(index))
        for index in range(5):
            self.result(str(index), failed=index in (0, 2, 4))
        self.assertEqual(self.policy().snapshot()['stop_reason'], 'TRANSPORT_FAILURE_RATE')
        for index in range(20, 30):
            self.intent(str(index))
        for index in range(5, 30):
            self.result(str(index), http_status=200)
        stats = self.policy().snapshot()
        self.assertEqual((stats['attempts'], stats['transport_failures']), (30, 3))
        self.assertEqual(stats['stop_reason'], 'TRANSPORT_FAILURE_RATE')
        self.assert_bridge_blocked('TRANSPORT_FAILURE_RATE')

    def test_first_refusal_follows_append_order_not_result_before_refused_grouping(self):
        for first, second, expected in (
                ({'code': 'approval_required'}, {'http_status': 401}, 'APPROVAL_DENIED'),
                ({'code': 'generation_refused', 'reason_code': 'E1_RESPONSE_TOO_LARGE'}, {'http_status': 403}, 'E1_RESPONSE_TOO_LARGE')):
            with self.subTest(expected=expected):
                self.path = self.root / (expected + '.jsonl')
                self.append('refused', 'preflight', **first)
                self.intent('late')
                self.append('result', 'late', **second)
                self.assertEqual(self.policy().snapshot()['stop_reason'], expected)
                self.assert_bridge_blocked(expected)

    def test_earlier_transport_or_token_stop_is_not_replaced_by_late_auth(self):
        for first in ('CONSECUTIVE_TRANSPORT_FAILURES', 'TOKEN_LIMIT'):
            with self.subTest(first=first):
                self.path = self.root / (first + '.jsonl')
                for index in range(4):
                    # The first request holds the whole limit, so the second one's line is already past it.
                    self.intent(str(index), held=50 if index == 0 and first == 'TOKEN_LIMIT' else 1)
                for index in range(3):
                    self.result(str(index), failed=first.startswith('CONSECUTIVE'), usage={'total_tokens': 50 if index == 0 and first == 'TOKEN_LIMIT' else 0})
                self.result('3', http_status=401)
                self.assertEqual(self.policy(limit=50).snapshot()['stop_reason'], first)
                self.assert_bridge_blocked(first, limit=50)

    def test_same_event_auth_and_e1_precede_token_stop(self):
        for fields, expected in (({'http_status': 401, 'code': 'generation_refused', 'reason_code': 'E1_RESPONSE_TOO_LARGE'}, 'HTTP_401'),
                                 ({'code': 'generation_refused', 'reason_code': 'E1_CROSS_ORIGIN_REDIRECT'}, 'E1_CROSS_ORIGIN_REDIRECT'),
                                 ({'code': 'approval_required'}, 'APPROVAL_DENIED')):
            with self.subTest(expected=expected):
                self.path = self.root / (expected + '.jsonl')
                self.intent('one', held=50)
                self.append('result', 'one', usage={'total_tokens': 50}, **fields)
                self.assertEqual(self.policy(limit=50).snapshot()['stop_reason'], expected)
                self.assert_bridge_blocked(expected, limit=50)

    def test_inflight_refusal_preserves_earlier_ledger_stop_in_bridge(self):
        for index in range(4):
            self.intent(str(index))
        for index in range(2):
            self.result(str(index), failed=True)
        def finish(_input, timeout):
            self.result('2', failed=True)
            self.result('3', http_status=403)
            return json.dumps({'id': 'synthetic-inflight', 'ok': False, 'error': {'http_status': 403, 'code': 'http_status'}}), ''
        process = Mock(returncode=0)
        process.communicate.side_effect = finish
        with patch.dict(os.environ, {'SYNTHETIC_RECOVERY_KEY': 'synthetic-only'}), patch.object(
                eval_common.subprocess, 'Popen', FakeBridgeProcesses(lambda: process)) as fake:
            bridge = eval_common.Bridge(['synthetic-no-process'], 'SYNTHETIC_RECOVERY_KEY', approved=True, dispatch_policy=self.policy())
            # Preserve this response's HTTP observation while latching the
            # earlier global policy reason for all later admission decisions.
            with self.assertRaisesRegex(eval_common.StopEgress, '^HTTP_403$'):
                bridge.call('draft', {'case_id': 'synthetic-inflight'}, [])
            self.assertEqual(bridge.stop_reason, 'CONSECUTIVE_TRANSPORT_FAILURES')
            self.assertEqual(fake.started, 1)  # A mocked process; never an actual Popen.
        self.assert_bridge_blocked('CONSECUTIVE_TRANSPORT_FAILURES')

    def test_known_auth_latches_even_when_inflight_ledger_becomes_invalid(self):
        for reason, error in (('HTTP_401', {'http_status': 401}), ('HTTP_403', {'http_status': 403}),
                              ('APPROVAL_DENIED', {'code': 'approval_required'}),
                              ('E1_RESPONSE_TOO_LARGE', {'code': 'generation_refused', 'reason_code': 'E1_RESPONSE_TOO_LARGE'})):
            with self.subTest(reason=reason):
                self.path = self.root / (reason + '-torn.jsonl')
                self.path.write_text('', encoding='utf-8')
                def finish(_input, timeout):
                    with self.path.open('a', encoding='utf-8') as stream:
                        stream.write('{"event":')
                    return json.dumps({'id': 'synthetic-inflight', 'ok': False, 'error': error}), ''
                process = Mock(returncode=0)
                process.communicate.side_effect = finish
                with patch.dict(os.environ, {'SYNTHETIC_RECOVERY_KEY': 'synthetic-only'}), patch.object(
                        eval_common.subprocess, 'Popen', FakeBridgeProcesses(lambda: process)) as fake:
                    bridge = eval_common.Bridge(['synthetic-no-process'], 'SYNTHETIC_RECOVERY_KEY', approved=True, dispatch_policy=self.policy())
                    with self.assertRaises(eval_common.EvalError) as first:
                        bridge.call('draft', {'case_id': 'synthetic-inflight'}, [])
                    self.assertIn(str(first.exception), ('DISPATCH_LEDGER_INVALID', reason))
                    # Repair only this synthetic fixture to distinguish the
                    # in-memory refusal latch from repeated parse rejection.
                    self.path.write_text('', encoding='utf-8')
                    with self.assertRaises(eval_common.EvalError) as second:
                        bridge.call('draft', {'case_id': 'synthetic-inflight'}, [])
                    self.assertEqual(fake.started, 1)
                    self.assertEqual(str(second.exception), 'EGRESS_STOPPED')
                    self.assertEqual(bridge.stop_reason, reason)
                    self.assertTrue(bridge.stopped.is_set())

    def test_verified_prefix_stop_survives_late_auth_and_invalid_tail(self):
        for first_reason in ('CONSECUTIVE_TRANSPORT_FAILURES', 'TOKEN_LIMIT'):
            with self.subTest(first_reason=first_reason):
                self.path = self.root / (first_reason + '-prefix-torn.jsonl')
                transport = first_reason.startswith('CONSECUTIVE')
                # Four holds of 12 and the one token this call holds: 49 of 50.
                for index in range(4):
                    self.intent(str(index), held=12)
                self.result('0', failed=transport, usage=None if transport else {'total_tokens': 12})
                self.result('1', failed=transport)
                valid_prefix = None
                def finish(_input, timeout):
                    nonlocal valid_prefix
                    if transport:
                        self.result('2', failed=True)
                    else:
                        # Another request's line lands while this one is out, and the ledger holds 51.
                        self.intent('4', held=3)
                    self.result('3', http_status=403)
                    valid_prefix = self.path.read_text(encoding='utf-8')
                    with self.path.open('a', encoding='utf-8') as stream:
                        stream.write('{"event":')
                    return json.dumps({'id': 'synthetic-inflight', 'ok': False, 'error': {'http_status': 403}}), ''
                process = Mock(returncode=0)
                process.communicate.side_effect = finish
                policy = self.policy(limit=50)
                with patch.dict(os.environ, {'SYNTHETIC_RECOVERY_KEY': 'synthetic-only'}), patch.object(
                        eval_common.subprocess, 'Popen', FakeBridgeProcesses(lambda: process)) as fake:
                    bridge = eval_common.Bridge(['synthetic-no-process'], 'SYNTHETIC_RECOVERY_KEY', approved=True, dispatch_policy=policy)
                    with self.assertRaisesRegex(eval_common.EvalError, '^DISPATCH_LEDGER_INVALID$'):
                        bridge.call('draft', {'case_id': 'synthetic-inflight'}, [])
                    # Only the malformed tail of this synthetic ledger is
                    # repaired; no validated event or stop basis is removed.
                    self.path.write_text(valid_prefix, encoding='utf-8')
                    with self.assertRaisesRegex(eval_common.StopEgress, '^EGRESS_STOPPED$'):
                        bridge.call('draft', {'case_id': 'synthetic-inflight'}, [])
                    self.assertEqual(fake.started, 1)
                    self.assertEqual(policy.stop_reason, first_reason)
                    self.assertEqual(bridge.stop_reason, first_reason)
                    self.assertTrue(bridge.stopped.is_set())
                self.assert_bridge_blocked(first_reason, limit=50)

    def test_inflight_success_returns_while_latching_earlier_ledger_stop(self):
        for index in range(4):
            self.intent(str(index), held=4)
        for index in range(2):
            self.result(str(index), failed=True)
        def finish(_input, timeout):
            self.result('2', failed=True)
            self.result('3', http_status=200, usage={'total_tokens': 4})
            return json.dumps({'id': 'synthetic-inflight', 'ok': True, 'text': 'synthetic late success'}), ''
        process = Mock(returncode=0)
        process.communicate.side_effect = finish
        with patch.dict(os.environ, {'SYNTHETIC_RECOVERY_KEY': 'synthetic-only'}), patch.object(
                eval_common.subprocess, 'Popen', FakeBridgeProcesses(lambda: process)) as fake:
            bridge = eval_common.Bridge(['synthetic-no-process'], 'SYNTHETIC_RECOVERY_KEY', approved=True, dispatch_policy=self.policy())
            self.assertEqual(bridge.call('draft', {'case_id': 'synthetic-inflight'}, [])['text'], 'synthetic late success')
            self.assertEqual(bridge.stop_reason, 'CONSECUTIVE_TRANSPORT_FAILURES')
            with self.assertRaisesRegex(eval_common.StopEgress, '^EGRESS_STOPPED$'):
                bridge.call('draft', {'case_id': 'synthetic-next'}, [])
            self.assertEqual(fake.started, 1)
        self.assert_bridge_blocked('CONSECUTIVE_TRANSPORT_FAILURES')

    def test_production_rust_partial_usage_ledgers_restore_token_stop(self):
        binary = Path(__file__).resolve().parents[2] / 'target/debug/examples/soul_eval_bridge.exe'
        self.assertTrue(binary.is_file(), 'main session must build the production bridge before this test')
        usages = (None, {}, {'prompt_tokens': 4},
                  {'completion_tokens_details': {'cached_tokens': 1, 'reasoning_tokens': 2,
                                                'accepted_prediction_tokens': 3, 'rejected_prediction_tokens': 4}},
                  {'total_tokens': 99}, {'total_tokens': 1})
        observed = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                observed.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                body = json.dumps({'choices': [{'message': {'content': '{"supported":true}'}}],
                                   'usage': usages[len(observed) - 1]}).encode('utf-8')
                self.send_response(200)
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
        with patch.dict(os.environ, {'SYNTHETIC_RECOVERY_KEY': 'synthetic-only'}), patch.object(
                eval_common, 'ENDPOINT', f'http://127.0.0.1:{server.server_port}'):
            bridge = eval_common.Bridge([str(binary)], 'SYNTHETIC_RECOVERY_KEY', approved=True,
                                        audit_path=self.path, dispatch_policy=self.policy())
            for index in range(len(usages)):
                result = bridge.call('judge', {'case_id': f'synthetic-production-{index}', 'as_of': 10, 'context': []}, [],
                                     payload={'task': 'verify_qa_answer', 'data': {'text': 'PRIVATE SYNTHETIC MATERIAL'}, 'rubric': '仅合成'})
                self.assertEqual(result['text'], '{"supported":true}')
            self.assertIsNone(bridge.stop_reason)
        stats = self.policy().snapshot()
        self.assertEqual((stats['attempts'], stats['results'], stats['http_200']), (6, 6, 6))
        self.assertEqual((stats['known_tokens'], stats['usage_known'], stats['usage_missing']), (100, 2, 4))
        records = [json.loads(line) for line in self.path.read_text(encoding='utf-8').splitlines()]
        dispatched = [item for item in records if item['event'] == 'dispatch']
        self.assertTrue(all(item['dispatched'] is False for item in dispatched))
        # The four answers whose usage is not a total keep what they held; the two known ones count as used.
        self.assertEqual(stats['reserved_tokens'], sum(item['reserved_tokens'] for item in dispatched[:4]))
        self.assertGreater(min(item['reserved_tokens'] for item in dispatched), 65536 + 8192)
        self.assertNotIn('PRIVATE SYNTHETIC MATERIAL', self.path.read_text(encoding='utf-8'))
        self.assertEqual(stats['occupied_tokens'], stats['reserved_tokens'] + 100)
        # A new process reads the same from the ledger alone. The most ever held at once was while the last
        # request was out: four kept holds, 99 used, and its own hold. That fits exactly; one token less stops.
        most = stats['reserved_tokens'] + 99 + dispatched[5]['reserved_tokens']
        self.assertIsNone(self.policy(limit=most).snapshot()['stop_reason'])
        self.assert_bridge_blocked('TOKEN_LIMIT', limit=most - 1)
        self.assertEqual(len(observed), 6)

    def test_bad_consumed_fields_are_fixed_errors_before_process_creation(self):
        bad_fields = [
            {'usage': value} for value in ([], [1], 'PRIVATE BODY SENTINEL', 0, False)
        ] + [
            {'usage': {name: value}} for name in ('total_tokens', 'prompt_tokens', 'completion_tokens')
            for value in (-1, True, 'PRIVATE BODY SENTINEL', 1.5, math.nan, math.inf)
        ] + [
            {'usage': {'total_tokens': 100, 'completion_tokens': -1}},
            {'usage': {'prompt_tokens_details': []}},
            {'usage': {'completion_tokens_details': {'reasoning_tokens': -1}}},
        ] + [
            {name: value} for name in ('transport_type', 'code', 'reason_code') for value in ([], {}, 1, False)
        ] + [
            {'http_status': value} for value in ([], '401', True, -1, 99, 600, math.inf)
        ] + [
            {'timestamp_ms': value} for value in ([], {}, 'PRIVATE BODY SENTINEL', -1, True, math.nan, math.inf)
        ]
        for index, fields in enumerate(bad_fields):
            with self.subTest(index=index, fields=fields):
                self.path = self.root / f'bad-{index}.jsonl'
                self.intent('one')
                self.append('result', 'one', **({'code': 'transport_failed'} | fields))
                with self.assertRaisesRegex(eval_common.EvalError, '^DISPATCH_LEDGER_INVALID$'):
                    self.policy().snapshot()
                self.assert_bridge_blocked('DISPATCH_LEDGER_INVALID', invalid=True)

    def test_legitimate_partial_and_details_only_usage_stays_unknown(self):
        usages = (None, {}, {'prompt_tokens': 4}, {'completion_tokens': 3},
                  {'prompt_tokens_details': {'cached_tokens': 1, 'reasoning_tokens': 2,
                                            'accepted_prediction_tokens': 3, 'rejected_prediction_tokens': 4}},
                  {'total_tokens': None}, {'prompt_tokens': 2, 'completion_tokens': 3},
                  {'total_tokens': 7, 'prompt_tokens': 20, 'completion_tokens': 30})
        for index, usage in enumerate(usages):
            self.intent(str(index), held=7)
            self.result(str(index), http_status=200, usage=usage)
        stats = self.policy().before_dispatch()
        self.assertEqual((stats['known_tokens'], stats['usage_known'], stats['usage_missing']), (12, 2, 6))
        self.assertIsNone(stats['stop_reason'])

    def test_explicit_zero_usage_is_known_but_empty_usage_is_missing(self):
        self.intent('unknown')
        self.result('unknown', usage={})
        self.intent('zero')
        self.result('zero', usage={'total_tokens': 0})
        stats = self.policy().snapshot()
        self.assertEqual((stats['known_tokens'], stats['usage_known'], stats['usage_missing']), (0, 1, 1))

    def test_multiple_ledgers_keep_real_append_order_and_pending_accounting(self):
        previous, current = self.root / 'previous.jsonl', self.path
        self.intent('a', path=previous, dispatched=False)
        self.intent('b', path=previous)
        self.intent('pending', path=previous)
        self.result('b', http_status=200, usage={}, timestamp_ms=200000)  # Clock order need not match event order.
        self.result('a', failed=True, transport_type='future-unknown-kind', timestamp_ms=95000)
        policy = self.policy(paths=[previous, current], cooldown_seconds=30, clock=lambda: 100)
        stats = policy.before_dispatch(wait=False)
        self.assertEqual((stats['attempts'], stats['results'], stats['usage_missing']), (3, 2, 3))
        self.assertEqual(stats['cooldown_remaining_seconds'], 25)
        self.assertEqual(stats['transport_types']['other'], 1)
        self.assertEqual(stats['consecutive_transport_failures'], 1)
        self.assertIsNone(stats['stop_reason'])

    def test_finite_fractional_timestamps_preserve_existing_cooldown_reader(self):
        self.intent('one')
        self.result('one', failed=True, timestamp_ms=95000.5, elapsed_ms=12.25)
        stats = self.policy(cooldown_seconds=30, clock=lambda: 100).before_dispatch(wait=False)
        self.assertAlmostEqual(stats['cooldown_remaining_seconds'], 25.0005)
        self.assertIsNone(stats['stop_reason'])

    def test_refused_standalone_and_minimal_records_are_accepted(self):
        self.append('refused', 'preflight', code=None, http_status=None, reason_code=None, transport_type=None, usage=None)
        stats = self.policy().before_dispatch()
        self.assertEqual((stats['attempts'], stats['results'], stats['usage_missing']), (0, 0, 0))
        self.assertIsNone(stats['stop_reason'])
        for index in range(4):
            self.intent(str(index))
        for index, failed in ((1, True), (0, True), (3, False), (2, True)):
            self.result(str(index), failed=failed)
        stats = self.policy().before_dispatch()
        self.assertEqual(stats['consecutive_transport_failures'], 1)
        self.assertIsNone(stats['stop_reason'])


if __name__ == '__main__':
    unittest.main()
