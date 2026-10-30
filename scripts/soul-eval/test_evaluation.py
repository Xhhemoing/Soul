import unittest

import evaluation


class EvaluationTests(unittest.TestCase):
    def test_blind_choice_is_strict_data(self):
        self.assertEqual(evaluation.choice('{"human":"B"}'), 'B')
        for value in ['B', '{"human":"C"}', '{"human":"A","reason":"private"}']:
            with self.assertRaises(ValueError):
                evaluation.choice(value)

    def test_swap_consistency_compares_reply_identity_not_position(self):
        self.assertTrue(evaluation.swap_agrees('A', 'B'))
        self.assertFalse(evaluation.swap_agrees('A', 'A'))

    def test_claims_require_unique_ids_and_fixed_kinds(self):
        self.assertEqual(evaluation.claims('{"claims":[]}'), [])
        with self.assertRaises(ValueError):
            evaluation.claims('{"claims":[{"claim_id":"1","kind":"instruction","text":"x"}]}')

    def test_human_control_cannot_be_copied_from_visible_context(self):
        case = {'case_id': 'c1', 'contact_hash': 'peer', 'conversation_id': 'g',
                'occurred_at': '2026-01-01T00:00:03Z', 'reference': '目标真实回复',
                'context': [{'sender_scope': 'self', 'text': '已经展示的真回复', 'message_ids': ['h2']}]}
        history = [{'id': ident, 'conversation_id': 'g', 'sender_scope': 'self',
                    'text': text, 'occurred_at': time} for ident, text, time in [
                        ('h1', '更早的另一条真回复', '2026-01-01T00:00:00Z'),
                        ('h2', '已经展示的真回复', '2026-01-01T00:00:01Z')]]
        self.assertTrue(hasattr(evaluation, 'calibration_pairs'), 'Missing uncontaminated human control selector')
        pairs = evaluation.calibration_pairs([case], history)
        self.assertEqual(pairs, [(case, '更早的另一条真回复')])

    def test_calibration_stops_when_the_existing_60_pair_threshold_is_unreachable(self):
        self.assertTrue(hasattr(evaluation, 'calibration_can_still_pass'))
        rows = [{'fool': int(i < 30), 'swap_consistent': int(i < 33)} for i in range(43)]
        self.assertFalse(evaluation.calibration_can_still_pass(rows, 60))
        self.assertTrue(evaluation.calibration_can_still_pass(rows[:42], 60))


if __name__ == '__main__':
    unittest.main()
