"""EXP-011: fresh synthetic 40-case caches, mock transport and loopback only."""
from contextlib import redirect_stderr, redirect_stdout
import copy
import http.server
import io
import json
import os
from pathlib import Path
import random
import tempfile
import threading
import unittest
from unittest.mock import patch

import eval_common
from eval_common import DispatchPolicy, EvalError, StopEgress, source_map
from test_context_eval import context_cases
from test_paired_reply import OLD_MODELS, SEED
from test_speaker_eval import speaker_cache
from test_support import module, synthetic_messages


def write_lines(path, rows):
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')


def make_cache(root):
    items = context_cases(40)
    for case in items:
        case['as_of'] = int(case['as_of'])
    metadata, records = speaker_cache(root / 'cache', items, [case['case_id'] for case in items])
    for record in records:
        record['condition']['details']['candidate'] = 'PRIVATE CANDIDATE ' + record['case_id']
    write_lines(root / 'cache' / 'c12-cache.private.jsonl', records)
    return items, metadata, records


class CalibrationBridge:
    def __init__(self, out, *, fail_at=None, refusal=None, fatal=None, crash_at=None, unknown_usage=False, tokens=4):
        self.out, self.calls = out, []
        self.fail_at, self.refusal, self.crash_at, self.unknown_usage = fail_at, refusal, crash_at, unknown_usage
        self.tokens = tokens
        self.fatal = fatal
        self.dispatch_policy = DispatchPolicy([out / 'dispatch.jsonl'], token_limit=1000000, cooldown_seconds=0)
        self.stopped, self.stop_reason, self.fatal_code = threading.Event(), None, None

    def judge(self, task, data, case, history, rubric, variant='V2'):
        self.calls.append((task, copy.deepcopy(data), copy.deepcopy(case), copy.deepcopy(history), rubric, variant))
        self.assert_intent_durable()
        path = self.dispatch_policy.paths[0]
        request_id = 'synthetic-' + str(self.dispatch_policy.snapshot()['attempts'] + 1)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps({'event': 'dispatch', 'request_id': request_id,
                                     'reservation_id': 'r-' + request_id, 'reserved_tokens': self.tokens}) + '\n')
        if len(self.calls) == self.crash_at:
            raise KeyboardInterrupt()
        result = {'event': 'result', 'request_id': request_id, 'http_status': 200,
                  'usage': None if self.unknown_usage else {'total_tokens': self.tokens}}
        failed = len(self.calls) in self.fail_at if isinstance(self.fail_at, tuple) else len(self.calls) == self.fail_at
        if failed:
            result.update(http_status=403 if self.refusal else None,
                          code='http_status' if self.refusal else 'transport_failed', timestamp_ms=0)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(result) + '\n')
        if failed:
            if self.refusal:
                self.stop_reason = self.refusal
                self.stopped.set()
                raise StopEgress(self.refusal)
            if self.fatal:
                self.fatal_code = self.fatal
                raise EvalError(self.fatal)
            raise EvalError('BRIDGE_TRANSPORT_FAILED')
        return {'human_choice': 'A'}

    def assert_intent_durable(self):
        calibration = module('judge_calibration')
        records = [json.loads(line) for line in (self.out / calibration.CHECKPOINT).read_text(encoding='utf-8').splitlines()]
        latest = records[-1]
        if latest['event'] != 'case' or latest['stages'][latest['current_stage']]['status'] != 'interrupted_unknown':
            raise AssertionError('durable stage intent missing before judge dispatch')

    def call(self, *args, **kwargs):
        raise AssertionError('calibration must never generate or call tools')


