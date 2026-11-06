"""Synthetic context ablation; no real source, endpoint, credentials or Cargo."""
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
from eval_common import EvalError, StopEgress, message_timestamp, models, project_case, safe_history, source_map
from test_support import module, synthetic_messages
from test_paired_reply import OLD_MODELS, SEED, SyntheticBridge, complete


def context_cases(count=3):
    rows = synthetic_messages()
    output = []
    for index in range(count):
        anchor = 80 + index
        output.append({'case_id': 'reply-' + str(index + 1), 'contact_id': 'c_a',
            'as_of': message_timestamp(rows[anchor]), 'reference_ids': [rows[anchor]['_source_id']],
            'reference': 'SYNTHETIC REFERENCE', 'context': [
                {'message_ids': [row['_source_id']], 'timestamp': message_timestamp(row),
                 'last_timestamp': message_timestamp(row)} for row in rows[anchor - 12:anchor]]})
    return output


def case_source(case):
    return {key: copy.deepcopy(case[key]) for key in ('case_id', 'contact_id', 'as_of', 'reference_ids')} | {
        'context_ids': [identifier for turn in case['context'] for identifier in turn['message_ids']]}


def cache(directory, items, completed_ids=(), interrupted_ids=()):
    directory.mkdir()
    by_id = {case['case_id']: case for case in items}
    metadata = {'format': 'soul-context-cache-v1', 'experiment': 'EXP-007', 'seed': SEED, 'variant': 'V3', 'models': models(),
        'condition': 'C12', 'source_run': 'E:/Synthetic/EXP007', 'completed_case_ids': list(completed_ids),
        'interrupted_case_ids': list(interrupted_ids), 'case_sources': {
            identifier: case_source(by_id[identifier]) for identifier in (*completed_ids, *interrupted_ids)}}
    (directory / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
    records = []
    for identifier in completed_ids:
        condition = complete('V3')
        condition['source'].update(condition='C12', kind='exp007_complete', source_run=metadata['source_run'])
        records.append({'case_id': identifier, 'contact_id': by_id[identifier]['contact_id'],
                        'as_of': by_id[identifier]['as_of'], 'condition': condition})
    (directory / 'c12-cache.private.jsonl').write_text(''.join(json.dumps(record) + '\n' for record in records), encoding='utf-8')
    return metadata


class ContextBridge(SyntheticBridge):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.generations = []
        self.selections = []
    def select_context(self, case, history, condition):
        self.selections.append((copy.deepcopy(case), condition))
        earliest = min(message['timestamp'] for message in case['context'])
        earlier = next(message for message in history if message['contact_id'] == case['contact_id'] and message['timestamp'] < earliest)
        return {'context': [earlier, *case['context']], 'retrieved_ids': [earlier['message_id']], 'until': case['as_of'] - 1}
    def call(self, operation, case, history, variant='V2', **kwargs):
        self.generations.append((case['case_id'], variant, [message['message_id'] for message in case['context']]))
        return super().call(operation, case, history, variant, **kwargs)


class ContextEvalTests(unittest.TestCase):
    def setUp(self):
        self.context = module('context_eval')
        self.assertIsNotNone(self.context, 'context ablation runner is missing')

    def test_three_conditions_generate_before_judging_and_stop_at_completed_cap(self):
        with tempfile.TemporaryDirectory() as temporary:
            bridge = ContextBridge()
            report = self.context.run_context_eval(context_cases(), synthetic_messages(), bridge,
                Path(temporary) / 'run', max_completed=2, source_revision='synthetic-git')
            self.assertEqual(report['triple_n'], 2)
            self.assertEqual(report['status_counts'], {'completed': 2, 'interrupted_unknown': 0, 'not_dispatched': 1})
            first_id = bridge.calls[0][0]
            calls = [call for call in bridge.calls if call[0] == first_id]
            self.assertEqual([call[2] for call in calls[:3]], ['draft', 'draft', 'draft'])
            self.assertTrue(all(call[1] == 'V3' for call in bridge.calls))
            self.assertEqual([len(item[2]) for item in bridge.generations[:3]], [12, 40, 13])
            encoded = json.dumps(report)
            self.assertNotIn('SYNTHETIC PRIVATE', encoded)
            self.assertNotIn('c_a', encoded)
            self.assertEqual(report['conditions']['C12']['metrics']['tokens']['mean'], 2)
            self.assertEqual(report['conditions']['C40']['failure_attribution_n'], 0)

    def test_completed_c12_cache_is_not_generated_or_judged_and_old_unknown_stays_skipped(self):
        items = context_cases()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cache(root / 'cache', items, ['reply-1'], ['reply-2'])
            original = (root / 'cache' / 'c12-cache.private.jsonl').read_bytes()
            bridge = ContextBridge()
            report = self.context.run_context_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
            self.assertEqual(report['triple_n'], 2)
            self.assertEqual(report['reused_c12'], 1)
            self.assertEqual(report['inherited_interrupted_unknown'], 1)
            self.assertFalse(any(call[0] == 'reply-2' for call in bridge.calls))
            self.assertEqual(sum(call[0] == 'reply-1' and call[2] == 'draft' for call in bridge.calls), 2)
            self.assertEqual(sum(call[0] == 'reply-1' and call[2] == 'reply_quality' for call in bridge.calls), 2)
            self.assertEqual((root / 'cache' / 'c12-cache.private.jsonl').read_bytes(), original)

    def test_cache_case_source_mismatch_is_rejected_before_dispatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            metadata = cache(root / 'cache', context_cases(), ['reply-1'])
            metadata['case_sources']['reply-1']['as_of'] += 1
            (root / 'cache' / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
            bridge = ContextBridge()
            with self.assertRaises(EvalError):
                self.context.run_context_eval(context_cases(), synthetic_messages(), bridge, root / 'run', root / 'cache')
            self.assertEqual(bridge.calls, [])

    def test_cache_of_another_or_unrecorded_model_is_refused_before_dispatch(self):
        for fault in ('metadata_other', 'metadata_missing', 'record_other', 'record_missing'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as temporary:
                root, items = Path(temporary), context_cases()
                metadata = cache(root / 'cache', items, ['reply-1'])
                path = root / 'cache' / 'c12-cache.private.jsonl'
                record = json.loads(path.read_text(encoding='utf-8'))
                holder = metadata if fault.startswith('metadata') else record['condition']['source']
                if fault.endswith('other'):
                    holder['models'] = OLD_MODELS
                else:
                    holder.pop('models')
                (root / 'cache' / 'c12-cache.metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
                path.write_text(json.dumps(record) + '\n', encoding='utf-8')
                bridge = ContextBridge()
                with self.assertRaisesRegex(EvalError, '^CACHE_MODEL_MISMATCH$'):
                    self.context.run_context_eval(items, synthetic_messages(), bridge, root / 'run', root / 'cache')
                self.assertEqual(bridge.calls, [])
                self.assertEqual([path.name for path in (root / 'run').iterdir()], [self.context.LOCK_NAME])

    def test_in_place_resume_refuses_a_switched_judge_and_an_old_configuration_without_models(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            self.context.run_context_eval(context_cases(), synthetic_messages(), ContextBridge(), out, max_completed=1)
            config_path, checkpoint = out / self.context.CONFIG, out / self.context.CHECKPOINT
            config, original = json.loads(config_path.read_text(encoding='utf-8')), checkpoint.read_bytes()
            completed = [row for row in map(json.loads, original.decode('utf-8').splitlines()) if row['status'] == 'completed'][-1]
            self.assertEqual(config['models'], models())
            self.assertEqual([condition['source']['models'] for condition in completed['conditions'].values()], [models()] * 3)
            bridge = ContextBridge()
            with patch.object(eval_common, 'JUDGE', 'gpt-6.1-sol'), self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                self.context.run_context_eval(context_cases(), synthetic_messages(), bridge, out, max_completed=1, resume=True)
            config_path.write_text(json.dumps({key: value for key, value in config.items() if key != 'models'}), encoding='utf-8')
            with self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                self.context.run_context_eval(context_cases(), synthetic_messages(), bridge, out, max_completed=1, resume=True)
            self.assertEqual(bridge.calls, [])
            self.assertEqual(checkpoint.read_bytes(), original)
            config_path.write_text(json.dumps(config), encoding='utf-8')
            rows = [json.loads(line) for line in original.decode('utf-8').splitlines()]
            rows[len(rows) - 1 - rows[::-1].index(completed)]['conditions']['C12+R']['source']['models'] = OLD_MODELS
            relabelled = ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows).encode('utf-8')
            checkpoint.write_bytes(relabelled)
            with self.assertRaisesRegex(EvalError, '^RESUME_MODEL_MISMATCH$'):
                self.context.run_context_eval(context_cases(), synthetic_messages(), bridge, out, max_completed=1, resume=True)
            self.assertEqual((bridge.calls, checkpoint.read_bytes()), ([], relabelled))
            checkpoint.write_bytes(original)
            self.assertEqual(self.context.run_context_eval(context_cases(), synthetic_messages(), bridge, out, max_completed=1,
                                                          resume=True)['triple_n'], 1)

    def test_c40_uses_whole_turn_boundaries_and_excludes_same_second(self):
        rows = synthetic_messages()
        # A same-speaker turn crosses the cutoff; its earlier half must not be
        # resurrected by merging an already-truncated history.
        rows[79]['sender_id'] = rows[80]['sender_id']
        rows[79]['sender_scope'] = rows[80]['sender_scope']
        items = context_cases(1)
        selected = self.context.select_c40(items[0], rows)
        ids = [message['message_id'] for message in selected['context']]
        self.assertNotIn(rows[79]['_source_id'], ids)
        self.assertNotIn(rows[80]['_source_id'], ids)
        self.assertEqual(len(ids), 40)

    def test_c40_last_twelve_turns_keep_the_original_c12_message_ids(self):
        item = context_cases(1)[0]
        selected = self.context.select_c40(item, synthetic_messages())
        self.assertEqual([message['message_id'] for message in selected['context']][-12:], case_source(item)['context_ids'])

    def test_retrieval_future_wrong_contact_and_gold_are_refused_before_egress(self):
        class NoDispatchPolicy:
            paths = []
            def snapshot(self):
                return {'attempts': 0, 'stop_reason': None}
        for fault in ('future', 'contact', 'gold'):
            class InvalidSelection(ContextBridge):
                def select_context(self, case, history, condition):
                    selected = super().select_context(case, history, condition)
                    selected['context'][0] = copy.deepcopy(selected['context'][0])
                    if fault == 'future':
                        selected['context'][0]['timestamp'] = case['as_of']
                    elif fault == 'contact':
                        selected['context'][0]['contact_id'] = 'c_other'
                    else:
                        selected['context'][0]['message_id'] = context_cases(1)[0]['reference_ids'][0]
                    selected['retrieved_ids'] = [selected['context'][0]['message_id']]
                    return selected
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as temporary:
                bridge = InvalidSelection()
                bridge.dispatch_policy = NoDispatchPolicy()
                report = self.context.run_context_eval(context_cases(1), synthetic_messages(), bridge, Path(temporary) / 'run')
                self.assertEqual(report['triple_n'], 0)
                self.assertEqual(bridge.calls, [])
                self.assertEqual(report['status_counts']['not_dispatched'], 1)
                self.assertEqual(report['cases_detail'][0]['reason'], 'INVALID_CONTEXT_SELECTION')

    def test_retrieved_body_is_not_copied_into_checkpoint_selection_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.context.run_context_eval(context_cases(1), synthetic_messages(), ContextBridge(), root / 'run')
            records = [json.loads(line) for line in (root / 'run' / 'reply-context.private.jsonl').read_text(encoding='utf-8').splitlines()]
            latest = records[-1]
            selection = latest['conditions']['C12+R']['selection']
            self.assertEqual(set(selection), {'context_ids', 'retrieved_ids', 'until'})
            self.assertTrue(selection['retrieved_ids'])
            self.assertNotIn('"text":', json.dumps(selection))
            self.assertNotIn('"text":', json.dumps(latest['case_source']))

    def test_resume_preserves_order_and_appends_while_skipping_finished_and_unknown(self):
        items = context_cases()
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            order = list(items)
            random.Random(SEED).shuffle(order)
            first = ContextBridge(fail_case=order[0]['case_id'])
            self.context.run_context_eval(items, synthetic_messages(), first, out, max_completed=1, source_revision='git')
            checkpoint = out / 'reply-context.private.jsonl'
            original = checkpoint.read_bytes()
            second = ContextBridge()
            report = self.context.run_context_eval(list(reversed(items)), synthetic_messages(), second, out,
                max_completed=1, resume=True, source_revision='git')
            self.assertEqual(second.calls, [])
            self.assertEqual(report['triple_n'], 1)
            self.assertTrue(checkpoint.read_bytes().startswith(original))
            self.assertTrue((out / 'reply-context.report-0002.json').exists())
            config = json.loads((out / 'reply-context.config.json').read_text(encoding='utf-8'))
            self.assertEqual(config['case_order'], [item['case_id'] for item in order])

    def test_resume_cannot_clear_a_persisted_policy_stop(self):
        class StoppedPolicy:
            paths = []
            def snapshot(self):
                return {'attempts': 0, 'stop_reason': 'CONSECUTIVE_TRANSPORT_FAILURES'}
            def before_case(self):
                raise StopEgress('CONSECUTIVE_TRANSPORT_FAILURES')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for resume in (False, True):
                bridge = ContextBridge()
                bridge.dispatch_policy = StoppedPolicy()
                report = self.context.run_context_eval(context_cases(), synthetic_messages(), bridge, root / 'run', resume=resume)
                self.assertEqual(bridge.calls, [])
                self.assertEqual(report['status_counts']['not_dispatched'], 3)
                self.assertEqual(report['stop_reason'], 'CONSECUTIVE_TRANSPORT_FAILURES')

    def test_policy_before_case_runs_once_per_new_case(self):
        class CasePolicy:
            paths = []
            calls = 0
            def snapshot(self):
                return {'attempts': 0, 'stop_reason': None}
            def before_case(self):
                self.calls += 1
        with tempfile.TemporaryDirectory() as temporary:
            bridge = ContextBridge()
            bridge.dispatch_policy = CasePolicy()
            self.context.run_context_eval(context_cases(), synthetic_messages(), bridge, Path(temporary) / 'run')
            self.assertEqual(bridge.dispatch_policy.calls, 3)

    def test_paired_ratio_difference_uses_sum_counts_for_both_comparisons(self):
        records = []
        for index, item in enumerate(context_cases(2)):
            conditions = {}
            for condition, counts in {'C12': ((1, 1), (0, 9)), 'C40': ((0, 1), (1, 1)), 'C12+R': ((0, 1), (1, 1))}.items():
                value = complete('V3', *counts[index])
                value['source']['condition'] = condition
                conditions[condition] = value
            records.append({'case_id': item['case_id'], 'contact_id': item['contact_id'], 'seed': SEED,
                            'status': 'completed', 'conditions': conditions})
        report = self.context.context_report(records)
        for comparison in ('C40-C12', 'C12+R-C12'):
            metric = report['paired_differences'][comparison]['fabricated_assertion_rate']
            self.assertAlmostEqual(metric['mean'], .4)
            self.assertEqual(metric['ci95'], [-1.0, 1.0])

    def test_cli_starts_fresh_context_budget_and_explicit_resume_reuses_the_same_ledger(self):
        run = module('run')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sets = root / 'sets'
            sets.mkdir()
            rows, items = synthetic_messages(), context_cases(1)
            (sets / 'replay.jsonl').write_text(json.dumps(items[0]) + '\n', encoding='utf-8')
            (sets / 'source-map.jsonl').write_text(''.join(json.dumps(item) + '\n' for item in source_map(rows)), encoding='utf-8')
            history = root / 'synthetic.jsonl'
            history.write_text(json.dumps({'format': 'soul-import-v1', 'version': 1}) + '\n' +
                ''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
            cache(root / 'cache', items, ['reply-1'])
            supplied, bridges = [], []
            def factory(*args, **kwargs):
                bridge = ContextBridge()
                bridge.dispatch_policy = kwargs['dispatch_policy']
                supplied.append(kwargs['dispatch_policy'])
                bridges.append(bridge)
                return bridge
            arguments = ['--track', 'reply', '--sets', str(sets), '--history', str(history),
                '--out', str(root / 'run'), '--bridge-command', '["synthetic-only"]', '--approved-egress',
                '--context-eval', '--c12-cache', str(root / 'cache'), '--max-completed', '1']
            with patch.object(run, 'Bridge', side_effect=factory), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                try:
                    first = run.main(arguments)
                    second = run.main([*arguments, '--resume'])
                except SystemExit as error:
                    first, second = error.code, error.code
            self.assertEqual((first, second), (0, 0))
            self.assertEqual(supplied[0].paths, [root / 'run' / 'dispatch.jsonl'])
            self.assertEqual(supplied[0].token_limit, 3000000)
            self.assertEqual(bridges[1].calls, [])

    def test_resume_refuses_a_missing_dispatch_ledger_without_recreating_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            self.context.run_context_eval(context_cases(1), synthetic_messages(), ContextBridge(), out)
            ledger = out / 'dispatch.jsonl'
            if ledger.exists():
                ledger.unlink()
            bridge = ContextBridge()
            with self.assertRaises(EvalError) as error:
                self.context.run_context_eval(context_cases(1), synthetic_messages(), bridge, out, resume=True)
            self.assertEqual(str(error.exception), 'MISSING_DISPATCH_LEDGER')
            self.assertFalse(ledger.exists())
            self.assertEqual(bridge.calls, [])

    def test_all_condition_judges_use_the_same_original_c12_context(self):
        class JudgeInputBridge(ContextBridge):
            def __init__(self):
                super().__init__()
                self.judge_context_ids = []
            def judge(self, task, data, case, history, rubric, variant='V2'):
                self.judge_context_ids.append([message['message_id'] for message in case['context']])
                return super().judge(task, data, case, history, rubric, variant)
        with tempfile.TemporaryDirectory() as temporary:
            bridge = JudgeInputBridge()
            item = context_cases(1)[0]
            self.context.run_context_eval([item], synthetic_messages(), bridge, Path(temporary) / 'run')
            expected = case_source(item)['context_ids']
            self.assertEqual(len(bridge.judge_context_ids), 9)
            self.assertTrue(all(ids == expected for ids in bridge.judge_context_ids))


if __name__ == '__main__':
    unittest.main()
