"""Paired recovery tests use synthetic records and an in-process bridge only."""
import copy
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from test_support import FAKE_BRIDGE, module, synthetic_messages
import eval_common
from eval_common import EvalError, StopEgress, message_timestamp, models


SEED = 20261027
OLD_MODELS = {'generator': 'gpt-6.1-sol', 'judge': 'gpt-5.6-sol'}


def cases(count=3):
    rows = synthetic_messages()
    return [{'case_id': f'reply-{index}', 'contact_id': 'c_a', 'as_of': message_timestamp(rows[50]),
             'context': [], 'reference_ids': [], 'reference': 'SYNTHETIC REFERENCE'}
            for index in range(1, count + 1)]


def complete(variant='V2', bad=0, count=0):
    return {'status': 'ok', 'metrics': {'fool_rate': 0, 'stance': 1, 'style': 3, 'assistant_tone': 0,
        'fabricated_assertion_count': bad, 'assertion_count': count,
        'fabricated_assertion_rate': bad / count if count else None, 'latency_ms': 1, 'tokens': 2},
        'details': {'candidate': 'SYNTHETIC PRIVATE CANDIDATE', 'blind': {}, 'quality': {}, 'assertions': []},
        'attribution': None, 'source': {'variant': variant, 'seed': SEED, 'models': models()}}


class SyntheticBridge:
    def __init__(self, checkpoint=None, fail_case=None, refusal=False):
        self.calls = []
        self.stopped = threading.Event()
        self.fatal_code = None
        self.stop_reason = None
        self.checkpoint = checkpoint
        self.fail_case = fail_case
        self.refusal = refusal

    def call(self, operation, case, history, variant='V2', **kwargs):
        if self.checkpoint:
            checkpoint = [json.loads(line) for line in self.checkpoint.read_text(encoding='utf-8').splitlines()]
            latest = [item for item in checkpoint if item['case_id'] == case['case_id']][-1]
            if latest['status'] != 'interrupted_unknown':
                raise AssertionError('dispatch intent was not checkpointed before call')
        self.calls.append((case['case_id'], variant, operation))
        if case['case_id'] == self.fail_case:
            if self.refusal:
                self.stopped.set()
                self.stop_reason = 'HTTP_403'
                raise StopEgress('HTTP_403')
            raise EvalError('BRIDGE_TRANSPORT_FAILED')
        return {'ok': True, 'text': 'SYNTHETIC PRIVATE CANDIDATE', 'usage': {'total_tokens': 2}}

    def judge(self, task, data, case, history, rubric, variant='V2'):
        self.calls.append((case['case_id'], variant, task))
        return {'reply_blind': {'human_choice': 'A'},
                'reply_quality': {'stance': 1, 'style': 3, 'assistant_tone': 0},
                'extract_assertions': {'assertions': []}}[task]


