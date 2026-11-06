"""EXP-009 uses only synthetic sources and a local in-process bridge."""
from contextlib import redirect_stderr, redirect_stdout
import copy
import io
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import eval_common
from eval_common import EvalError, StopEgress, models, source_map
from paired_reply import case_identity
from test_context_eval import context_cases
from test_paired_reply import OLD_MODELS, SEED, SyntheticBridge, complete
from test_support import module, synthetic_messages


def speaker_cache(directory, items, selected_ids, expected_count=None):
    directory.mkdir()
    indexed = {case['case_id']: case for case in items}
    metadata = {'format': 'soul-speaker-cache-v1', 'experiment': 'EXP-008', 'seed': SEED, 'variant': 'V3', 'models': models(),
        'condition': 'C12', 'source_run': 'E:/Synthetic/EXP008', 'completed_case_ids': list(selected_ids),
        'expected_count': len(selected_ids) if expected_count is None else expected_count,
        'case_sources': {identifier: case_identity(indexed[identifier]) for identifier in selected_ids}}
    (directory / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
    records = []
    for identifier in selected_ids:
        condition = complete('V3')
        previous = copy.deepcopy(condition['source'])
        condition['source'].update(condition='C12', kind='exp008_complete', source_run=metadata['source_run'], previous_source=previous)
        records.append({'case_id': identifier, 'contact_id': indexed[identifier]['contact_id'],
            'as_of': indexed[identifier]['as_of'], 'condition': condition})
    (directory / 'c12-cache.private.jsonl').write_text(''.join(json.dumps(record) + '\n' for record in records), encoding='utf-8')
    return metadata, records


class SpeakerBridge(SyntheticBridge):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.requests = []
        self.judge_cases = []
    def call(self, operation, case, history, variant='V2', **kwargs):
        self.requests.append({'operation': operation, 'case': copy.deepcopy(case), 'history': copy.deepcopy(history),
                              'variant': variant, 'kwargs': copy.deepcopy(kwargs)})
        return super().call(operation, case, history, variant, **kwargs)
    def judge(self, task, data, case, history, rubric, variant='V2'):
        self.judge_cases.append(copy.deepcopy(case))
        return super().judge(task, data, case, history, rubric, variant)


class SpeakerEvalTests(unittest.TestCase):
    def setUp(self):
        self.speaker = module('speaker_eval')
        self.assertIsNotNone(self.speaker, 'speaker-only ablation runner is missing')

    def test_only_cached_subset_runs_in_original_full_seed_order_without_baseline_calls(self):
        items = context_cases(6)
        selected = ['reply-1', 'reply-3', 'reply-5']
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            speaker_cache(root / 'cache', items, selected)
            original = (root / 'cache' / 'c12-cache.private.jsonl').read_bytes()
            bridge = SpeakerBridge()
            report = self.speaker.run_speaker_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
            expected = list(items)
            random.Random(SEED).shuffle(expected)
            self.assertEqual([call[0] for call in bridge.calls if call[2] == 'draft'],
                             [case['case_id'] for case in expected if case['case_id'] in selected])
            self.assertEqual(report['cases'], 3)
            self.assertEqual(report['source_case_count'], 6)
            self.assertEqual(report['paired_n'], 3)
            self.assertEqual(report['reused_c12'], 3)
            self.assertEqual(report['reused_c12_in_completed_pairs'], 3)
            self.assertEqual(len(bridge.calls), 12)
            self.assertEqual((root / 'cache' / 'c12-cache.private.jsonl').read_bytes(), original)
            self.assertTrue(all(call[0] in selected and call[1] == 'V3' for call in bridge.calls))

    def test_speaker_map_is_the_only_generation_change_and_judges_keep_original_c12(self):
        rows, items = synthetic_messages(), context_cases(1)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            speaker_cache(root / 'cache', items, ['reply-1'])
            bridge = SpeakerBridge()
            self.speaker.run_speaker_eval(items, rows, bridge, root / 'run', root / 'cache')
            request = bridge.requests[0]
            run = module('run')
            history = run.safe_history(rows, items[0])
            base = run.generation_case(items[0], history)
            self.assertEqual(request['case'], base)
            self.assertEqual(request['history'], history)
            self.assertEqual(set(request['kwargs']), {'payload'})
            payload = request['kwargs']['payload']
            self.assertEqual(set(payload), {'speaker_ids'})
            ids = [message['message_id'] for message in base['context']]
            self.assertEqual(payload['speaker_ids'], {identifier: 'speaker_a' if index % 2 == 0 else 'speaker_b'
                                                     for index, identifier in enumerate(ids)})
            self.assertTrue(all(case == base for case in bridge.judge_cases))
            self.assertNotIn('SYNTHETIC REFERENCE', json.dumps(request))
            self.assertNotIn('speaker_ids', json.dumps(bridge.judge_cases))

    def test_future_speaker_and_global_speaker_aliases_cannot_change_context_aliases(self):
        rows, item = synthetic_messages(), context_cases(1)[0]
        first = self.speaker.speaker_ids(item, rows)
        changed = copy.deepcopy(rows)
        for row in changed:
            row['_speaker_id'] = 's_different_future_global_index'
            if module('eval_common').message_timestamp(row) >= item['as_of']:
                row['sender_id'] = 'FUTURE_RAW_SENDER'
        self.assertEqual(self.speaker.speaker_ids(item, changed), first)
        encoded = json.dumps(first)
        self.assertNotIn('FUTURE_RAW_SENDER', encoded)
        self.assertNotIn('owner', encoded)
        self.assertNotIn('peer', encoded)

    def test_bad_cache_metadata_metrics_and_missing_sender_are_rejected_before_all_dispatch(self):
        for fault in ('seed', 'as_of', 'metrics', 'duplicate', 'sender'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                items, rows = context_cases(2), synthetic_messages()
                metadata, records = speaker_cache(root / 'cache', items, ['reply-1', 'reply-2'])
                if fault == 'seed':
                    metadata['seed'] = 7
                elif fault == 'as_of':
                    metadata['case_sources']['reply-2']['as_of'] += 1
                elif fault == 'metrics':
                    records[1]['condition']['metrics'].pop('stance')
                elif fault == 'duplicate':
                    records.append(copy.deepcopy(records[0]))
                else:
                    missing_id = metadata['case_sources']['reply-2']['context_ids'][-1]
                    rows = [row for row in rows if row['_source_id'] != missing_id]
                (root / 'cache' / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
                (root / 'cache' / 'c12-cache.private.jsonl').write_text(''.join(json.dumps(record) + '\n' for record in records), encoding='utf-8')
                bridge = SpeakerBridge()
                with self.assertRaises(EvalError):
                    self.speaker.run_speaker_eval(items, rows, bridge, root / 'run', root / 'cache')
                self.assertEqual(bridge.calls, [])

    def test_cache_of_another_or_unrecorded_model_is_refused_before_dispatch(self):
        for fault in ('metadata_other', 'metadata_missing', 'record_other', 'record_missing', 'previous_other', 'previous_missing'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as temporary:
                root, items = Path(temporary), context_cases(2)
                metadata, records = speaker_cache(root / 'cache', items, ['reply-1', 'reply-2'])
                source = records[1]['condition']['source']
                holder = {'metadata': metadata, 'record': source, 'previous': source['previous_source']}[fault.split('_')[0]]
                if fault.endswith('other'):
                    holder['models'] = OLD_MODELS
                else:
                    holder.pop('models')
                (root / 'cache' / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
                (root / 'cache' / 'c12-cache.private.jsonl').write_text(''.join(json.dumps(record) + '\n' for record in records), encoding='utf-8')
                bridge = SpeakerBridge()
                with self.assertRaisesRegex(EvalError, '^CACHE_MODEL_MISMATCH$'):
                    self.speaker.run_speaker_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
                self.assertEqual(bridge.calls, [])
                self.assertEqual([path.name for path in (root / 'run').iterdir()], [self.speaker.LOCK_NAME])

    def test_in_place_resume_refuses_a_switched_judge_and_an_old_configuration_without_models(self):
        items = context_cases(2)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            speaker_cache(root / 'cache', items, ['reply-1', 'reply-2'])
            self.speaker.run_speaker_eval(items, synthetic_messages(), SpeakerBridge(), root / 'run', root / 'cache')
            config_path, checkpoint = root / 'run' / self.speaker.CONFIG, root / 'run' / self.speaker.CHECKPOINT
            config, original = json.loads(config_path.read_text(encoding='utf-8')), checkpoint.read_bytes()
            latest = [json.loads(line) for line in original.decode('utf-8').splitlines()][-1]
            self.assertEqual(config['models'], models())
            self.assertEqual(latest['conditions']['C12+speaker']['source']['models'], models())
            bridge = SpeakerBridge()
            with patch.object(eval_common, 'JUDGE', 'gpt-6.1-sol'), self.assertRaisesRegex(EvalError, '^CACHE_MODEL_MISMATCH$'):
                self.speaker.run_speaker_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache', resume=True)
            config_path.write_text(json.dumps({key: value for key, value in config.items() if key != 'models'}), encoding='utf-8')
            with self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                self.speaker.run_speaker_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache', resume=True)
            self.assertEqual(bridge.calls, [])
            self.assertEqual(checkpoint.read_bytes(), original)
            config_path.write_text(json.dumps(config), encoding='utf-8')
            rows = [json.loads(line) for line in original.decode('utf-8').splitlines()]
            rows[-1]['conditions']['C12+speaker']['source']['models'] = OLD_MODELS
            relabelled = ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows).encode('utf-8')
            checkpoint.write_bytes(relabelled)
            with self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                self.speaker.run_speaker_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache', resume=True)
            self.assertEqual((bridge.calls, checkpoint.read_bytes()), ([], relabelled))

    def test_transport_failure_is_unknown_no_retry_and_single_sided_cache_is_not_an_effect(self):
        items = context_cases(3)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            speaker_cache(root / 'cache', items, [case['case_id'] for case in items])
            bridge = SpeakerBridge(fail_case='reply-1')
            report = self.speaker.run_speaker_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
            self.assertEqual(report['paired_n'], 2)
            self.assertEqual(report['status_counts']['interrupted_unknown'], 1)
            self.assertEqual(sum(call[0] == 'reply-1' for call in bridge.calls), 1)
            self.assertEqual(report['conditions']['C12']['cases'], 2)
            self.assertEqual(report['reused_c12'], 3)
            self.assertEqual(report['reused_c12_in_completed_pairs'], 2)

    def test_budget_stop_keeps_pending_cases_and_same_dir_resume_cannot_clear_stop(self):
        class StoppedPolicy:
            paths = []
            def snapshot(self):
                return {'attempts': 0, 'stop_reason': 'TOKEN_LIMIT'}
            def before_case(self):
                raise StopEgress('TOKEN_LIMIT')
        items = context_cases(2)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            speaker_cache(root / 'cache', items, ['reply-1', 'reply-2'])
            for resume in (False, True):
                bridge = SpeakerBridge()
                bridge.dispatch_policy = StoppedPolicy()
                report = self.speaker.run_speaker_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache', resume=resume)
                self.assertEqual(bridge.calls, [])
                self.assertEqual(report['status_counts']['not_dispatched'], 2)
                self.assertEqual(report['stop_reason'], 'TOKEN_LIMIT')

    def test_resume_appends_without_redoing_completed_or_unknown_and_rejects_missing_ledger(self):
        items = context_cases(3)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            speaker_cache(root / 'cache', items, ['reply-1', 'reply-2', 'reply-3'])
            self.speaker.run_speaker_eval(items, synthetic_messages(), SpeakerBridge(fail_case='reply-1'), root / 'run', root / 'cache')
            checkpoint = root / 'run' / 'reply-speaker.private.jsonl'
            original = checkpoint.read_bytes()
            bridge = SpeakerBridge()
            report = self.speaker.run_speaker_eval(list(reversed(items)), synthetic_messages(), bridge, root / 'run', root / 'cache', resume=True)
            self.assertEqual(bridge.calls, [])
            self.assertEqual(report['paired_n'], 2)
            self.assertTrue(checkpoint.read_bytes().startswith(original))
            self.assertTrue((root / 'run' / 'reply-speaker.report-0002.json').exists())
            (root / 'run' / 'dispatch.jsonl').unlink()
            with self.assertRaises(EvalError):
                self.speaker.run_speaker_eval(items, synthetic_messages(), SpeakerBridge(), root / 'run', root / 'cache', resume=True)

    def test_report_uses_sum_ratio_difference_and_contains_no_body_or_sender(self):
        records = []
        for index, case in enumerate(context_cases(2)):
            conditions = {}
            for name, counts in {'C12': ((1, 1), (0, 9)), 'C12+speaker': ((0, 1), (1, 1))}.items():
                value = complete('V3', *counts[index])
                value['source'].update(condition=name, kind='exp008_complete' if name == 'C12' else 'new')
                conditions[name] = value
            records.append({'case_id': case['case_id'], 'contact_id': case['contact_id'], 'seed': SEED,
                            'status': 'completed', 'conditions': conditions})
        report = self.speaker.speaker_report(records)
        metric = report['paired_differences']['C12+speaker-C12']['fabricated_assertion_rate']
        self.assertAlmostEqual(metric['mean'], .4)
        self.assertEqual(metric['ci95'], [-1.0, 1.0])
        self.assertEqual(report['conditions']['C12']['metrics']['tokens']['mean'], 2)
        self.assertEqual(report['anonymous_contacts'], 1)
        self.assertNotIn('SYNTHETIC PRIVATE', json.dumps(report))
        self.assertNotIn('c_a', json.dumps(report))

    def test_cli_requires_the_exact_40_cache_and_starts_a_fresh_single_ledger(self):
        run = module('run')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sets = root / 'sets'
            sets.mkdir()
            rows, sample = synthetic_messages(), context_cases(1)[0]
            items = [sample | {'case_id': f'reply-{index}'} for index in range(1, 118)]
            (sets / 'replay.jsonl').write_text(''.join(json.dumps(item) + '\n' for item in items), encoding='utf-8')
            (sets / 'source-map.jsonl').write_text(''.join(json.dumps(item) + '\n' for item in source_map(rows)), encoding='utf-8')
            history = root / 'synthetic.jsonl'
            history.write_text(json.dumps({'format': 'soul-import-v1', 'version': 1}) + '\n' +
                ''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
            speaker_cache(root / 'cache', items, [item['case_id'] for item in items[:40]])
            bridges, policies = [], []
            def factory(*args, **kwargs):
                bridge = SpeakerBridge()
                bridge.dispatch_policy = kwargs['dispatch_policy']
                policies.append(kwargs['dispatch_policy'])
                bridges.append(bridge)
                return bridge
            arguments = ['--track', 'reply', '--sets', str(sets), '--history', str(history),
                '--out', str(root / 'run'), '--bridge-command', '["synthetic-only"]', '--approved-egress',
                '--speaker-eval', '--c12-cache', str(root / 'cache')]
            with patch.object(run, 'Bridge', side_effect=factory), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                try:
                    first = run.main(arguments)
                    second = run.main([*arguments, '--resume'])
                except SystemExit as error:
                    first, second = error.code, error.code
            self.assertEqual((first, second), (0, 0))
            self.assertEqual(policies[0].paths, [root / 'run' / 'dispatch.jsonl'])
            self.assertEqual(policies[0].token_limit, 3000000)
            self.assertEqual(sum(call[2] == 'draft' for call in bridges[0].calls), 40)
            self.assertEqual(bridges[1].calls, [])
            report = json.loads((root / 'run' / 'reply-speaker.report.json').read_text(encoding='utf-8'))
            self.assertEqual((report['cases'], report['paired_n'], report['source_case_count']), (40, 40, 117))

    def test_required_count_rejects_a_smaller_cache_before_any_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            items = context_cases(2)
            speaker_cache(root / 'cache', items, ['reply-1', 'reply-2'])
            bridge = SpeakerBridge()
            with self.assertRaises(EvalError):
                self.speaker.run_speaker_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache', expected_count=40)
            self.assertEqual(bridge.calls, [])

    def test_cli_rejects_truncated_40_case_source_even_with_the_complete_40_cache(self):
        run = module('run')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sets = root / 'sets'
            sets.mkdir()
            rows, sample = synthetic_messages(), context_cases(1)[0]
            items = [sample | {'case_id': f'reply-{index}'} for index in range(1, 41)]
            (sets / 'replay.jsonl').write_text(''.join(json.dumps(item) + '\n' for item in items), encoding='utf-8')
            (sets / 'source-map.jsonl').write_text(''.join(json.dumps(item) + '\n' for item in source_map(rows)), encoding='utf-8')
            history = root / 'synthetic.jsonl'
            history.write_text(json.dumps({'format': 'soul-import-v1', 'version': 1}) + '\n' +
                ''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
            speaker_cache(root / 'cache', items, [item['case_id'] for item in items])
            bridge = SpeakerBridge()
            errors = io.StringIO()
            with patch.object(run, 'Bridge', return_value=bridge), redirect_stdout(io.StringIO()), redirect_stderr(errors):
                result = run.main(['--track', 'reply', '--sets', str(sets), '--history', str(history),
                    '--out', str(root / 'run'), '--bridge-command', '["synthetic-only"]', '--approved-egress',
                    '--speaker-eval', '--c12-cache', str(root / 'cache')])
            self.assertEqual(result, 1)
            self.assertEqual(bridge.calls, [])
            self.assertIn('EVAL_FAILED INVALID_SPEAKER_SOURCE_CASE_COUNT', errors.getvalue())


if __name__ == '__main__':
    unittest.main()
