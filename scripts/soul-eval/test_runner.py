import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run


class BudgetTests(unittest.TestCase):
    def test_budget_reserves_before_dispatch_and_stops_without_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
            budget.reserve('c1', 'draft', 80)
            budget.settle('c1', 'draft', 40)
            budget.reserve('c2', 'blind', 60)
            self.assertEqual(budget.used, 40)
            self.assertEqual(budget.reserved, 60)
            with self.assertRaises(run.StopRun):
                budget.reserve('c3', 'draft', 1)

    def test_unknown_usage_and_401_latch_stopped_state(self):
        for result in [{'ok': False, 'code': 'HTTP_401'},
                       {'ok': True, 'text': 'x', 'usage': None}]:
            with tempfile.TemporaryDirectory() as folder:
                budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
                budget.reserve('c', 'draft', 90)
                with self.assertRaises(run.StopRun):
                    run.settle_response(budget, 'c', 'draft', result)
                with self.assertRaises(run.StopRun):
                    budget.reserve('d', 'draft', 1)

    def test_time_safe_history_is_strict_and_does_not_leak_target(self):
        history = [dict(id=str(i), conversation_id='g', sender_scope='self',
                        sender_id='s', text='合成', occurred_at=t) for i, t in enumerate([
                            '2026-01-01T00:00:00Z', '2026-01-01T01:00:00+01:00',
                            '2026-01-01T00:00:01Z'])]
        case = {'occurred_at': '2026-01-01T00:00:01Z'}
        self.assertEqual([r['id'] for r in run.past_history(history, case)], ['0', '1'])

    def test_max_tokens_cannot_exceed_author_limit(self):
        for value in [0, 3000001, True]:
            with self.assertRaises(ValueError):
                run.Budget(value, Path('unused'))

    def test_audit_write_failure_prevents_dispatch(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
            with patch.object(budget, 'record', side_effect=OSError('synthetic disk failure')):
                with self.assertRaises(OSError):
                    budget.reserve('c1', 'draft', 80)
            self.assertEqual(budget.pending, {})
            self.assertEqual(budget.reserved, 0)

    def test_request_over_reservation_is_retained_and_stops(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
            budget.reserve('c1', 'draft', 70)
            with self.assertRaises(run.StopRun):
                budget.settle('c1', 'draft', 80)
            self.assertEqual(budget.used, 80)
            self.assertTrue(budget.stopped)


if __name__ == '__main__':
    unittest.main()