class PairedReplyTests(unittest.TestCase):
    def setUp(self):
        self.paired = module('paired_reply')
        self.assertIsNotNone(self.paired, 'paired reply runner is missing')

    def legacy(self, directory, items, seed=SEED, variant='V2', source=None):
        records = []
        for case in items:
            row = {'case_id': case['case_id'], 'contact_id': case['contact_id']} | complete()
            row['source'] = {'models': models()} if source is None else source
            records.append(row)
        directory.mkdir()
        (directory / 'dispatch.jsonl').write_text('', encoding='utf-8')
        (directory / 'reply-V2.private.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in records), encoding='utf-8')
        report = {'track': 'reply', 'variant': variant, 'seed': seed, 'cases_detail': [
            {'case_id': row['case_id'], 'contact_hash': hashlib.sha256(row['contact_id'].encode()).hexdigest()[:16],
             'status': row['status'], 'metrics': row['metrics']} for row in records]}
        (directory / 'reply-V2.report.json').write_text(json.dumps(report), encoding='utf-8')
        return records

    def test_shuffled_cases_generate_both_conditions_before_judging_and_checkpoint_intent(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'new'
            bridge = SyntheticBridge(out / 'reply-paired.private.jsonl')
            report = self.paired.run_paired(cases(), synthetic_messages(), bridge, out, SEED)
            expected = [item['case_id'] for item in cases()]
            random.Random(SEED).shuffle(expected)
            self.assertEqual([call[0] for call in bridge.calls if call[2] == 'draft' and call[1] == 'V2'], expected)
            for case_id in expected:
                calls = [call for call in bridge.calls if call[0] == case_id]
                self.assertEqual([call[1:] for call in calls[:2]], [('V2', 'draft'), ('V3', 'draft')])
                self.assertEqual(len(calls), 8)
            self.assertEqual(report['status_counts'], {'completed': 3, 'interrupted_unknown': 0, 'not_dispatched': 0})
            self.assertEqual(report['paired_n'], 3)
            self.assertEqual(report['anonymous_contacts'], 1)
            self.assertEqual(report['max_cases_per_contact'], 3)
            encoded = json.dumps(report)
            self.assertNotIn('SYNTHETIC PRIVATE', encoded)
            self.assertNotIn('c_a', encoded)

    def test_one_transport_failure_interrupts_only_that_case_and_continues(self):
        items = cases()
        failed = items[0]['case_id']
        with tempfile.TemporaryDirectory() as temporary:
            bridge = SyntheticBridge(fail_case=failed)
            report = self.paired.run_paired(items, synthetic_messages(), bridge, Path(temporary) / 'new', SEED)
            self.assertEqual(report['paired_n'], 2)
            self.assertEqual(report['status_counts']['interrupted_unknown'], 1)
            self.assertEqual(sum(call[0] == failed for call in bridge.calls), 1)
            self.assertEqual(report['variants']['V2']['cases'], 2)

    def test_refusal_stops_new_dispatches_and_preserves_pending_count(self):
        items = cases()
        order = list(items)
        random.Random(SEED).shuffle(order)
        with tempfile.TemporaryDirectory() as temporary:
            bridge = SyntheticBridge(fail_case=order[0]['case_id'], refusal=True)
            report = self.paired.run_paired(items, synthetic_messages(), bridge, Path(temporary) / 'new', SEED)
            self.assertEqual(len(bridge.calls), 1)
            self.assertEqual(report['stop_reason'], 'HTTP_403')
            self.assertEqual(report['status_counts'], {'completed': 0, 'interrupted_unknown': 1, 'not_dispatched': 2})

    def test_legacy_ok_v2_is_reused_and_old_interrupted_cases_never_dispatch(self):
        items = cases(10)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old = root / 'old'
            self.legacy(old, items[:7])
            original = (old / 'reply-V2.private.jsonl').read_bytes()
            bridge = SyntheticBridge()
            report = self.paired.run_paired(items, synthetic_messages(), bridge, root / 'new', SEED, old)
            self.assertEqual(report['paired_n'], 8)
            self.assertEqual(report['reused_v2'], 7)
            self.assertFalse(any(call[0] in ('reply-8', 'reply-9') for call in bridge.calls))
            self.assertFalse(any(call[1] == 'V2' and call[0] != 'reply-10' for call in bridge.calls))
            self.assertEqual((old / 'reply-V2.private.jsonl').read_bytes(), original)

    def test_legacy_seed_variant_contact_and_metric_mismatch_are_rejected_before_dispatch(self):
        for fault in ('seed', 'variant', 'contact', 'metrics'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                old = root / 'old'
                records = self.legacy(old, cases(1), seed=7 if fault == 'seed' else SEED,
                                      variant='V3' if fault == 'variant' else 'V2')
                if fault in ('contact', 'metrics'):
                    if fault == 'contact':
                        records[0]['contact_id'] = 'c_other'
                    else:
                        records[0]['metrics'].pop('stance')
                    (old / 'reply-V2.private.jsonl').write_text(json.dumps(records[0]) + '\n', encoding='utf-8')
                bridge = SyntheticBridge()
                with self.assertRaises(EvalError):
                    self.paired.run_paired(cases(1), synthetic_messages(), bridge, root / 'new', SEED, old)
                self.assertEqual(bridge.calls, [])

    def test_paired_ratio_difference_resamples_same_cases_and_uses_sum_counts(self):
        records = []
        for case, v2, v3 in zip(cases(2), ((1, 1), (0, 9)), ((0, 1), (1, 1))):
            records.append({'case_id': case['case_id'], 'contact_id': case['contact_id'], 'seed': SEED,
                            'status': 'completed', 'conditions': {'V2': complete('V2', *v2), 'V3': complete('V3', *v3)}})
        metric = self.paired.paired_report(records, SEED)['paired_differences']['fabricated_assertion_rate']
        self.assertAlmostEqual(metric['mean'], .4)
        self.assertEqual(metric['ci95'], [-1.0, 1.0])
        self.assertEqual(metric['n'], 2)
        self.assertEqual(metric['bootstrap_unit'], 'paired_case')

    def test_zero_assertion_denominator_remains_missing_in_difference(self):
        case = cases(1)[0]
        record = {'case_id': case['case_id'], 'contact_id': case['contact_id'], 'seed': SEED,
                  'status': 'completed', 'conditions': {'V2': complete('V2'), 'V3': complete('V3')}}
        metric = self.paired.paired_report([record], SEED)['paired_differences']['fabricated_assertion_rate']
        self.assertIsNone(metric['mean'])
        self.assertIsNone(metric['ci95'])

    def test_resume_completed_and_interrupted_checkpoint_records_never_dispatch_again(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = SyntheticBridge(fail_case='reply-1')
            self.paired.run_paired(cases(), synthetic_messages(), first, root / 'first', SEED)
            second = SyntheticBridge()
            report = self.paired.run_paired(cases(), synthetic_messages(), second, root / 'second', SEED, root / 'first')
            self.assertEqual(second.calls, [])
            self.assertEqual(report['paired_n'], 2)
            self.assertEqual(report['status_counts']['interrupted_unknown'], 1)

    def test_output_must_be_new_and_cannot_alias_resume_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old = root / 'old'
            self.legacy(old, cases(1))
            with self.assertRaises(EvalError):
                self.paired.run_paired(cases(1), synthetic_messages(), SyntheticBridge(), old, SEED, old)
            out = root / 'new'
            self.paired.run_paired(cases(1), synthetic_messages(), SyntheticBridge(), out, SEED)
            with self.assertRaises(EvalError):
                self.paired.run_paired(cases(1), synthetic_messages(), SyntheticBridge(), out, SEED)

    def test_cli_runs_paired_mode_with_policy_and_preserves_legacy_source(self):
        run = module('run')
        common = module('eval_common')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sets = root / 'sets'
            sets.mkdir()
            rows = synthetic_messages()
            items = cases(1)
            (sets / 'replay.jsonl').write_text(json.dumps(items[0]) + '\n', encoding='utf-8')
            (sets / 'source-map.jsonl').write_text(''.join(json.dumps(item) + '\n' for item in common.source_map(rows)), encoding='utf-8')
            history = root / 'synthetic.jsonl'
            history.write_text(json.dumps({'format': 'soul-import-v1', 'version': 1}) + '\n' +
                               ''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
            old = root / 'old'
            self.legacy(old, items)
            bridge = SyntheticBridge()
            supplied = {}
            def factory(*args, **kwargs):
                supplied.update(kwargs)
                bridge.dispatch_policy = kwargs.get('dispatch_policy')
                return bridge
            with patch.object(run, 'Bridge', side_effect=factory), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                try:
                    result = run.main(['--track', 'reply', '--sets', str(sets), '--history', str(history),
                        '--out', str(root / 'new'), '--bridge-command', '["synthetic-only"]',
                        '--approved-egress', '--paired-reply', '--resume-from', str(old)])
                except SystemExit as error:
                    result = error.code
            self.assertEqual(result, 0)
            self.assertIsNotNone(supplied.get('dispatch_policy'))
            report = json.loads((root / 'new' / 'reply-paired.report.json').read_text(encoding='utf-8'))
            self.assertEqual(report['paired_n'], 1)
            self.assertEqual(report['dispatch_ledger_paths'], [str(old / 'dispatch.jsonl'), str(root / 'new' / 'dispatch.jsonl')])
            self.assertFalse(any(call[1] == 'V2' for call in bridge.calls))

    def test_crash_after_generation_leaves_unknown_case_that_cannot_be_replayed(self):
        class CrashingBridge(SyntheticBridge):
            def judge(self, *args, **kwargs):
                raise KeyboardInterrupt()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(KeyboardInterrupt):
                self.paired.run_paired(cases(1), synthetic_messages(), CrashingBridge(), root / 'first', SEED)
            bridge = SyntheticBridge()
            report = self.paired.run_paired(cases(1), synthetic_messages(), bridge, root / 'second', SEED, root / 'first')
            self.assertEqual(bridge.calls, [])
            self.assertEqual(report['status_counts']['interrupted_unknown'], 1)
            checkpoint = [json.loads(line) for line in (root / 'first' / 'reply-paired.private.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual(checkpoint[-1]['conditions']['V2']['details']['generation']['text'], 'SYNTHETIC PRIVATE CANDIDATE')

    def test_crash_before_report_preserves_the_full_budget_ledger_chain(self):
        class CrashingBridge(SyntheticBridge):
            def judge(self, *args, **kwargs):
                raise KeyboardInterrupt()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bridge = CrashingBridge()
            paths = [root / 'legacy' / 'dispatch.jsonl', root / 'first' / 'dispatch.jsonl']
            paths[0].parent.mkdir()
            paths[0].write_text('', encoding='utf-8')
            bridge.dispatch_policy = module('eval_common').DispatchPolicy(paths)
            with self.assertRaises(KeyboardInterrupt):
                self.paired.run_paired(cases(1), synthetic_messages(), bridge, root / 'first', SEED)
            self.assertFalse((root / 'first' / 'reply-paired.report.json').exists())
            self.assertEqual(self.paired.resume_ledger_paths(root / 'first'), paths)

    def test_torn_last_checkpoint_write_retains_the_previous_unknown_intent(self):
        class CrashingBridge(SyntheticBridge):
            def judge(self, *args, **kwargs):
                raise KeyboardInterrupt()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(KeyboardInterrupt):
                self.paired.run_paired(cases(1), synthetic_messages(), CrashingBridge(), root / 'first', SEED)
            with (root / 'first' / 'reply-paired.private.jsonl').open('a', encoding='utf-8') as stream:
                stream.write('{"case_id":"reply-1",')
            bridge = SyntheticBridge()
            report = self.paired.run_paired(cases(1), synthetic_messages(), bridge, root / 'second', SEED, root / 'first')
            self.assertEqual(bridge.calls, [])
            self.assertEqual(report['status_counts']['interrupted_unknown'], 1)

    def test_policy_denial_before_any_dispatch_keeps_case_not_dispatched(self):
        class SyntheticPolicy:
            paths = []
            def snapshot(self):
                return {'attempts': 0, 'stop_reason': 'TOKEN_LIMIT'}
        class DeniedBridge(SyntheticBridge):
            dispatch_policy = SyntheticPolicy()
            def call(self, *args, **kwargs):
                self.stopped.set()
                self.stop_reason = 'TOKEN_LIMIT'
                raise StopEgress('TOKEN_LIMIT')
        with tempfile.TemporaryDirectory() as temporary:
            report = self.paired.run_paired(cases(), synthetic_messages(), DeniedBridge(), Path(temporary) / 'new', SEED)
            self.assertEqual(report['status_counts'], {'completed': 0, 'interrupted_unknown': 0, 'not_dispatched': 3})
            self.assertFalse(report['stopped_after_refusal'])

    def test_policy_denial_after_one_generation_keeps_case_interrupted(self):
        class SyntheticPolicy:
            paths = []
            attempts = 0
            def snapshot(self):
                return {'attempts': self.attempts, 'stop_reason': 'TOKEN_LIMIT' if self.attempts else None}
        class DeniedBridge(SyntheticBridge):
            def __init__(self):
                super().__init__()
                self.dispatch_policy = SyntheticPolicy()
            def call(self, *args, **kwargs):
                if self.dispatch_policy.attempts:
                    self.stopped.set()
                    self.stop_reason = 'TOKEN_LIMIT'
                    raise StopEgress('TOKEN_LIMIT')
                self.dispatch_policy.attempts += 1
                return super().call(*args, **kwargs)
        with tempfile.TemporaryDirectory() as temporary:
            report = self.paired.run_paired(cases(1), synthetic_messages(), DeniedBridge(), Path(temporary) / 'new', SEED)
            self.assertEqual(report['status_counts']['interrupted_unknown'], 1)

    def test_complete_condition_results_survive_a_crash_before_the_final_case_marker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.paired.run_paired(cases(1), synthetic_messages(), SyntheticBridge(), root / 'first', SEED)
            checkpoint = root / 'first' / 'reply-paired.private.jsonl'
            lines = checkpoint.read_text(encoding='utf-8').splitlines()
            checkpoint.write_text('\n'.join(lines[:-1]) + '\n', encoding='utf-8')
            (root / 'first' / 'reply-paired.report.json').unlink()
            bridge = SyntheticBridge()
            report = self.paired.run_paired(cases(1), synthetic_messages(), bridge, root / 'second', SEED, root / 'first')
            self.assertEqual(bridge.calls, [])
            self.assertEqual(report['paired_n'], 1)

    def test_missing_or_torn_paired_budget_metadata_cannot_fall_back_to_one_ledger(self):
        for contents in ('', '{"case_id":', '{}\n'):
            with self.subTest(contents=contents), tempfile.TemporaryDirectory() as temporary:
                source = Path(temporary) / 'source'
                source.mkdir()
                (source / 'reply-paired.private.jsonl').write_text(contents, encoding='utf-8')
                (source / 'dispatch.jsonl').write_text('', encoding='utf-8')
                with self.assertRaises(EvalError) as error:
                    self.paired.resume_ledger_paths(source)
                self.assertEqual(str(error.exception), 'INVALID_RESUME_DISPATCH_METADATA')

    def test_explicit_same_directory_resume_appends_and_skips_completed_and_unknown(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            first = SyntheticBridge(fail_case='reply-1')
            self.paired.run_paired(cases(), synthetic_messages(), first, out, SEED, source_revision='synthetic-git')
            checkpoint = out / 'reply-paired.private.jsonl'
            original = checkpoint.read_bytes()
            second = SyntheticBridge()
            report = self.paired.run_paired(list(reversed(cases())), synthetic_messages(), second, out, SEED,
                                            resume=True, source_revision='synthetic-git')
            self.assertEqual(second.calls, [])
            self.assertTrue(checkpoint.read_bytes().startswith(original))
            self.assertEqual(report['paired_n'], 2)
            self.assertTrue((out / 'reply-paired.report-0002.json').exists())

    def test_same_directory_resume_preserves_original_source_revision_after_head_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            self.paired.run_paired(cases(1), synthetic_messages(), SyntheticBridge(), out, SEED, source_revision='git-one')
            bridge = SyntheticBridge()
            report = self.paired.run_paired(cases(1), synthetic_messages(), bridge, out, SEED,
                                           resume=True, source_revision='git-two')
            self.assertEqual(bridge.calls, [])
            self.assertEqual(report['source_revision'], 'git-one')

    def test_same_directory_resume_does_not_recreate_a_missing_dispatch_ledger(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            self.paired.run_paired(cases(1), synthetic_messages(), SyntheticBridge(), out, SEED)
            ledger = out / 'dispatch.jsonl'
            if ledger.exists():
                ledger.unlink()
            bridge = SyntheticBridge()
            with self.assertRaises(EvalError) as error:
                self.paired.run_paired(cases(1), synthetic_messages(), bridge, out, SEED, resume=True)
            self.assertEqual(str(error.exception), 'MISSING_DISPATCH_LEDGER')
            self.assertFalse(ledger.exists())
            self.assertEqual(bridge.calls, [])

    def test_pre_dispatch_infrastructure_error_without_an_intent_is_not_dispatched(self):
        class NoDispatchPolicy:
            paths = []
            def snapshot(self):
                return {'attempts': 0, 'stop_reason': None}
        class FailedBridge(SyntheticBridge):
            dispatch_policy = NoDispatchPolicy()
            def call(self, *args, **kwargs):
                self.fatal_code = 'BRIDGE_AUDIT_UNAVAILABLE'
                raise EvalError(self.fatal_code)
        with tempfile.TemporaryDirectory() as temporary:
            report = self.paired.run_paired(cases(1), synthetic_messages(), FailedBridge(), Path(temporary) / 'run')
            self.assertEqual(report['status_counts']['not_dispatched'], 1)
            self.assertEqual(report['cases_detail'][0]['reason'], 'BRIDGE_AUDIT_UNAVAILABLE')

    def test_recorded_models_are_the_models_the_production_bridge_requests(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script, log = root / 'bridge.py', root / 'requests.jsonl'
            script.write_text(
                FAKE_BRIDGE +
                "open(sys.argv[1],'a',encoding='utf-8').write(json.dumps([r['operation'],r['model']])+'\\n')\n"
                "task=(r.get('payload') or {}).get('task')\n"
                "verdicts={'reply_blind':{'human_choice':'A'},'reply_quality':{'stance':1,'style':3,'assistant_tone':0},"
                "'extract_assertions':{'assertions':[]}}\n"
                "answer({'id':r['id'],'ok':True,'text':json.dumps(verdicts[task]) if task else 'SYNTHETIC CANDIDATE',"
                "'usage':{'total_tokens':2}})\n", encoding='utf-8')
            with patch.dict(os.environ, {'SYNTHETIC_EVAL_KEY': 'synthetic-only'}):
                bridge = eval_common.Bridge([sys.executable, '-B', str(script), str(log)], 'SYNTHETIC_EVAL_KEY', True,
                                            dispatch_policy=eval_common.DispatchPolicy([root / 'bridge-ledger.jsonl']))
                self.paired.run_paired(cases(1), synthetic_messages(), bridge, root / 'run', SEED)
            requested = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
            config = json.loads((root / 'run' / self.paired.CONFIG).read_text(encoding='utf-8'))
            latest = [json.loads(line) for line in (root / 'run' / self.paired.CHECKPOINT).read_text(encoding='utf-8').splitlines()][-1]
            self.assertEqual(latest['status'], 'completed')
            self.assertEqual(config['models'], models())
            self.assertEqual([condition['source']['models'] for condition in latest['conditions'].values()], [config['models']] * 2)
            self.assertEqual(len(requested), 8)
            self.assertEqual({model for operation, model in requested if operation == 'draft'}, {config['models']['generator']})
            self.assertEqual({model for operation, model in requested if operation == 'judge'}, {config['models']['judge']})

    def test_in_place_resume_refuses_a_switched_judge_and_an_old_configuration_without_models(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            self.paired.run_paired(cases(), synthetic_messages(), SyntheticBridge(fail_case='reply-1'), out, SEED)
            config_path, checkpoint = out / self.paired.CONFIG, out / self.paired.CHECKPOINT
            config, original = json.loads(config_path.read_text(encoding='utf-8')), checkpoint.read_bytes()
            bridge = SyntheticBridge()
            with patch.object(eval_common, 'JUDGE', 'gpt-6.1-sol'), self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                self.paired.run_paired(cases(), synthetic_messages(), bridge, out, SEED, resume=True)
            config_path.write_text(json.dumps({key: value for key, value in config.items() if key != 'models'}), encoding='utf-8')
            with self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                self.paired.run_paired(cases(), synthetic_messages(), bridge, out, SEED, resume=True)
            self.assertEqual(bridge.calls, [])
            self.assertEqual(checkpoint.read_bytes(), original)
            config_path.write_text(json.dumps(config), encoding='utf-8')
            self.assertEqual(self.paired.run_paired(cases(), synthetic_messages(), bridge, out, SEED, resume=True)['paired_n'], 2)

    def test_import_refuses_old_results_of_another_judge_or_without_models_before_dispatch(self):
        for fault in ('other_judge', 'no_models', 'legacy_other_judge', 'legacy_no_models'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                old = root / 'old'
                if fault == 'other_judge':
                    with patch.object(eval_common, 'JUDGE', OLD_MODELS['judge']):
                        self.paired.run_paired(cases(), synthetic_messages(), SyntheticBridge(), old, SEED)
                elif fault == 'no_models':
                    self.paired.run_paired(cases(), synthetic_messages(), SyntheticBridge(), old, SEED)
                    rows = [json.loads(line) for line in (old / self.paired.CHECKPOINT).read_text(encoding='utf-8').splitlines()]
                    for row in rows:
                        for condition in row['conditions'].values():
                            condition['source'].pop('models')
                    (old / self.paired.CHECKPOINT).write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
                else:
                    self.legacy(old, cases(), source={'models': OLD_MODELS} if fault == 'legacy_other_judge' else {})
                bridge = SyntheticBridge()
                with self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                    self.paired.run_paired(cases(), synthetic_messages(), bridge, root / 'new', SEED, old)
                self.assertEqual(bridge.calls, [])
                self.assertEqual([path.name for path in (root / 'new').iterdir()], [self.paired.LOCK_NAME])


if __name__ == '__main__':
    unittest.main()
