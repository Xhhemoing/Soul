import unittest

import metrics


class MetricsTests(unittest.TestCase):
    def test_empty_claims_are_unknown_not_zero_fabrication(self):
        report = metrics.summarize([dict(case_id='c1', contact_hash='a', fool=0,
            stance=1, style=4, assistant_tone=0, pending=0, len_ratio=1.2,
            tokens=100, claims=0, fabricated=0, attribution='other')])
        self.assertIsNone(report['fabricated']['value'])
        self.assertEqual(report['tokens']['total'], 100)
        self.assertEqual(report['style']['ci95'], [4.0, 4.0])

    def test_claim_rate_is_ratio_of_counts_not_mean_of_case_rates(self):
        rows = [dict(case_id=str(i), contact_hash='a', fool=1, stance=0, style=2,
            assistant_tone=1, pending=0, len_ratio=1, tokens=10,
            claims=n, fabricated=f, attribution='missing_owner_fact')
            for i, (n, f) in enumerate([(1, 1), (9, 0)])]
        report = metrics.summarize(rows)
        self.assertAlmostEqual(report['fabricated']['value'], 0.1)
        self.assertEqual(report['attribution']['missing_owner_fact'], 1.0)
        self.assertEqual(report, metrics.summarize(rows))

    def test_bad_judge_output_and_unsupported_evidence_are_rejected(self):
        valid = {'stance': 1, 'style': 4, 'assistant_tone': 0, 'attribution': 'other'}
        metrics.validate_score(valid)
        for patch in [{'style': True}, {'stance': 2}, {'attribution': 'raw text'}]:
            with self.assertRaises(ValueError):
                metrics.validate_score(valid | patch)
        with self.assertRaises(ValueError):
            metrics.validate_claim_checks([{'claim_id': 'q1', 'supported': True,
                'changes_meaning': False, 'evidence_ids': ['future']}], ['q1'], {'past'})


if __name__ == '__main__':
    unittest.main()
