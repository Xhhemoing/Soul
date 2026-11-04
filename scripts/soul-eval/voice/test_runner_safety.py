"""Synthetic regressions for the runner's privacy and settlement boundary."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import run


class SettlementSafetyTests(unittest.TestCase):
    def result(self, **changes):
        return {'ok': True, 'text': '合成回复', 'scoreable': True,
                'source': 'user_endpoint', 'degraded': None,
                'usage': {'prompt_tokens': 10, 'completion_tokens': 4}, **changes}

    def test_degraded_draft_is_settled_then_stopped_before_scoring(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
            budget.reserve('c1', 'draft-00001', 90)
            value = self.result(source='tone_template', degraded='reply_empty', scoreable=False)
            with self.assertRaisesRegex(run.StopRun, '^DEGRADED_REPLY$'):
                run.settle_response(budget, 'c1', 'draft-00001', value)
            self.assertEqual((budget.used, budget.reserved, budget.pending), (14, 0, {}))
            self.assertTrue(budget.stopped)

    def test_invalid_reply_preserves_known_usage_before_stopping(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
            budget.reserve('c1', 'blind-00001', 90)
            with self.assertRaisesRegex(run.StopRun, '^REPLY_INVALID$'):
                run.settle_response(budget, 'c1', 'blind-00001',
                                    self.result(ok=False, code='REPLY_INVALID', text=None, scoreable=False))
            self.assertEqual((budget.used, budget.reserved), (14, 0))

    def test_missing_scoreability_fails_closed_after_known_usage(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
            budget.reserve('c1', 'blind-00001', 90)
            value = self.result()
            del value['scoreable']
            with self.assertRaisesRegex(run.StopRun, '^UNSCORABLE_REPLY$'):
                run.settle_response(budget, 'c1', 'blind-00001', value)
            self.assertEqual((budget.used, budget.reserved), (14, 0))

    def test_unknown_usage_never_releases_the_reservation(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
            budget.reserve('c1', 'draft-00001', 90)
            with self.assertRaisesRegex(run.StopRun, '^USAGE_UNKNOWN$'):
                run.settle_response(budget, 'c1', 'draft-00001',
                                    self.result(usage=None, scoreable=False, degraded='reply_unreadable'))
            self.assertEqual((budget.used, budget.reserved), (0, 90))

    def test_approved_text_with_known_usage_can_be_scored(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = run.Budget(100, Path(folder) / 'ledger.jsonl')
            budget.reserve('c1', 'draft-00001', 90)
            self.assertEqual(run.settle_response(budget, 'c1', 'draft-00001', self.result()), '合成回复')
            self.assertEqual((budget.used, budget.reserved, budget.stopped), (14, 0, False))


class IdentifierAndDispatchTests(unittest.TestCase):
    def test_evaluation_does_not_schedule_judges_for_a_template_fallback(self):
        from evaluation import evaluate

        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            bridge = run.Bridge('unused', run.Budget(100, folder / 'ledger.jsonl'), folder,
                                synthetic_endpoint='http://127.0.0.1:9000')
            operations = []

            def invoke(request, dispatch):
                if not dispatch:
                    return {'ok': True, 'reservation_tokens': 90}
                operations.append(request['operation'])
                return SettlementSafetyTests().result(source='tone_template',
                                                       degraded='reply_empty', scoreable=False)

            case = {'case_id': 'c1', 'occurred_at': '2026-01-01T00:00:02Z',
                    'reference': '合成真人回复', 'contact_hash': 'synthetic',
                    'context': [{'sender_id': 'p', 'sender_scope': 'third_party',
                                 'text': '合成问题', 'end_at': '2026-01-01T00:00:01Z'}]}
            with patch.object(bridge, 'invoke', side_effect=invoke):
                with self.assertRaisesRegex(run.StopRun, '^DEGRADED_REPLY$'):
                    evaluate([case], [], ['V0'], bridge, folder, 'dev')
            self.assertEqual(operations, ['draft'])
            self.assertFalse((folder / 'report.json').exists())
            self.assertEqual((bridge.budget.used, bridge.budget.reserved), (14, 0))

    def test_explicit_table_reaches_prepare_and_dispatch_with_anonymous_audit_id(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            table = {'names': ['合成甲'], 'accounts': ['ORG\\alice']}
            bridge = run.Bridge('unused', run.Budget(100, folder / 'ledger.jsonl'), folder,
                                synthetic_endpoint='http://127.0.0.1:9000', identifiers=table)
            calls = []

            def invoke(request, dispatch):
                calls.append((request, dispatch))
                return (SettlementSafetyTests().result() if dispatch else
                        {'ok': True, 'reservation_tokens': 90})

            with patch.object(bridge, 'invoke', side_effect=invoke):
                bridge.call({'case_id': 'local-case'}, 'draft', {'text': '合成甲'})
            self.assertEqual([dispatch for _, dispatch in calls], [False, True])
            for request, _ in calls:
                self.assertEqual(request['names'], table['names'])
                self.assertEqual(request['accounts'], table['accounts'])
                self.assertEqual(request['id'], 'replay-00001')
                self.assertEqual(Path(request['audit_path']), (folder / 'bridge-audit.jsonl').resolve())

    def test_stopped_run_does_not_prepare_or_write_another_request(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            budget = run.Budget(100, folder / 'ledger.jsonl')
            budget.stopped = True
            bridge = run.Bridge('unused', budget, folder, synthetic_endpoint='http://127.0.0.1:9000')
            with patch.object(bridge, 'invoke') as invoke:
                with self.assertRaisesRegex(run.StopRun, '^RUN_ALREADY_STOPPED$'):
                    bridge.call({'case_id': 'c1'}, 'blind', {})
            invoke.assert_not_called()
            self.assertEqual(list(folder.iterdir()), [])

    def test_preparation_preserves_a_fixed_refusal_code_without_dispatch(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            bridge = run.Bridge('unused', run.Budget(100, folder / 'ledger.jsonl'), folder,
                                synthetic_endpoint='http://127.0.0.1:9000')
            with patch.object(bridge, 'invoke', return_value={'ok': False, 'code': 'APPROVAL_REFUSED'}) as invoke:
                with self.assertRaisesRegex(run.StopRun, '^APPROVAL_REFUSED$'):
                    bridge.call({'case_id': 'c1'}, 'draft', {})
            self.assertEqual(invoke.call_count, 1)
            self.assertEqual(bridge.budget.reserved, 0)

    def test_real_endpoint_requires_a_deliberately_supplied_table(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            with self.assertRaisesRegex(ValueError, '^IDENTIFIERS_REQUIRED$'):
                run.Bridge('unused', run.Budget(100, folder / 'ledger.jsonl'), folder,
                           endpoint='https://invalid.example/v1')

    def test_explicit_table_loader_rejects_malformed_entries_without_content(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'identifiers.json'
            for value in [{'names': 'private-value', 'accounts': []},
                          {'names': [], 'accounts': [], 'extra': 'private-value'},
                          {'names': ['private-value\n'], 'accounts': []},
                          {'names': [], 'accounts': [1]}]:
                target.write_text(json.dumps(value), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, '^INVALID_IDENTIFIERS$'):
                    run.load_identifiers(target)
            target.write_text('{"names":[],"names":["private-value"],"accounts":[]}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '^INVALID_IDENTIFIERS$'):
                run.load_identifiers(target)


if __name__ == '__main__':
    unittest.main()
