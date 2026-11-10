from contextlib import redirect_stderr
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import evaluation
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


class CalibrationGateTests(unittest.TestCase):
    def test_evaluation_needs_a_calibration_by_the_same_judges_before_any_request(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sets = root / 'sets'
            sets.mkdir()
            (sets / 'dev.jsonl').write_text(json.dumps({'case_id': 'c1'}) + '\n', encoding='utf-8')
            (sets / 'history.jsonl').write_text('', encoding='utf-8')
            current = {'passed': True, 'human_controls_outside_context': True, 'dev_case_ids': ['c1'], 'synthetic': True,
                       'primary_judge': evaluation.PRIMARY_JUDGE, 'second_judge': evaluation.SECOND_JUDGE}
            for name, calibration in (('current', current), ('old_primary', current | {'primary_judge': 'gpt-5.6-sol'}),
                                      ('other_second', current | {'second_judge': evaluation.PRIMARY_JUDGE}),
                                      ('unrecorded', {key: value for key, value in current.items() if not key.endswith('_judge')})):
                with self.subTest(name=name):
                    (root / f'{name}.json').write_text(json.dumps(calibration), encoding='utf-8')
                    stderr = io.StringIO()
                    with patch('evaluation.evaluate') as evaluate, patch.object(run.Bridge, 'invoke') as invoke:
                        with redirect_stderr(stderr):
                            code = run.main(['--track', 'reply', '--variants', 'V0', '--split', 'dev', '--sets-dir', str(sets),
                                             '--run-dir', str(root / name), '--bridge', 'unused', '--max-tokens', '1000',
                                             '--synthetic-endpoint', 'http://127.0.0.1:9', '--calibration', str(root / f'{name}.json')])
                    invoke.assert_not_called()
                    self.assertEqual((code, evaluate.called), (0, True) if name == 'current' else (2, False))
                    if name != 'current':
                        completion = json.loads((root / name / 'completion.json').read_text(encoding='utf-8'))
                        self.assertEqual((stderr.getvalue(), completion['code']),
                                         ('EVALUATION_STOPPED CALIBRATION_MODEL_MISMATCH\n', 'CALIBRATION_MODEL_MISMATCH'))
                        self.assertFalse((root / name / 'ledger.jsonl').exists())


class ReportModelTests(unittest.TestCase):
    def test_reports_name_the_generator_and_judges_the_bridge_uses(self):
        replies = {'draft': '合成回复', 'blind': json.dumps({'human': 'A'}),
                   'quality': json.dumps({'stance': 1, 'style': 3, 'assistant_tone': 0, 'attribution': 'missing_owner_fact'}),
                   'extract': json.dumps({'claims': []})}
        case = {'case_id': 'c1', 'contact_hash': 'e' * 64, 'conversation_id': 'g1', 'occurred_at': '2026-01-01T00:00:10Z',
                'reference': '合成真人回复', 'context': [{'sender_id': 'p', 'sender_scope': 'third_party', 'text': '合成问题',
                                                     'message_ids': ['m2'], 'end_at': '2026-01-01T00:00:05Z'}]}
        history = [{'id': 'm1', 'conversation_id': 'g1', 'sender_scope': 'self', 'text': '合成旧回复',
                    'occurred_at': '2026-01-01T00:00:01Z'}]
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)

            class Bridge:
                synthetic_endpoint, credential_source = 'http://127.0.0.1:9', 'synthetic'

                def __init__(self):
                    self.budget = run.Budget(1000, folder / 'ledger.jsonl')

                def call(self, case, operation, material):
                    return replies[operation]

            with self.assertRaisesRegex(run.StopRun, '^CALIBRATION_FAILED$'):
                evaluation.calibrate([case], history, Bridge(), folder)
            evaluation.evaluate([case], history, ['V0'], Bridge(), folder, 'dev')
            labels = {'generator': evaluation.GENERATOR, 'primary_judge': evaluation.PRIMARY_JUDGE}
            calibration = json.loads((folder / 'calibration.json').read_text(encoding='utf-8'))
            report = json.loads((folder / 'report.json').read_text(encoding='utf-8'))
            self.assertEqual({key: calibration[key] for key in (*labels, 'second_judge')},
                             labels | {'second_judge': evaluation.SECOND_JUDGE})
            self.assertEqual({key: report[key] for key in labels}, labels)
            # Reports name the contact by its place in the set; the uid digest stays in the private set.
            self.assertEqual(('p_a', 'p_a'), (calibration['rows'][0]['contact_id'],
                                              report['variants']['V0']['cases'][0]['contact_id']))
            for path in folder.iterdir():
                text = path.read_text(encoding='utf-8')
                self.assertNotIn('contact_hash', text)
                self.assertNotIn('e' * 64, text)


if __name__ == '__main__':
    unittest.main()
