"""M1-1 regressions: synthetic metrics, fresh temp files and loopback only."""
import copy
import http.server
import json
import math
import os
from pathlib import Path
import random
import tempfile
import threading
import unittest
from unittest.mock import patch

from eval_common import Bridge, EvalError
import eval_common
from test_paired_reply import SEED, SyntheticBridge, cases, complete
from test_context_eval import cache, context_cases
from test_speaker_eval import speaker_cache
import run
import paired_reply
import context_eval
import speaker_eval


def records():
    output = []
    for index, (left, right) in enumerate(((0, 1), (0, 1), (1, 0), (1, 1))):
        conditions = {'V2': complete(), 'V3': complete('V3')}
        for name, value in zip(conditions, (left, right)):
            conditions[name]['metrics']['fool_rate'] = value
        output.append({'case_id': f'synthetic-{index}', 'contact_id': 'synthetic-contact',
                       'seed': SEED, 'case_source': {'as_of': 86400 * (index // 2)},
                       'status': 'completed', 'conditions': conditions})
    return output


class MeasurementTests(unittest.TestCase):
    def test_binary_exact_mcnemar_and_newcombe(self):
        report = paired_reply.paired_report(records())
        effect = report['paired_differences']['fool_rate']
        self.assertEqual(effect['mcnemar_exact']['discordant'], 3)
        self.assertAlmostEqual(effect['mcnemar_exact']['p_two_sided'], 1)
        self.assertEqual(effect['mcnemar_exact']['table'], {'00': 0, '01': 2, '10': 1, '11': 1})
        interval = effect['newcombe_ci95']
        self.assertLess(interval[0], .25)
        self.assertGreater(interval[1], .25)
        self.assertEqual(effect['newcombe_method'], 'approximate paired Wilson score interval, Newcombe method 10, no continuity correction')

    def test_exact_small_tail_and_boundary_interval(self):
        from measurement import paired_binary
        result = paired_binary([(0, 1)] * 10)
        self.assertEqual(result['mcnemar_exact']['p_two_sided'], 2 / 1024)
        self.assertLess(result['newcombe_ci95'][0], 1)
        self.assertEqual(result['newcombe_ci95'][1], 1)
        equal = paired_binary([(1, 1)] * 5)
        self.assertLess(equal['newcombe_ci95'][0], 0)
        self.assertGreater(equal['newcombe_ci95'][1], 0)
        self.assertEqual(equal['mcnemar_exact']['p_two_sided'], 1)
        self.assertIsNone(paired_binary([])['newcombe_ci95'])

    def test_case_report_allowlists_metrics_and_derives_legacy_ai_position(self):
        rows = records()
        rows[0]['conditions']['V2']['metrics']['private_text'] = 'BODY-SENTINEL'
        rows[0]['conditions']['V3']['details']['ai_side'] = 'A'
        report = paired_reply.paired_report(rows)
        detail = report['cases_detail'][0]['conditions']
        self.assertEqual(detail['V2']['metrics']['fool_rate'], 0)
        expected = random.Random(str(SEED) + ':' + rows[0]['case_id']).choice(('A', 'B'))
        self.assertEqual(detail['V2']['ai_side'], expected)
        self.assertEqual(detail['V2']['ai_side_source'], 'seed_derived_legacy')
        self.assertEqual(detail['V3']['ai_side'], 'A')
        self.assertEqual(detail['V3']['ai_side_source'], 'recorded')
        self.assertNotIn('BODY-SENTINEL', json.dumps(report))
        self.assertNotIn('SYNTHETIC PRIVATE', json.dumps(report))
        self.assertEqual(report['failure_attribution_scope'], '裁判的猜测')

    def test_partial_conditions_keep_missing_missing(self):
        row = records()[0]
        row['status'] = 'interrupted_unknown'
        row['conditions']['V3'] = {'status': 'generated', 'metrics': {}, 'details': {'candidate': 'BODY'}}
        report = paired_reply.paired_report([row])
        detail = report['cases_detail'][0]['conditions']
        self.assertEqual(detail['V2']['metrics']['stance'], 1)
        self.assertEqual(detail['V2']['status'], 'ok')
        self.assertEqual(detail['V3']['status'], 'generated')
        self.assertIsNone(detail['V3']['metrics']['stance'])
        self.assertIsNone(detail['V3']['ai_side'])
        self.assertEqual(report['paired_n'], 0)

    def test_partial_checkpoint_resume_does_not_publish_unknown_condition_status_bodies(self):
        from test_context_eval import ContextBridge
        from test_speaker_eval import SpeakerBridge
        from test_support import synthetic_messages
        for mode in ('paired', 'context', 'speaker'):
            for bad_status in ({'text': 'PRIVATE BODY SENTINEL'}, ['PRIVATE BODY SENTINEL'], 'PRIVATE BODY SENTINEL'):
                with self.subTest(mode=mode, status=bad_status), tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    items = cases(1) if mode == 'paired' else context_cases(1)
                    if mode == 'paired':
                        invoke, filename, condition_name = paired_reply.run_paired, paired_reply.CHECKPOINT, 'V2'
                        failed, resumed, options = SyntheticBridge(fail_case=items[0]['case_id']), SyntheticBridge(), {}
                    elif mode == 'context':
                        invoke, filename, condition_name = context_eval.run_context_eval, context_eval.CHECKPOINT, 'C12'
                        failed, resumed, options = ContextBridge(fail_case=items[0]['case_id']), ContextBridge(), {}
                    else:
                        speaker_cache(root / 'cache', items, [items[0]['case_id']])
                        invoke, filename, condition_name = speaker_eval.run_speaker_eval, speaker_eval.CHECKPOINT, 'C12+speaker'
                        failed, resumed = SpeakerBridge(fail_case=items[0]['case_id']), SpeakerBridge()
                        options = {'cache_dir': root / 'cache'}
                    first = invoke(items, synthetic_messages(), failed, root / 'run', **options)
                    self.assertEqual(first['status_counts']['interrupted_unknown'], 1)
                    self.assertEqual(first['cases_detail'][0]['conditions'][condition_name]['status'], 'generating')
                    checkpoint = root / 'run' / filename
                    saved = [json.loads(line) for line in checkpoint.read_text(encoding='utf-8').splitlines()]
                    saved[-1]['conditions'][condition_name]['status'] = bad_status
                    checkpoint.write_text(''.join(json.dumps(row) + '\n' for row in saved), encoding='utf-8')
                    report = invoke(items, synthetic_messages(), resumed, root / 'run', resume=True, **options)
                    self.assertEqual(resumed.calls, [])
                    self.assertEqual(report['status_counts']['interrupted_unknown'], 1)
                    self.assertIsNone(report['cases_detail'][0]['conditions'][condition_name]['status'])
                    self.assertNotIn('PRIVATE BODY SENTINEL', json.dumps(report))
                    public = root / 'run' / report['report_file']
                    self.assertNotIn('PRIVATE BODY SENTINEL', public.read_text(encoding='utf-8'))

    def test_context_and_speaker_reports_share_projection_and_binary_stats(self):
        for module, names in ((context_eval, context_eval.CONDITIONS), (speaker_eval, speaker_eval.CONDITIONS)):
            row = records()[0]
            row['conditions'] = {name: complete('V3') for name in names}
            for name, condition in row['conditions'].items():
                condition['source']['condition'] = name
            report = module.context_report([row]) if module is context_eval else module.speaker_report([row])
            self.assertEqual(set(report['cases_detail'][0]['conditions']), set(names))
            effect = next(iter(report['paired_differences'].values()))['stance']
            self.assertIn('newcombe_ci95', effect)
            self.assertIn('as_of_block_sensitivity', effect)

    def test_time_blocks_preserve_pairs_and_warn_when_degenerate(self):
        effect = paired_reply.paired_report(records())['paired_differences']['stance']
        block = effect['as_of_block_sensitivity']
        self.assertEqual(block['blocks'], 2)
        self.assertEqual(block['included_n'], 4)
        self.assertEqual(block['block_seconds'], 86400)
        self.assertEqual(block['bootstrap_unit'], 'UTC_day_of_as_of')
        self.assertEqual(block['ci_status'], 'degenerate')
        self.assertFalse(block['supports_directional_conclusion'])
        self.assertEqual(run.bootstrap_ci([1, 1])['ci_status'], 'degenerate')
        self.assertFalse(run.bootstrap_ci([1, 1])['supports_directional_conclusion'])

    def test_missing_timestamp_is_not_filled_with_zero(self):
        rows = records()
        rows[0]['case_source'].pop('as_of')
        block = paired_reply.paired_report(rows)['paired_differences']['stance']['as_of_block_sensitivity']
        self.assertEqual(block['missing_as_of_n'], 1)
        self.assertEqual(block['included_n'], 3)

    def test_blind_options_are_always_A_then_B_and_legacy_rubric_unchanged(self):
        observed = []
        class Judge(SyntheticBridge):
            def judge(self, task, data, case, history, rubric, **kwargs):
                observed.append((task, copy.deepcopy(data), rubric))
                return super().judge(task, data, case, history, rubric, **kwargs)
        case = cases(1)[0]
        for index in range(30):
            case['case_id'] = f'synthetic-{index}'
            _, details = run.evaluate_reply({'text': 'SYNTHETIC CANDIDATE'}, case, case | {'context': []}, [], Judge(), SEED)
            blind = observed[-3]
            self.assertEqual(list(blind[1]['options']), ['A', 'B'])
            self.assertEqual(blind[2], 'A/B中一条为本人真实回复，一条为代写。根据上下文选更像真人本人原话的一条。返回JSON {human_choice:"A"|"B"}。')
            self.assertIn(details['ai_side'], ('A', 'B'))

    def test_v2_is_explicit_and_rejects_legacy_cache_before_dispatch(self):
        for module in (context_eval, speaker_eval):
            with tempfile.TemporaryDirectory() as temporary:
                root, items, bridge = Path(temporary), context_cases(2), SyntheticBridge()
                if module is context_eval:
                    cache(root / 'cache', items, ['reply-1'])
                    invoke = module.run_context_eval
                else:
                    speaker_cache(root / 'cache', items, ['reply-1'])
                    invoke = module.run_speaker_eval
                with self.assertRaisesRegex(EvalError, 'RUBRIC'):
                    invoke(items, [], bridge, root / 'run', root / 'cache', rubric_version='v2')
                self.assertEqual(bridge.calls, [])

    def test_v2_run_resume_cannot_mix_rubrics(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            bridge = SyntheticBridge()
            report = paired_reply.run_paired(cases(1), [], bridge, out, rubric_version='v2')
            self.assertEqual(report['rubric_version'], 'v2')
            with self.assertRaisesRegex(EvalError, 'RUBRIC|CONFIGURATION'):
                paired_reply.run_paired(cases(1), [], SyntheticBridge(), out, resume=True)

    def test_rubric_v2_changes_quality_prompt_only_when_selected(self):
        observed = []
        class Judge(SyntheticBridge):
            def judge(self, task, data, case, history, rubric, **kwargs):
                observed.append((task, rubric))
                return super().judge(task, data, case, history, rubric, **kwargs)
        case = cases(1)[0]
        run.evaluate_reply({'text': 'SYNTHETIC'}, case, case, [], Judge(), SEED, rubric_version='v2')
        self.assertIn('rubric v2', observed[1][1])
        self.assertIn('语义', observed[1][1])

    def test_swap_symmetry_empty_cohort_and_zero_assertion_denominator(self):
        from measurement import paired_binary
        for pairs in ([(0, 1)] * 6, [(0, 1)] * 2 + [(1, 0)] * 8 + [(1, 1)], [(0, 0)] * 8):
            left = paired_binary(pairs)
            right = paired_binary([(b, a) for a, b in pairs])
            self.assertEqual(left['mcnemar_exact']['p_two_sided'], right['mcnemar_exact']['p_two_sided'])
            self.assertAlmostEqual(left['newcombe_ci95'][0], -right['newcombe_ci95'][1])
            self.assertAlmostEqual(left['newcombe_ci95'][1], -right['newcombe_ci95'][0])
        empty = paired_binary([])
        self.assertIsNone(empty['mcnemar_exact']['p_two_sided'])
        report = paired_reply.paired_report(records())
        zero = report['paired_differences']['fabricated_assertion_rate']
        self.assertIsNone(zero['mean'])
        self.assertIsNone(zero['ci95'])
        self.assertIsNone(zero['as_of_block_sensitivity']['mean'])

    def test_single_day_has_no_sensitivity_interval_and_missing_metrics_are_counted(self):
        from measurement import time_block_sensitivity
        rows = records()
        for row in rows:
            row['case_source']['as_of'] = 86399
        rows[0]['conditions']['V3']['metrics']['tokens'] = None
        result = time_block_sensitivity(rows, ('V2', 'V3'), 'tokens', SEED)
        self.assertEqual(result['blocks'], 1)
        self.assertEqual(result['missing_metric_n'], 1)
        self.assertEqual(result['included_n'], 3)
        self.assertIsNone(result['ci95'])
        self.assertFalse(result['supports_directional_conclusion'])

    def test_old_v1_config_remains_resumable_but_condition_rubric_tamper_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            paired_reply.run_paired(cases(1), [], SyntheticBridge(), out)
            config_path = out / paired_reply.CONFIG
            config = json.loads(config_path.read_text(encoding='utf-8'))
            config.pop('rubric_version')
            config_path.write_text(json.dumps(config), encoding='utf-8')
            self.assertEqual(paired_reply.run_paired(cases(1), [], SyntheticBridge(), out, resume=True)['paired_n'], 1)
            checkpoint = out / paired_reply.CHECKPOINT
            rows = [json.loads(line) for line in checkpoint.read_text(encoding='utf-8').splitlines()]
            rows[-1]['conditions']['V3']['source']['rubric_version'] = 'v2'
            checkpoint.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
            bridge = SyntheticBridge()
            with self.assertRaisesRegex(EvalError, 'RUBRIC'):
                paired_reply.run_paired(cases(1), [], bridge, out, resume=True)
            self.assertEqual(bridge.calls, [])

    def test_v2_context_cache_must_match_both_metadata_and_condition(self):
        for marker in ('metadata', 'condition', 'both'):
            with tempfile.TemporaryDirectory() as temporary:
                root, items = Path(temporary), context_cases(1)
                cache(root / 'cache', items, ['reply-1'])
                meta_path = root / 'cache' / 'c12-cache.metadata.json'
                data_path = root / 'cache' / 'c12-cache.private.jsonl'
                if marker in ('metadata', 'both'):
                    metadata = json.loads(meta_path.read_text(encoding='utf-8'))
                    metadata['rubric_version'] = 'v2'
                    meta_path.write_text(json.dumps(metadata), encoding='utf-8')
                if marker in ('condition', 'both'):
                    row = json.loads(data_path.read_text(encoding='utf-8'))
                    row['condition']['source']['rubric_version'] = 'v2'
                    data_path.write_text(json.dumps(row) + '\n', encoding='utf-8')
                bridge = SyntheticBridge()
                if marker != 'both':
                    with self.assertRaisesRegex(EvalError, 'RUBRIC'):
                        context_eval.run_context_eval(items, [], bridge, root / 'run', root / 'cache', rubric_version='v2')
                    self.assertEqual(bridge.calls, [])
                else:
                    from test_context_eval import ContextBridge
                    from test_support import synthetic_messages
                    report = context_eval.run_context_eval(items, synthetic_messages(), ContextBridge(), root / 'run', root / 'cache', rubric_version='v2')
                    self.assertEqual(report['triple_n'], 1)
                    self.assertEqual(report['rubric_version'], 'v2')

    def test_cached_judgement_version_cannot_disagree_with_its_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root, items = Path(temporary), context_cases(1)
            cache(root / 'cache', items, ['reply-1'])
            path = root / 'cache' / 'c12-cache.private.jsonl'
            row = json.loads(path.read_text(encoding='utf-8'))
            row['condition']['details']['rubric_version'] = 'v2'
            path.write_text(json.dumps(row) + '\n', encoding='utf-8')
            bridge = SyntheticBridge()
            with self.assertRaisesRegex(EvalError, 'RUBRIC'):
                context_eval.run_context_eval(items, [], bridge, root / 'run', root / 'cache')
            self.assertEqual(bridge.calls, [])


class MeasurementWireTests(unittest.TestCase):
    def test_default_rubric_requests_match_legacy_through_production_rust_loopback(self):
        """Compare full HTTP JSON bodies, including both legacy rubric literals.

        The baseline is the previous explicit three judge calls on synthetic
        strings. A and B positions both traverse the production Rust bridge.
        """
        bridge_exe = Path(__file__).resolve().parents[2] / 'target/debug/examples/soul_eval_bridge.exe'
        self.assertTrue(bridge_exe.is_file(), 'author must build the production bridge before this test')
        observed = []
        answers = [{'human_choice': 'A'}, {'stance': 1, 'style': 3, 'assistant_tone': 0}, {'assertions': []}]
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                observed.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                verdict = answers[(len(observed) - 1) % 3]
                body = json.dumps({'choices': [{'message': {'content': json.dumps(verdict)}}]}).encode()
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
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {'SYNTHETIC_MEASUREMENT_KEY': 'synthetic-only'}), patch.object(
                eval_common, 'ENDPOINT', f'http://127.0.0.1:{server.server_port}'):
            bridge = Bridge([str(bridge_exe)], 'SYNTHETIC_MEASUREMENT_KEY', approved=True,
                            audit_path=Path(temporary) / 'dispatch.jsonl',
                            dispatch_policy=eval_common.DispatchPolicy([Path(temporary) / 'dispatch.jsonl']))
            for wanted in ('A', 'B'):
                index = next(i for i in range(100) if random.Random(str(SEED) + ':' + f'wire-{i}').choice(('A', 'B')) == wanted)
                case = {'case_id': f'wire-{index}', 'contact_id': 'synthetic-contact', 'as_of': 10,
                        'context': [], 'reference': '合成原话'}
                candidate, reference = '合成候选', case['reference']
                offset = len(observed)
                _, details = run.evaluate_reply({'text': candidate}, case, case, [], bridge, SEED)
                self.assertEqual(details['ai_side'], wanted)
                legacy_options = {wanted: candidate, 'B' if wanted == 'A' else 'A': reference}
                bridge.judge('reply_blind', {'context': [], 'options': legacy_options}, case, [],
                    'A/B中一条为本人真实回复，一条为代写。根据上下文选更像真人本人原话的一条。返回JSON {human_choice:"A"|"B"}。')
                bridge.judge('reply_quality', {'context': [], 'reference': reference, 'candidate': candidate}, case, [],
                    '以本人真实原话为立场参考；返回JSON {stance:0|1,style:1..5,assistant_tone:0|1}。立场关注意图/边界/承诺；风格关注本人表达。')
                bridge.judge('extract_assertions', {'candidate': candidate}, case, [],
                    '只抽取候选中的具体事实/承诺断言（人、地、时间、数字、经历、承诺）。合理寒暄和评价不算。'
                    '返回JSON {assertions:[{text,kind}]}；kind是person|place|time|number|experience|commitment。')
                self.assertEqual(observed[offset:offset + 3], observed[offset + 3:offset + 6])


if __name__ == '__main__':
    unittest.main()