class JudgeCalibrationTests(unittest.TestCase):
    def setUp(self):
        self.calibration = module('judge_calibration')
        self.assertIsNotNone(self.calibration, 'judge calibration mode is missing')

    def test_120_new_judges_balance_positions_and_reuse_identical_material(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, _, _ = make_cache(root)
            bridge = CalibrationBridge(root / 'run')
            report = self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
            self.assertEqual(len(bridge.calls), 120)
            self.assertEqual(report['complete_cases'], 40)
            self.assertEqual(report['attempts'], 120)
            self.assertEqual(report['known_tokens'], 480)
            self.assertEqual(report['usage_missing'], 0)
            expected = sorted(case['case_id'] for case in items)
            random.Random(SEED).shuffle(expected)
            self.assertEqual([bridge.calls[i][2]['case_id'] for i in range(0, 120, 3)], expected)
            first_positions = []
            for index in range(40):
                trio = bridge.calls[index * 3:index * 3 + 3]
                self.assertTrue(all(call[0] == 'reply_blind' and call[5] == 'V3' for call in trio))
                self.assertEqual(trio[0][2:5], trio[1][2:5])
                self.assertEqual(trio[0][2:5], trio[2][2:5])
                first, swapped, repeat = [call[1]['options'] for call in trio]
                self.assertEqual(list(first), ['A', 'B'])
                self.assertEqual(first, repeat)
                self.assertEqual(first, {'A': swapped['B'], 'B': swapped['A']})
                first_positions.append('A' if first['A'].startswith('PRIVATE CANDIDATE') else 'B')
            self.assertEqual(first_positions.count('A'), 20)
            self.assertEqual(first_positions.count('B'), 20)
            self.assertEqual(report['position_bias']['mean'], 1)
            self.assertEqual(report['position_bias']['binary_paired_n'], 40)
            self.assertEqual(report['position_disagreement_rate']['mean'], 1)
            self.assertEqual(report['same_position_agreement_rate']['mean'], 1)
            self.assertNotIn('PRIVATE CANDIDATE', json.dumps(report))
            self.assertNotIn('SYNTHETIC REFERENCE', json.dumps(report))
            self.assertNotIn('SYNTHETIC PRIVATE', json.dumps(report))
            self.assertFalse(report['position_bias']['supports_directional_conclusion'])

    def test_entire_40_cache_and_source_preflight_precedes_first_judge(self):
        for corruption in ('missing', 'extra', 'duplicate', 'source', 'rubric', 'voice', 'reference'):
            with self.subTest(corruption=corruption), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                items, metadata, records = make_cache(root)
                if corruption == 'missing':
                    records.pop()
                elif corruption == 'extra':
                    records.append(copy.deepcopy(records[-1]) | {'case_id': 'extra'})
                elif corruption == 'duplicate':
                    records.append(copy.deepcopy(records[-1]))
                elif corruption == 'source':
                    items[-1]['as_of'] += 1
                elif corruption == 'rubric':
                    metadata['rubric_version'] = 'v2'
                elif corruption == 'voice':
                    records[-1]['condition']['source']['variant'] = 'V3+voice'
                else:
                    items[-1]['reference'] = ''
                (root / 'cache' / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
                write_lines(root / 'cache' / 'c12-cache.private.jsonl', records)
                bridge = CalibrationBridge(root / 'run')
                with self.assertRaises(EvalError):
                    self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
                self.assertEqual(bridge.calls, [])

    def test_requires_40_and_duplicate_input_ids_are_not_silently_overwritten(self):
        for duplicate in (False, True):
            with self.subTest(duplicate=duplicate), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                items, _, _ = make_cache(root)
                if duplicate:
                    items.append(copy.deepcopy(items[-1]))
                else:
                    metadata = json.loads((root / 'cache' / 'c12-cache.metadata.json').read_text(encoding='utf-8'))
                    metadata['expected_count'] = 39
                    (root / 'cache' / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
                bridge = CalibrationBridge(root / 'run')
                with self.assertRaises(EvalError):
                    self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
                self.assertEqual(bridge.calls, [])

    def test_larger_replay_set_uses_only_the_fixed_cached_40(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, _, _ = make_cache(root)
            items += [copy.deepcopy(items[0]) | {'case_id': f'reply-{index}'} for index in range(41, 118)]
            bridge = CalibrationBridge(root / 'run')
            report = self.calibration.run_judge_calibration(list(reversed(items)), synthetic_messages(), bridge, root / 'run', root / 'cache')
            self.assertEqual(report['cases'], 40)
            self.assertEqual(report['complete_cases'], 40)
            self.assertEqual(len(bridge.calls), 120)
            self.assertEqual({call[2]['case_id'] for call in bridge.calls}, {case['case_id'] for case in items[:40]})

    def test_global_failure_and_token_stops_use_existing_policy_without_more_dispatch(self):
        for fail_at, tokens, reason, attempts in (((1, 2, 3), 4, 'CONSECUTIVE_TRANSPORT_FAILURES', 3),
                ((1, 5, 9), 4, 'TRANSPORT_FAILURE_RATE', 20), (None, 1000000, 'TOKEN_LIMIT', 1)):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                items, _, _ = make_cache(root)
                bridge = CalibrationBridge(root / 'run', fail_at=fail_at, tokens=tokens)
                report = self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
                self.assertEqual(report['stop_reason'], reason)
                self.assertEqual(report['attempts'], attempts)
                self.assertEqual(len(bridge.calls), attempts)
                resumed = CalibrationBridge(root / 'run')
                again = self.calibration.run_judge_calibration(items, synthetic_messages(), resumed, root / 'run', root / 'cache', resume=True)
                self.assertEqual(resumed.calls, [])
                self.assertEqual(again['stop_reason'], reason)

    def test_public_stage_projection_drops_unknown_objects_and_bodies(self):
        record = self.calibration._new_record('synthetic-case')
        record['status'] = {'body': 'PRIVATE BODY SENTINEL'}
        record['reason'] = {'body': 'PRIVATE BODY SENTINEL'}
        for key in ('status', 'ai_side', 'human_choice', 'selected_ai'):
            record['stages']['first'][key] = {'body': 'PRIVATE BODY SENTINEL'}
        stats = {'attempts': 0, 'known_tokens': 0, 'usage_known': 0, 'usage_missing': 0}
        report = self.calibration.calibration_report([record], stats)
        self.assertNotIn('PRIVATE BODY SENTINEL', json.dumps(report))
        self.assertIsNone(report['cases_detail'][0]['status'])
        self.assertTrue(all(value is None for value in report['cases_detail'][0]['stages']['first'].values()))

    def test_private_configuration_binds_only_the_material_actually_sent(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, _, _ = make_cache(root)
            rows = synthetic_messages()
            rows[-1]['text'] = 'UNUSED FUTURE BODY SENTINEL'
            self.calibration.run_judge_calibration(items, rows, CalibrationBridge(root / 'run'), root / 'run', root / 'cache')
            config = (root / 'run' / self.calibration.CONFIG).read_text(encoding='utf-8')
            self.assertNotIn('UNUSED FUTURE BODY SENTINEL', config)
            self.assertIn('PRIVATE CANDIDATE', config)

    def test_failure_excludes_whole_case_and_does_not_retry_any_stage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, _, _ = make_cache(root)
            bridge = CalibrationBridge(root / 'run', fail_at=2, unknown_usage=True)
            report = self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
            self.assertEqual(report['complete_cases'], 39)
            self.assertEqual(report['position_bias']['n'], 39)
            self.assertEqual(report['position_disagreement_rate']['n'], 39)
            self.assertEqual(report['same_position_agreement_rate']['n'], 39)
            self.assertEqual(len(bridge.calls), 119)
            self.assertIsNone(report['known_tokens'])
            self.assertEqual(report['usage_missing'], 119)
            before = (root / 'run' / report['report_file']).read_bytes()
            resumed = CalibrationBridge(root / 'run')
            second = self.calibration.run_judge_calibration(items, synthetic_messages(), resumed, root / 'run', root / 'cache', resume=True)
            self.assertEqual(resumed.calls, [])
            self.assertEqual(second['complete_cases'], 39)
            self.assertEqual((root / 'run' / report['report_file']).read_bytes(), before)
            self.assertNotEqual(second['report_file'], report['report_file'])

    def test_refusal_stop_and_ledger_survive_restart(self):
        for reason in ('HTTP_401', 'HTTP_403', 'APPROVAL_DENIED', 'E1_CROSS_ORIGIN_REDIRECT', 'E1_RESPONSE_TOO_LARGE',
                       'USAGE_EXCEEDED_RESERVATION', 'UNRESERVED_DISPATCH'):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                items, _, _ = make_cache(root)
                bridge = CalibrationBridge(root / 'run', fail_at=1, refusal=reason)
                first = self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
                self.assertEqual(first['complete_cases'], 0)
                self.assertEqual(first['stop_reason'], reason)
                self.assertIsNone(first['position_bias']['mean'])
                ledger = (root / 'run' / 'dispatch.jsonl').read_bytes()
                resumed = CalibrationBridge(root / 'run')
                second = self.calibration.run_judge_calibration(items, synthetic_messages(), resumed, root / 'run', root / 'cache', resume=True)
                self.assertEqual(len(bridge.calls), 1)
                self.assertEqual(resumed.calls, [])
                self.assertEqual(second['stop_reason'], reason)
                self.assertEqual((root / 'run' / 'dispatch.jsonl').read_bytes(), ledger)

    def test_crash_after_intent_is_unknown_and_that_case_is_never_replayed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, _, _ = make_cache(root)
            with self.assertRaises(KeyboardInterrupt):
                self.calibration.run_judge_calibration(items, synthetic_messages(), CalibrationBridge(root / 'run', crash_at=2), root / 'run', root / 'cache')
            resumed = CalibrationBridge(root / 'run')
            report = self.calibration.run_judge_calibration(items, synthetic_messages(), resumed, root / 'run', root / 'cache', resume=True)
            self.assertEqual(report['complete_cases'], 39)
            self.assertEqual(len(resumed.calls), 117)
            self.assertEqual(report['usage_missing'], 1)

    def test_crash_after_durable_error_preserves_only_actual_bridge_latches(self):
        for fatal, refusal in (('BRIDGE_PROTOCOL_ERROR', None), ('BRIDGE_TIMEOUT', None),
                               ('BRIDGE_START_FAILED', None), ('BRIDGE_EXIT_FAILED', None),
                               ('BRIDGE_INVALID_REQUEST', None), ('BRIDGE_PREPARE_INVALID', None),
                               ('BRIDGE_LIMIT_NOT_APPLIED', None), ('BRIDGE_RESERVATION_INSUFFICIENT', None),
                               ('DISPATCH_POLICY_REQUIRED', None), (None, 'HTTP_403'), (None, None)):
            with self.subTest(fatal=fatal, refusal=refusal), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                items, _, _ = make_cache(root)
                original = self.calibration._append_checkpoint
                def append_then_crash(path, value):
                    original(path, value)
                    if value.get('event') == 'case' and value.get('reason'):
                        raise KeyboardInterrupt()
                first = CalibrationBridge(root / 'run', fail_at=1, fatal=fatal, refusal=refusal)
                with patch.object(self.calibration, '_append_checkpoint', side_effect=append_then_crash), self.assertRaises(KeyboardInterrupt):
                    self.calibration.run_judge_calibration(items, synthetic_messages(), first, root / 'run', root / 'cache')
                saved = [json.loads(line) for line in (root / 'run' / self.calibration.CHECKPOINT).read_text(encoding='utf-8').splitlines()]
                self.assertEqual(len(first.calls), 1)
                self.assertFalse(any(value['event'] == 'run_stop' for value in saved))
                resumed = CalibrationBridge(root / 'run')
                report = self.calibration.run_judge_calibration(items, synthetic_messages(), resumed, root / 'run', root / 'cache', resume=True)
                self.assertEqual(len(resumed.calls), 0 if fatal or refusal else 117)
                self.assertEqual(report['fatal_code'], fatal)
                self.assertEqual(report['stop_reason'], refusal)
                self.assertEqual(report['complete_cases'], 0 if fatal or refusal else 39)

    def test_case_checkpoint_stop_fields_are_whitelisted_and_latched(self):
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = Path(temporary) / self.calibration.CHECKPOINT
            record = self.calibration._new_record('synthetic-case')
            record.update(stop_reason='HTTP_403', fatal_code='BRIDGE_PROTOCOL_ERROR')
            cleared = record | {'stop_reason': None, 'fatal_code': None}
            write_lines(checkpoint, [record, cleared])
            stats = {'attempts': 0}
            _, stopped = self.calibration._load_records(checkpoint, ['synthetic-case'], {'synthetic-case': 'A'}, stats)
            self.assertEqual(stopped, ('HTTP_403', 'BRIDGE_PROTOCOL_ERROR'))
            for field in ('stop_reason', 'fatal_code'):
                for value in ('PRIVATE STOP SENTINEL', {'body': 'PRIVATE STOP SENTINEL'}, 1):
                    with self.subTest(field=field, value=value):
                        write_lines(checkpoint, [record | {field: value}])
                        with self.assertRaisesRegex(EvalError, '^CALIBRATION_INVALID_CHECKPOINT$'):
                            self.calibration._load_records(checkpoint, ['synthetic-case'], {'synthetic-case': 'A'}, stats)

    def test_crash_after_durable_stage_result_resumes_only_missing_stages(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, _, _ = make_cache(root)
            original = self.calibration._append_checkpoint
            def append_then_crash(path, value):
                original(path, value)
                if value.get('event') == 'case' and value.get('status') == 'pending':
                    raise KeyboardInterrupt()
            first = CalibrationBridge(root / 'run')
            with patch.object(self.calibration, '_append_checkpoint', side_effect=append_then_crash), self.assertRaises(KeyboardInterrupt):
                self.calibration.run_judge_calibration(items, synthetic_messages(), first, root / 'run', root / 'cache')
            self.assertEqual(len(first.calls), 1)
            resumed = CalibrationBridge(root / 'run')
            report = self.calibration.run_judge_calibration(items, synthetic_messages(), resumed, root / 'run', root / 'cache', resume=True)
            self.assertEqual(len(resumed.calls), 119)
            self.assertEqual(report['complete_cases'], 40)
            self.assertEqual(report['attempts'], 120)

    def identifier_cli(self, root):
        runner = module('run')
        items, _, records = make_cache(root)
        for record in records:
            record['condition']['details']['candidate'] += ' SYNTHETIC-NAME-SENTINEL SYNTHETIC-ACCOUNT-SENTINEL'
        write_lines(root / 'cache' / 'c12-cache.private.jsonl', records)
        sets = root / 'sets'
        sets.mkdir()
        write_lines(sets / 'replay.jsonl', items)
        write_lines(sets / 'source-map.jsonl', source_map(synthetic_messages()))
        identifiers = {'names': ['SYNTHETIC-NAME-SENTINEL', 'SECOND-SYNTHETIC-NAME'],
                       'accounts': ['SYNTHETIC-ACCOUNT-SENTINEL', 'SECOND-SYNTHETIC-ACCOUNT']}
        identifier_path = root / 'identifiers.json'
        identifier_path.write_text(json.dumps(identifiers | {'unused': 'UNUSED-IDENTIFIER-FIELD'}), encoding='utf-8')
        args = ['--track', 'reply', '--sets', str(sets), '--history', str(root / 'unused-history'),
                '--out', str(root / 'run'), '--bridge-command', '["synthetic"]', '--approved-egress',
                '--judge-calibration', '--c12-cache', str(root / 'cache'), '--identifiers-json', str(identifier_path)]
        return runner, args, identifiers, identifier_path

    def crash_first_identifier_cli(self, runner, args, root):
        original = self.calibration._append_checkpoint
        bridges = []
        def factory(*unused_args, **kwargs):
            bridge = CalibrationBridge(root / 'run')
            bridge.identifiers = kwargs['identifiers']
            bridge.synthetic_secret = 'SYNTHETIC-KEY-VALUE-SENTINEL'
            bridges.append(bridge)
            return bridge
        def append_then_crash(path, value):
            original(path, value)
            if value.get('event') == 'case' and value.get('status') == 'pending':
                raise KeyboardInterrupt()
        with patch.object(runner, 'Bridge', side_effect=factory), patch.object(runner, 'read_export', return_value=synthetic_messages()), patch.object(
                self.calibration, '_append_checkpoint', side_effect=append_then_crash), redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            runner.main(args)
        self.assertEqual(len(bridges[0].calls), 1)
        return factory, bridges

    def test_cli_resume_rejects_same_file_changed_identifier_contents_before_dispatch(self):
        for change in ('empty', 'order'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                runner, args, identifiers, path = self.identifier_cli(root)
                factory, bridges = self.crash_first_identifier_cli(runner, args, root)
                changed = {'names': [], 'accounts': []} if change == 'empty' else {
                    key: list(reversed(value)) for key, value in identifiers.items()}
                path.write_text(json.dumps(changed), encoding='utf-8')
                with patch.object(runner, 'Bridge', side_effect=factory), patch.object(runner, 'read_export', return_value=synthetic_messages()), redirect_stdout(
                        io.StringIO()), redirect_stderr(io.StringIO()):
                    code = runner.main(args + ['--resume'])
                self.assertEqual(len(bridges[-1].calls), 0)
                self.assertEqual(code, 1)

    def test_cli_resume_accepts_new_file_same_dictionary_and_keeps_identifiers_private(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner, args, identifiers, _ = self.identifier_cli(root)
            factory, bridges = self.crash_first_identifier_cli(runner, args, root)
            other = root / 'same-contents-new-file.json'
            other.write_text(json.dumps(identifiers), encoding='utf-8')
            resumed_args = args[:-2] + ['--identifiers-json', str(other), '--resume']
            with patch.object(runner, 'Bridge', side_effect=factory), patch.object(runner, 'read_export', return_value=synthetic_messages()), redirect_stdout(io.StringIO()):
                self.assertEqual(runner.main(resumed_args), 0)
            self.assertEqual(len(bridges[-1].calls), 119)
            private_text = (root / 'run' / self.calibration.CONFIG).read_text(encoding='utf-8')
            config = json.loads(private_text)
            self.assertEqual(config['identifiers'], identifiers)
            self.assertNotIn('UNUSED-IDENTIFIER-FIELD', private_text)
            self.assertNotIn('SYNTHETIC-KEY-VALUE-SENTINEL', private_text)
            public_text = (root / 'run' / self.calibration.REPORT).read_text(encoding='utf-8')
            for sentinel in ('SYNTHETIC-NAME-SENTINEL', 'SYNTHETIC-ACCOUNT-SENTINEL', 'SYNTHETIC-KEY-VALUE-SENTINEL'):
                self.assertNotIn(sentinel, public_text)

    def test_invalid_identifier_types_fail_with_fixed_error_before_dispatch(self):
        for value in (None, 'PRIVATE DICTIONARY SENTINEL', [], {'names': 'PRIVATE DICTIONARY SENTINEL'},
                      {'names': [{'text': 'PRIVATE DICTIONARY SENTINEL'}]}, {'accounts': [1]}):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                items, _, _ = make_cache(root)
                bridge = CalibrationBridge(root / 'run')
                bridge.identifiers = value
                with self.assertRaisesRegex(EvalError, '^INVALID_CALIBRATION_IDENTIFIERS$'):
                    self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
                self.assertEqual(bridge.calls, [])

    def test_resume_rejects_material_drift_and_missing_or_torn_ledger(self):
        for corruption in ('candidate', 'reference', 'context', 'ledger', 'torn_ledger', 'truncated_ledger', 'torn_checkpoint', 'status_object'):
            with self.subTest(corruption=corruption), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                items, _, records = make_cache(root)
                self.calibration.run_judge_calibration(items, synthetic_messages(), CalibrationBridge(root / 'run'), root / 'run', root / 'cache')
                rows = synthetic_messages()
                if corruption == 'candidate':
                    records[-1]['condition']['details']['candidate'] = 'CHANGED PRIVATE CANDIDATE'
                    write_lines(root / 'cache' / 'c12-cache.private.jsonl', records)
                elif corruption == 'reference':
                    items[-1]['reference'] = 'CHANGED PRIVATE REFERENCE'
                elif corruption == 'context':
                    rows[90]['text'] = 'CHANGED USED SOURCE'
                elif corruption == 'ledger':
                    (root / 'run' / 'dispatch.jsonl').unlink()
                elif corruption in ('torn_ledger', 'truncated_ledger'):
                    (root / 'run' / 'dispatch.jsonl').write_text('{"event":' if corruption == 'torn_ledger' else '', encoding='utf-8')
                elif corruption == 'torn_checkpoint':
                    with (root / 'run' / self.calibration.CHECKPOINT).open('a', encoding='utf-8') as stream:
                        stream.write('{"event":')
                else:
                    checkpoint = root / 'run' / self.calibration.CHECKPOINT
                    saved = [json.loads(line) for line in checkpoint.read_text(encoding='utf-8').splitlines()]
                    saved[-1]['stages']['first']['status'] = {'body': 'PRIVATE BODY SENTINEL'}
                    write_lines(checkpoint, saved)
                bridge = CalibrationBridge(root / 'run')
                with self.assertRaises(EvalError):
                    self.calibration.run_judge_calibration(items, rows, bridge, root / 'run', root / 'cache', resume=True)
                self.assertEqual(bridge.calls, [])

    def test_models_are_recorded_and_an_old_configuration_record_or_other_model_cache_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, metadata, _ = make_cache(root)
            self.calibration.run_judge_calibration(items, synthetic_messages(), CalibrationBridge(root / 'run'), root / 'run', root / 'cache')
            config_path, checkpoint = root / 'run' / self.calibration.CONFIG, root / 'run' / self.calibration.CHECKPOINT
            config = json.loads(config_path.read_text(encoding='utf-8'))
            saved = [json.loads(line) for line in checkpoint.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(config['models'], eval_common.models())
            self.assertEqual({json.dumps(record['models']) for record in saved if record['event'] == 'case'}, {json.dumps(config['models'])})
            first_case = next(index for index, record in enumerate(saved) if record['event'] == 'case')
            faults = {'configuration_without_models': ({key: value for key, value in config.items() if key != 'models'}, saved),
                      'record_of_another_judge': (config, [record | {'models': OLD_MODELS} if index == first_case else record
                                                           for index, record in enumerate(saved)])}
            for fault, (configuration, records) in faults.items():
                with self.subTest(fault=fault):
                    config_path.write_text(json.dumps(configuration), encoding='utf-8')
                    write_lines(checkpoint, records)
                    original = checkpoint.read_bytes()
                    bridge = CalibrationBridge(root / 'run')
                    with self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                        self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'run', root / 'cache', resume=True)
                    self.assertEqual((bridge.calls, checkpoint.read_bytes()), ([], original))
            metadata['models'] = OLD_MODELS
            (root / 'cache' / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
            bridge = CalibrationBridge(root / 'fresh')
            with self.assertRaisesRegex(EvalError, '^CACHE_MODEL_MISMATCH$'):
                self.calibration.run_judge_calibration(items, synthetic_messages(), bridge, root / 'fresh', root / 'cache')
            self.assertEqual(bridge.calls, [])
            self.assertEqual([path.name for path in (root / 'fresh').iterdir()], [self.calibration.LOCK_NAME])

    def test_cli_new_mode_runs_only_judges_and_rejects_changed_rubric_or_cohort(self):
        runner = module('run')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, _, _ = make_cache(root)
            items += [copy.deepcopy(items[0]) | {'case_id': f'reply-{index}'} for index in range(41, 118)]
            sets = root / 'sets'
            sets.mkdir()
            write_lines(sets / 'replay.jsonl', items)
            write_lines(sets / 'source-map.jsonl', source_map(synthetic_messages()))
            args = ['--track', 'reply', '--sets', str(sets), '--history', str(root / 'unused-history'),
                    '--out', str(root / 'run'), '--bridge-command', '["synthetic"]', '--approved-egress',
                    '--judge-calibration', '--c12-cache', str(root / 'cache')]
            for extra in (['--rubric-version', 'v2'], ['--concurrency', '2'], ['--limit', '40']):
                with patch.object(runner, 'Bridge') as constructor, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(runner.main(args + extra), 1)
                    constructor.assert_not_called()
            bridge = CalibrationBridge(root / 'run')
            with patch.object(runner, 'Bridge', return_value=bridge), patch.object(runner, 'read_export', return_value=synthetic_messages()), redirect_stdout(io.StringIO()):
                self.assertEqual(runner.main(args), 0)
            self.assertEqual(len(bridge.calls), 120)

    def test_production_rust_loopback_first_403_stops_all_40_case_dispatch(self):
        runner = module('run')
        binary = Path(__file__).resolve().parents[2] / 'target/debug/examples/soul_eval_bridge.exe'
        self.assertTrue(binary.is_file(), 'production Rust bridge must be built by the main session')
        observed = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                observed.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                self.send_response(403)
                self.send_header('Content-Length', '0')
                self.end_headers()
            def log_message(self, *_):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items, _, _ = make_cache(root)
            sets = root / 'sets'
            sets.mkdir()
            write_lines(sets / 'replay.jsonl', items)
            write_lines(sets / 'source-map.jsonl', source_map(synthetic_messages()))
            args = ['--track', 'reply', '--sets', str(sets), '--history', str(root / 'unused-history'),
                    '--out', str(root / 'run'), '--bridge-command', json.dumps([str(binary)]), '--approved-egress',
                    '--key-env', 'SYNTHETIC_CALIBRATION_KEY', '--judge-calibration', '--c12-cache', str(root / 'cache')]
            with patch.object(eval_common, 'ENDPOINT', f'http://127.0.0.1:{server.server_port}'), patch.dict(
                    os.environ, {'SYNTHETIC_CALIBRATION_KEY': 'synthetic-only'}), patch.object(
                    runner, 'read_export', return_value=synthetic_messages()), redirect_stdout(io.StringIO()):
                result = runner.main(args)
                report_path = root / 'run' / self.calibration.REPORT
                diagnostic = report_path.read_text(encoding='utf-8') if report_path.is_file() else 'no report written'
                self.assertEqual(result, 2, diagnostic)
                report = json.loads((root / 'run' / self.calibration.REPORT).read_text(encoding='utf-8'))
                self.assertEqual(report['stop_reason'], 'HTTP_403')
                self.assertEqual(report['cases'], 40)
                self.assertEqual(report['complete_cases'], 0)
                self.assertEqual(len(observed), 1)
                self.assertIn('reply_blind', json.dumps(observed[0]))
                config = json.loads((root / 'run' / self.calibration.CONFIG).read_text(encoding='utf-8'))
                self.assertEqual(observed[0]['model'], config['models']['judge'])
                self.assertEqual(runner.main(args + ['--resume']), 2)
                self.assertEqual(len(observed), 1)


if __name__ == '__main__':
    unittest.main()
