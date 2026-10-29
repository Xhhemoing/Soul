"""Strict whitelist transfer and paired analysis; synthetic fixtures only."""
from contextlib import redirect_stderr, redirect_stdout
import copy
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name('legacy_reply_metrics.py')
LOG_ROOT = Path('E:/Project/Soul-longrun-logs') if os.name == 'nt' else Path(tempfile.gettempdir())
SENTINEL = 'PRIVATE_SYNTHETIC_BODY_SENTINEL'


def row(identifier='reply-1', condition='V2', metrics=None, **extra):
    return {'case_id': identifier, 'condition': condition, 'metrics': {'fool_rate': 0} if metrics is None else metrics, **extra}


class LegacyReplyMetricsTests(unittest.TestCase):
    def setUp(self):
        try:
            self.tool = importlib.import_module('legacy_reply_metrics')
        except ModuleNotFoundError:
            self.tool = None
        self.assertIsNotNone(self.tool, 'strict whitelist transfer module is missing')
        folder = tempfile.TemporaryDirectory(prefix='m1-3-prep-', dir=LOG_ROOT)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source, self.output = self.root / 'synthetic.jsonl', self.root / 'out'
        self.output.mkdir()

    def write(self, rows, mode='jsonl'):
        self.source.write_text(json.dumps(rows) if mode == 'json' else ''.join(json.dumps(item) + '\n' for item in rows), encoding='utf-8')

    def cli(self, experiment='EXP-007', mode='jsonl', **overrides):
        command = [sys.executable, '-B', str(SCRIPT), '--experiment', experiment,
                   '--input-format', mode, '--input', str(overrides.get('source', self.source)),
                   '--out-dir', str(overrides.get('output', self.output))]
        return subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=20)

    def assert_rejected(self, rows, experiment='EXP-007'):
        with self.assertRaises(self.tool.MetricsError) as caught:
            self.tool.validate(rows, experiment)
        self.assertNotIn(SENTINEL, str(caught.exception))
        self.assertRegex(str(caught.exception), r'^[A-Z_]+$')

    def test_validator_preserves_missing_metrics_and_derives_only_absent_side(self):
        rows = [row(metrics={'stance': 1}), row('reply-1', 'V3', {}, ai_side='B')]
        original = copy.deepcopy(rows)
        valid = self.tool.validate(rows, 'EXP-007')
        self.assertEqual(rows, original)
        self.assertEqual(valid[0]['ai_side'], self.tool.ai_position('reply-1', 20261027))
        self.assertEqual(valid[1]['ai_side'], 'B')
        self.assertEqual(valid[0]['metrics'], {'stance': 1})
        self.assertEqual(valid[1]['metrics'], {})
        self.assertEqual(set(valid[0]), {'case_id', 'condition', 'metrics', 'ai_side'})

    def test_all_fixed_labels_and_only_their_experiment_are_accepted(self):
        conditions = {'EXP-007': ('V2', 'V3'), 'EXP-008': ('C12', 'C40', 'C12+R'), 'EXP-009': ('C12', 'C12+speaker')}
        for experiment, names in conditions.items():
            with self.subTest(experiment=experiment):
                self.assertEqual(len(self.tool.validate([row(condition=name) for name in names], experiment)), len(names))
        for experiment, condition in (('EXP-007', 'V2+voice'), ('EXP-008', 'V3'), ('EXP-009', 'C40'), ('EXP-007', SENTINEL)):
            self.assert_rejected([row(condition=condition)], experiment)
        self.assert_rejected([row()], 'EXP-006')

    def test_unknown_top_level_nested_or_metric_fields_are_not_projected_away(self):
        for bad in (row(body=SENTINEL), row(source={'text': SENTINEL}),
                    row(metrics={'fool_rate': 1, 'style': 5}), row(metrics={'body': {'text': SENTINEL}}),
                    row(metrics={'stance': {'body': SENTINEL}}), {'cases': [row()]},
                    row(experiment='EXP-007'), row(seed=20261027), row(as_of=123)):
            with self.subTest(bad=bad):
                self.assert_rejected([bad])

    def test_binary_metrics_reject_bool_float_nonbinary_and_null_values(self):
        for metric in ('fool_rate', 'stance', 'assistant_tone'):
            for value in (True, False, 0.0, 1.0, -1, 2, None, '1', [], {'body': SENTINEL}):
                with self.subTest(metric=metric, value=value):
                    self.assert_rejected([row(metrics={metric: value})])

    def test_case_ids_side_and_required_fields_are_strict(self):
        for identifier in ('', 'reply-0', 'reply-01', 'r1', 'reply--1', 'reply-1\n', 'reply-1.0', True, None, 1):
            self.assert_rejected([row(identifier)])
        for side in (None, 'a', '', True, 1, [], {'body': SENTINEL}):
            self.assert_rejected([row(ai_side=side)])
        for key in ('case_id', 'condition', 'metrics'):
            bad = row()
            del bad[key]
            self.assert_rejected([bad])
        self.assert_rejected([row() | {'metrics': []}])

    def test_duplicate_case_condition_is_rejected_but_pair_is_legal(self):
        self.assert_rejected([row(), row(metrics={'stance': 1})])
        self.assertEqual(len(self.tool.validate([row(), row(condition='V3')], 'EXP-007')), 2)

    def test_load_json_array_and_jsonl_only_and_duplicate_json_keys_are_rejected(self):
        for mode in ('json', 'jsonl'):
            self.write([row(), row(condition='V3')], mode)
            self.assertEqual(len(self.tool.load(self.source, 'EXP-007', mode)), 2)
        for text, mode in (('{"case_id":"reply-1","case_id":"reply-2","condition":"V2","metrics":{}}\n', 'jsonl'),
                           ('[{"case_id":"reply-1","condition":"V2","metrics":{"stance":0,"stance":1}}]', 'json'),
                           ('{"cases":[]}', 'json'), ('[[]]', 'json'), ('[]\n', 'jsonl'),
                           ('{"body":"' + SENTINEL + '"', 'jsonl'),
                           ('[{"case_id":"reply-1","condition":"V2","metrics":{"stance":NaN}}]', 'json')):
            with self.subTest(text=text, mode=mode):
                self.source.write_text(text, encoding='utf-8')
                with self.assertRaises(self.tool.MetricsError) as caught:
                    self.tool.load(self.source, 'EXP-007', mode)
                self.assertNotIn(SENTINEL, str(caught.exception))

    def test_cli_actual_entry_writes_only_four_fields_and_one_experiment_file(self):
        for experiment, condition in (('EXP-007', 'V2'), ('EXP-008', 'C12+R'), ('EXP-009', 'C12+speaker')):
            self.write([row(condition=condition, metrics={'fool_rate': 1, 'stance': 0})])
            result = self.cli(experiment)
            self.assertEqual(result.returncode, 0, result.stderr)
            path = self.output / (experiment.lower() + '.jsonl')
            saved = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(saved, self.tool.load(self.source, experiment, 'jsonl'))
            self.assertEqual(set(saved[0]), {'case_id', 'condition', 'metrics', 'ai_side'})
        self.assertEqual(sorted(path.name for path in self.output.iterdir()), ['exp-007.jsonl', 'exp-008.jsonl', 'exp-009.jsonl'])

    def test_cli_json_array_uses_explicit_format_and_preserves_known_side(self):
        rows = [row(metrics={}, ai_side='A'), row(condition='V3', metrics={'assistant_tone': 0}, ai_side='B')]
        self.write(rows, 'json')
        result = self.cli(mode='json')
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = [json.loads(line) for line in (self.output / 'exp-007.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual(saved, rows)

    def test_invalid_later_row_rejects_whole_cli_input_without_partial_output_or_body_echo(self):
        self.write([row(), row('reply-2', body=SENTINEL)])
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertNotIn(SENTINEL, result.stdout + result.stderr)
        self.assertNotIn(str(self.source), result.stdout + result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_existing_output_and_input_alias_are_not_overwritten(self):
        self.write([row()])
        target = self.output / 'exp-007.jsonl'
        target.write_text(SENTINEL, encoding='utf-8')
        self.assertEqual(self.cli().returncode, 1)
        self.assertEqual(target.read_text(encoding='utf-8'), SENTINEL)
        target.unlink()
        os.link(self.source, target)
        original = self.source.read_bytes()
        self.assertEqual(self.cli().returncode, 1)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(self.cli(source=target).returncode, 1)
        self.assertEqual(target.read_bytes(), original)

    def test_symlink_output_file_and_parent_are_rejected(self):
        self.write([row()])
        target = self.output / 'exp-007.jsonl'
        try:
            target.symlink_to(self.source)
        except OSError:
            self.skipTest('symlink privilege unavailable')
        original = self.source.read_bytes()
        self.assertEqual(self.cli().returncode, 1)
        self.assertEqual(self.source.read_bytes(), original)
        target.unlink()
        alias = self.root / 'output-alias'
        alias.symlink_to(self.output, target_is_directory=True)
        self.assertEqual(self.cli(output=alias).returncode, 1)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_cli_missing_paths_unknown_experiment_and_invalid_arguments_have_fixed_errors(self):
        self.write([row()])
        for result in (self.cli(experiment=SENTINEL), self.cli(source=self.root / SENTINEL),
                       self.cli(output=self.root / 'missing-output')):
            self.assertEqual(result.returncode, 1)
            self.assertNotIn(SENTINEL, result.stdout + result.stderr)
            self.assertNotIn('Traceback', result.stderr)
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(self.tool.main(['--unknown', SENTINEL]), 1)
        self.assertNotIn(SENTINEL, stdout.getvalue() + stderr.getvalue())
        self.assertFalse((self.root / 'missing-output').exists())

    def test_pair_analysis_matches_exact_mcnemar_and_newcombe_oracle(self):
        rows = []
        for index in range(1, 9):
            side = 'A' if index <= 4 else 'B'
            rows += [row(f'reply-{index}', 'V2', {'fool_rate': 0, 'stance': 1, 'assistant_tone': 1}, ai_side=side),
                     row(f'reply-{index}', 'V3', {'fool_rate': 1, 'stance': 1, 'assistant_tone': 0}, ai_side=side)]
        report = self.tool.analyze(rows, 'EXP-007')
        fool = report['comparisons']['V3-V2']['fool_rate']
        self.assertEqual((fool['binary_paired_n'], fool['mean'], fool['missing_pair_n']), (8, 1, 0))
        self.assertEqual(fool['mcnemar_exact']['table'], {'00': 0, '01': 8, '10': 0, '11': 0})
        self.assertEqual(fool['mcnemar_exact']['p_two_sided'], 1 / 128)
        self.assertTrue(.54 < fool['newcombe_ci95'][0] < .55)
        self.assertEqual(fool['newcombe_ci95'][1], 1)
        self.assertEqual(fool['ai_side_pairs'], {'AA': 4, 'AB': 0, 'BA': 0, 'BB': 4})
        self.assertTrue(fool['paired_difference_constant'])
        self.assertFalse(fool['supports_directional_conclusion'])
        for side in ('A', 'B'):
            self.assertEqual(report['conditions']['V3']['fool_rate_by_ai_side'][side], {'n': 4, 'mean': 1})
        self.assertEqual(report['comparisons']['V3-V2']['assistant_tone']['mean'], -1)

    def test_each_metric_uses_its_own_complete_pairs_and_missing_is_not_zero(self):
        rows = [row(metrics={'fool_rate': 0, 'stance': 0}, ai_side='A'),
                row(condition='V3', metrics={'fool_rate': 1, 'stance': 1}, ai_side='A'),
                row('reply-2', metrics={'stance': 1}, ai_side='A'), row('reply-2', 'V3', {'fool_rate': 1}, ai_side='A'),
                row('reply-3', metrics={'fool_rate': 1}, ai_side='A'), row('reply-4', 'V3', {'fool_rate': 0}, ai_side='B'),
                row('reply-5', metrics={'fool_rate': 0}, ai_side='A'), row('reply-5', 'V3', {'fool_rate': 1}, ai_side='A')]
        report = self.tool.analyze(rows, 'EXP-007')
        comparison = report['comparisons']['V3-V2']
        self.assertEqual(report['cases'], 5)
        self.assertEqual((comparison['fool_rate']['binary_paired_n'], comparison['fool_rate']['missing_pair_n']), (2, 3))
        self.assertEqual((comparison['stance']['binary_paired_n'], comparison['stance']['missing_pair_n']), (1, 4))
        self.assertEqual((comparison['assistant_tone']['binary_paired_n'], comparison['assistant_tone']['mean']), (0, None))
        self.assertIsNone(comparison['assistant_tone']['mcnemar_exact']['p_two_sided'])
        self.assertIsNone(comparison['assistant_tone']['newcombe_ci95'])
        self.assertEqual(report['conditions']['V2']['fool_rate_by_ai_side']['A'], {'n': 3, 'mean': 1 / 3})
        self.assertEqual(report['conditions']['V3']['fool_rate_by_ai_side']['B'], {'n': 1, 'mean': 0})

    def test_analysis_is_per_experiment_and_reports_position_and_dependence_limits(self):
        for experiment, names, comparisons in (
                ('EXP-008', ('C12', 'C40', 'C12+R'), {'C40-C12', 'C12+R-C12'}),
                ('EXP-009', ('C12', 'C12+speaker'), {'C12+speaker-C12'})):
            rows = [row(condition=name, ai_side='A' if index == 0 else 'B') for index, name in enumerate(names)]
            report = self.tool.analyze(rows, experiment)
            self.assertEqual(set(report['comparisons']), comparisons)
            self.assertTrue(all(comparison['fool_rate']['ai_side_pairs']['AB'] == 1 for comparison in report['comparisons'].values()))
            self.assertIn('position', ' '.join(report['limitations']))
            self.assertIn('time', ' '.join(report['limitations']))
            self.assertNotIn('as_of_block_sensitivity', json.dumps(report))
        self.assert_rejected([row(condition='C40')], 'EXP-009')

    def test_empty_valid_input_has_missing_statistics_and_no_invented_zero(self):
        report = self.tool.analyze([], 'EXP-007')
        self.assertEqual(report['cases'], 0)
        metric = report['comparisons']['V3-V2']['fool_rate']
        self.assertEqual(metric['binary_paired_n'], 0)
        self.assertIsNone(metric['mean'])
        self.assertIsNone(metric['mcnemar_exact']['p_two_sided'])
        self.assertEqual(report['conditions']['V2']['fool_rate_by_ai_side']['A'], {'n': 0, 'mean': None})


if __name__ == '__main__':
    unittest.main()
