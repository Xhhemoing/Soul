"""Synthetic exact McNemar planning tests; no reports, endpoints or private data."""
from fractions import Fraction
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

try:
    import mcnemar_power as planner
except ModuleNotFoundError:
    planner = None


def table_oracle(n, q, delta, alpha):
    """Enumerate trinomial tables directly, independently of the mixture code."""
    q, delta, alpha = map(Fraction, (q, delta, alpha))
    plus, minus, same = (q + delta) / 2, (q - delta) / 2, 1 - q
    total = Fraction(0)
    for b in range(n + 1):
        for c in range(n - b + 1):
            d = b + c
            pvalue = min(Fraction(1), Fraction(
                2 * sum(math.comb(d, k) for k in range(min(b, c) + 1)), 2 ** d))
            if pvalue <= alpha:
                count = math.factorial(n) // (math.factorial(b) * math.factorial(c)
                                              * math.factorial(n - d))
                total += count * plus ** b * minus ** c * same ** (n - d)
    return float(total)


class McNemarPowerTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(planner, 'the P-2 planning module must exist')

    def test_small_n_matches_independent_trinomial_enumeration(self):
        for n in range(13):
            for q, delta in ((Fraction(1, 2), Fraction(1, 4)),
                             (Fraction(1, 3), Fraction(-1, 3)),
                             (Fraction(1), Fraction(0))):
                for alpha in (Fraction(1, 20), Fraction(1, 4)):
                    with self.subTest(n=n, q=q, delta=delta, alpha=alpha):
                        want = table_oracle(n, q, delta, alpha)
                        self.assertAlmostEqual(planner.exact_power(
                            n, float(q), float(delta), float(alpha)), want, places=12)

    def test_hand_derived_six_pair_extremes(self):
        # At alpha=.05, d=6 rejects only b=0 or b=6: 2/64=.03125.
        self.assertEqual(planner.exact_power(5, 1, 1), 0)
        self.assertEqual(planner.exact_power(6, 1, 1), 1)
        self.assertAlmostEqual(planner.exact_power(6, 1, 0), 1 / 32)
        self.assertAlmostEqual(planner.exact_power(6, .5, .5), 1 / 64)

    def test_later_cutoffs_and_high_alpha_match_table_enumeration(self):
        for q, delta, alpha in ((Fraction(2, 3), Fraction(1, 3), Fraction(4, 5)),
                                 (Fraction(1), Fraction(1, 2), Fraction(1, 100)),
                                 (Fraction(1, 3), Fraction(0), Fraction(1, 20))):
            with self.subTest(q=q, delta=delta, alpha=alpha):
                self.assertAlmostEqual(planner.exact_power(40, float(q), float(delta),
                                                          float(alpha)),
                                       table_oracle(40, q, delta, alpha), places=12)

    def test_significance_includes_exact_alpha_boundary(self):
        self.assertAlmostEqual(planner.exact_power(6, 1, 0, 1 / 32), 1 / 32)
        self.assertEqual(planner.exact_power(6, 1, 0,
                                          math.nextafter(1 / 32, 0)), 0)

    def test_null_type_one_error_is_bounded(self):
        for n in (0, 1, 6, 10, 31, 100, 300):
            for q in (0, .01, .25, 1):
                for alpha in (.01, .05, .2):
                    with self.subTest(n=n, q=q, alpha=alpha):
                        value = planner.exact_power(n, q, 0, alpha)
                        self.assertGreaterEqual(value, 0)
                        self.assertLessEqual(value, alpha + 2e-12)

    def test_zero_discordance_and_zero_effect_unreachable(self):
        self.assertEqual(planner.exact_power(100, 0, 0), 0)
        for q in (0, .5, 1):
            result = planner.required_pairs(q, 0, max_pairs=80)
            self.assertEqual(result['status'], 'target_not_reached')
            self.assertIsNone(result['required_pairs'])
            self.assertEqual(result['searched_through'], 80)
            self.assertLess(result['max_power_in_range'], .8)

    def test_effect_direction_symmetry_including_boundary(self):
        for q, delta in ((.4, .2), (.1, .1), (1, 1), (1, .99)):
            self.assertAlmostEqual(planner.exact_power(100, q, delta),
                                   planner.exact_power(100, q, -delta), places=12)
            self.assertEqual(planner.required_pairs(q, delta, max_pairs=100)['required_pairs'],
                             planner.required_pairs(q, -delta, max_pairs=100)['required_pairs'])

    def test_discrete_dip_and_first_crossing_are_preserved(self):
        # q=1: exact rejection cutoffs change discontinuously as n increases.
        at_6, at_7 = (table_oracle(n, 1, Fraction(1, 2), Fraction(1, 20))
                      for n in (6, 7))
        self.assertGreater(at_6, at_7)
        target = (at_6 + at_7) / 2
        result = planner.required_pairs(1, .5, power=target, max_pairs=7)
        self.assertEqual(result['status'], 'achieved')
        self.assertEqual(result['required_pairs'], 6)
        self.assertAlmostEqual(result['achieved_power'], at_6)
        self.assertEqual(result['searched_through'], 6)

    def test_small_n_required_count_matches_enumeration(self):
        for q, delta, alpha, target in ((1, .5, .05, .15),
                                         (.5, .5, .25, .1),
                                         (1, 1, .05, .8)):
            expected = next((n for n in range(1, 13)
                             if table_oracle(n, q, delta, alpha) >= target), None)
            self.assertEqual(planner.required_pairs(q, delta, alpha, target, 12)
                             ['required_pairs'], expected)

    def test_rejects_nonfinite_and_invalid_model_inputs(self):
        for q, delta, alpha in ((-.1, 0, .05), (1.1, 0, .05),
                                (.2, .21, .05), (.2, -.21, .05),
                                (0, .01, .05), (.2, 0, 0), (.2, 0, 1),
                                (True, 0, .05), ('0.5', 0, .05)):
            with self.subTest(q=q, delta=delta, alpha=alpha):
                with self.assertRaises(ValueError):
                    planner.exact_power(10, q, delta, alpha)
        for value in (math.nan, math.inf, -math.inf):
            for name in ('q', 'delta', 'alpha', 'power'):
                values = dict(q=.5, delta=.1, alpha=.05, power=.8, max_pairs=10)
                values[name] = value
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError):
                        planner.required_pairs(**values)

    def test_bounded_computation_and_integer_pair_counts(self):
        for n in (-1, .5, True, '10', planner.MAX_PAIRS + 1):
            with self.subTest(n=n):
                with self.assertRaises(ValueError):
                    planner.exact_power(n, .5, .1)
        for maximum in (0, -1, 1.5, True, planner.MAX_PAIRS + 1):
            with self.subTest(maximum=maximum):
                with self.assertRaises(ValueError):
                    planner.required_pairs(.5, .1, max_pairs=maximum)
        for target in (0, -1, 1, 1.1, True):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    planner.required_pairs(.5, .1, power=target)

    def test_stable_large_n_and_nearly_deterministic_probabilities(self):
        self.assertEqual(planner.exact_power(planner.MAX_PAIRS, 1, 1), 1)
        self.assertAlmostEqual(planner.exact_power(2000, .9, .899999), 1, places=10)
        rare = planner.exact_power(1000, 1e-12, 1e-12)
        self.assertGreater(rare, 0)
        self.assertLess(rare, 1e-50)
        self.assertLessEqual(planner.exact_power(1000, .9, 0), .05 + 2e-12)

    def test_cli_emits_json_and_explicit_unreachable_status(self):
        script = str(Path(__file__).with_name('mcnemar_power.py'))
        for extra, status, count in ((['--q', '1', '--delta', '1', '--max-pairs', '10'],
                                      'achieved', 6),
                                     (['--q', '0', '--delta', '0', '--max-pairs', '10'],
                                      'target_not_reached', None)):
            result = subprocess.run([sys.executable, script, *extra],
                                    capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['status'], status)
            self.assertEqual(report['required_pairs'], count)
            self.assertEqual(report['parameters']['alpha'], .05)
            self.assertIn('independent', report['assumptions'])
        invalid = subprocess.run([sys.executable, script, '--q', '.1', '--delta', '.2'],
                                 capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(invalid.returncode, 2)
        self.assertIn('delta', invalid.stderr)


if __name__ == '__main__':
    unittest.main()
