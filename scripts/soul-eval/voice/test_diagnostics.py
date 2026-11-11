import json
from pathlib import Path
import tempfile
import unittest

import diagnostics


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

    def run_folder(self, name, pairs, pending=False, unanswered=()):
        """``unanswered`` holds (pair, 0 or 1): that request first got no reply and was sent again (D134)."""
        folder = self.root / name
        folder.mkdir()
        ledger, rows, number = [], [], 0
        for i, (case_id, alternate, first, second) in enumerate(pairs):
            rows.append({'case_id': case_id, 'contact_hash': f'hash-{case_id}',
                         'fool': int(first == alternate),
                         'swap_consistent': int(first != second)})
            for offset, selected in enumerate((first, second)):
                material = {'context': [{'speaker': 'peer_0', 'text': '上下'}],
                            'A': '甲' if not offset else '乙',
                            'B': '乙' if not offset else '甲'}
                for answered in ((False, True) if (i, offset) in unanswered else (True,)):
                    number += 1
                    operation = f'blind-{number:05d}'
                    ledger.extend([{'event': 'dispatch_reserved', 'case_id': case_id,
                                    'operation': operation, 'tokens': 9000},
                                   {'event': 'result', 'case_id': case_id,
                                    'operation': operation, 'tokens': 11} if answered else
                                   {'event': 'transport_failed', 'case_id': case_id,
                                    'operation': operation, 'tokens': 9000}])
                    self.write(folder / f'{number:05d}-request.json',
                               {'operation': 'blind', 'material': material,
                                'completion_limit': 2048})
                    self.write(folder / f'{number:05d}-response.json',
                               {'ok': True, 'text': json.dumps({'human': selected}),
                                'usage': {'prompt_tokens': 10, 'completion_tokens': 1,
                                          'cached_tokens': None}} if answered else
                               {'ok': False, 'code': 'TRANSPORT_FAILED', 'scoreable': False, 'usage': None})
        if pending:
            number += 1
            ledger.append({'event': 'dispatch_reserved', 'case_id': 'pending',
                           'operation': f'blind-{number:05d}', 'tokens': 9000})
            self.write(folder / f'{number:05d}-request.json',
                       {'operation': 'blind', 'material': {'context': []},
                        'completion_limit': 2048})
        (folder / 'ledger.jsonl').write_text(
            ''.join(json.dumps(row) + '\n' for row in ledger), encoding='utf-8')
        self.write(folder / 'calibration.json', {'rows': rows})
        return folder

    def test_seed_is_consumed_once_per_pair_and_swapped_positions_map_identity(self):
        folder = self.run_folder('calibration-02', [
            ('c1', 'A', 'A', 'B'), ('c2', 'B', 'A', 'B'),
            ('c3', 'A', 'A', 'A'), ('c4', 'B', 'B', 'B'),
            ('c5', 'A', 'B', 'A'), ('c6', 'B', 'B', 'A'),
            ('c7', 'B', 'A', 'B'), ('c8', 'A', 'B', 'A')])
        result = diagnostics.restore_run(folder)
        self.assertEqual([row['alternate_position'] for row in result['rows']],
                         ['A', 'B', 'A', 'B', 'A', 'B', 'B', 'A'])
        self.assertEqual(result['rows'][0]['selected_identities'], ['alternate', 'alternate'])
        self.assertEqual(result['rows'][1]['selected_identities'], ['reference', 'reference'])
        self.assertEqual(result['rows'][1]['first_request_index'], 3)
        self.assertEqual(result['counts']['inconsistent_AA'], 1)
        self.assertEqual(result['counts']['inconsistent_BB'], 1)
        self.assertEqual(result['counts']['consistent_reference'], 4)
        self.assertEqual(result['counts']['consistent_alternate'], 2)
        self.assertEqual(result['counts']['choice_A'], 8)
        self.assertEqual(result['intervals']['swap_consistency']['value'], .75)
        self.assertNotIn('上下', json.dumps(result, ensure_ascii=False))
        # Reports of 10-30 hold a uid digest in this field; a restored row must not pass it on.
        self.assertNotIn('hash-c1', json.dumps(result))
        self.assertFalse(any('contact_hash' in row for row in result['rows']))

    def test_report_disagreement_is_rejected_instead_of_silently_recomputed(self):
        folder = self.run_folder('calibration-02', [('c1', 'A', 'A', 'B')])
        report = json.loads((folder / 'calibration.json').read_text(encoding='utf-8'))
        report['rows'][0]['fool'] = 0
        self.write(folder / 'calibration.json', report)
        with self.assertRaisesRegex(ValueError, '^CALIBRATION_ROW_MISMATCH$'):
            diagnostics.restore_run(folder)

    def test_choice_requires_json_AB_human_field_and_does_not_leak_text(self):
        folder = self.run_folder('calibration-02', [('c1', 'A', 'A', 'B')])
        for invalid in ['A', '{"human":"C"}', '{"human":"A","reason":"private"}']:
            self.write(folder / '00001-response.json', {'ok': True, 'text': invalid})
            with self.assertRaisesRegex(ValueError, '^INVALID_BLIND_RESULT$'):
                diagnostics.restore_run(folder)

    def test_incomplete_pair_is_counted_without_fabricating_a_choice_or_usage(self):
        folder = self.run_folder('calibration-02', [('c1', 'A', 'A', 'B')], pending=True)
        result = diagnostics.restore_run(folder)
        self.assertEqual(result['counts']['complete_pairs'], 1)
        self.assertEqual(result['counts']['incomplete_pairs'], 1)
        self.assertEqual(result['counts']['dispatches'], 3)
        self.assertEqual(result['counts']['choice_A'], 1)
        self.assertEqual(result['incomplete_pairs'][0]['case_id'], 'pending')
        summary = diagnostics.summarize_usage(folder)['all']
        self.assertEqual(summary['dispatches'], 3)
        self.assertEqual(summary['usage_missing'], 1)
        self.assertEqual(summary['input']['n'], 2)

    def test_a_dispatch_without_a_reply_is_left_out_and_the_request_sent_again_takes_its_place(self):
        pairs = [('c1', 'A', 'A', 'B'), ('c2', 'B', 'A', 'B'), ('c3', 'A', 'A', 'A')]
        clean = diagnostics.restore_run(self.run_folder('calibration-02', pairs))
        folder = self.run_folder('calibration-03', pairs, unanswered={(0, 0), (1, 1), (2, 1)})
        result = diagnostics.restore_run(folder)
        self.assertEqual([(2, 3), (4, 6), (7, 9)], [(row['first_request_index'], row['second_request_index'])
                                                    for row in result['rows']])

        def judgments(rows):
            return [{key: value for key, value in row.items() if not key.endswith('request_index')} for row in rows]

        # One seed bit per pair, as without the unanswered dispatches: the same identities and choices.
        self.assertEqual(judgments(clean['rows']), judgments(result['rows']))
        # `dispatches` are the requests that stand for a judgment; the ones that got no reply are counted apart.
        self.assertEqual((6, 3, 3, 0), tuple(result['counts'][key] for key in (
            'dispatches', 'unanswered_dispatches', 'complete_pairs', 'incomplete_pairs')))
        self.assertEqual(0, clean['counts']['unanswered_dispatches'])
        self.assertEqual([], result['incomplete_pairs'])
        summary = diagnostics.summarize_usage(folder)['all']
        self.assertEqual((6, 0, 6), (summary['dispatches'], summary['usage_missing'], summary['input']['n']))

    def test_a_no_reply_line_must_name_one_unsettled_dispatch_of_its_case(self):
        def no_reply(number, case_id):
            return {'event': 'transport_failed', 'case_id': case_id, 'operation': f'blind-{number:05d}', 'tokens': 9000}

        answer = {'event': 'result', 'case_id': 'pending', 'operation': 'blind-00003', 'tokens': 11}
        for name, lines, code in (
                ('never dispatched', [no_reply(4, 'pending')], 'INVALID_CALIBRATION_SETTLEMENT'),
                ('already answered', [no_reply(1, 'c1')], 'INVALID_CALIBRATION_SETTLEMENT'),
                ('another case', [no_reply(3, 'c1')], 'INVALID_CALIBRATION_SETTLEMENT'),
                ('named twice', [no_reply(3, 'pending')] * 2, 'INVALID_CALIBRATION_SETTLEMENT'),
                ('answered afterwards', [no_reply(3, 'pending'), answer], 'INVALID_CALIBRATION_SETTLEMENT'),
                ('not a judge request', [{**no_reply(3, 'pending'), 'operation': 'draft-00003'}],
                 'INVALID_CALIBRATION_DISPATCH')):
            with self.subTest(name):
                folder = self.run_folder(f'calibration-{name}', [('c1', 'A', 'A', 'B')], pending=True)
                with (folder / 'ledger.jsonl').open('a', encoding='utf-8') as stream:
                    stream.write(''.join(json.dumps(row) + '\n' for row in lines))
                with self.assertRaisesRegex(ValueError, f'^{code}$'):
                    diagnostics.restore_run(folder)
        # Named once, the pending dispatch is left out like any other that got no reply.
        folder = self.run_folder('calibration-once', [('c1', 'A', 'A', 'B')], pending=True)
        with (folder / 'ledger.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(no_reply(3, 'pending')) + '\n')
        self.assertEqual((2, 1, 1, 0), tuple(diagnostics.restore_run(folder)['counts'][key] for key in (
            'dispatches', 'unanswered_dispatches', 'complete_pairs', 'incomplete_pairs')))

    def test_a_dispatch_numbered_below_one_that_got_no_reply_is_out_of_order(self):
        def reserved(number):
            return {'event': 'dispatch_reserved', 'case_id': 'c2', 'operation': f'blind-{number:05d}', 'tokens': 9000}

        failed = {'event': 'transport_failed', 'case_id': 'c2', 'operation': 'blind-00005', 'tokens': 9000}
        for name, lines, code in (('below it', [reserved(5), failed, reserved(4)], 'INVALID_CALIBRATION_ORDER'),
                                  ('its own number again', [reserved(5), failed, reserved(5)], 'INVALID_CALIBRATION_ORDER'),
                                  ('above it', [reserved(5), failed, reserved(6)], None)):
            with self.subTest(name):
                folder = self.run_folder(f'calibration-{name}', [('c1', 'A', 'A', 'B')])
                with (folder / 'ledger.jsonl').open('a', encoding='utf-8') as stream:
                    stream.write(''.join(json.dumps(row) + '\n' for row in lines))
                if code is None:
                    self.assertEqual((3, 1), tuple(diagnostics.restore_run(folder)['counts'][key] for key in (
                        'dispatches', 'unanswered_dispatches')))
                else:
                    with self.assertRaisesRegex(ValueError, f'^{code}$'):
                        diagnostics.restore_run(folder)

    def test_missing_completed_response_cannot_hide_behind_report_row(self):
        folder = self.run_folder('calibration-02', [('c1', 'A', 'A', 'B')])
        (folder / '00002-response.json').unlink()
        with self.assertRaisesRegex(ValueError, '^COMPLETED_RESPONSE_MISSING$'):
            diagnostics.restore_run(folder)

    def test_usage_preserves_missing_reasoning_and_cached_and_counts_cap_hits(self):
        folder = self.run_folder('calibration-02', [
            ('c1', 'A', 'A', 'B'), ('c2', 'B', 'A', 'B')])
        for i, (prompt, completion, cached) in enumerate(
                [(10, 1, None), (30, 2048, 8), (50, 3, 0), (70, 5, None)], 1):
            path = folder / f'{i:05d}-response.json'
            response = json.loads(path.read_text(encoding='utf-8'))
            response['usage'] = {'prompt_tokens': prompt, 'completion_tokens': completion,
                                 'cached_tokens': cached}
            if i == 3:
                response['usage']['reasoning_tokens'] = 2
            self.write(path, response)
        result = diagnostics.summarize_usage(folder)['all']
        self.assertEqual(result['input'], {'n': 4, 'sum': 160, 'min': 10, 'p25': 25.0,
                                         'median': 40.0, 'p75': 55.0, 'p95': 67.0, 'max': 70})
        self.assertEqual(result['completion']['sum'], 2057)
        self.assertEqual(result['cached']['n'], 2)
        self.assertEqual(result['cached']['sum'], 8)
        self.assertEqual(result['cached_missing'], 2)
        self.assertEqual(result['reasoning_missing'], 3)
        self.assertEqual(result.get('reasoning'), {
            'n': 1, 'sum': 2, 'min': 2, 'p25': 2.0, 'median': 2.0,
            'p75': 2.0, 'p95': 2.0, 'max': 2})
        self.assertEqual(result['completion_at_2048'], 1)
        self.assertEqual(result['material_text_chars']['median'], 4)
        self.assertEqual(result['context_text_chars']['median'], 2)

    def test_absent_reasoning_has_empty_distribution_without_zero_samples(self):
        folder = self.run_folder('calibration-02', [('c1', 'A', 'A', 'B')])
        result = diagnostics.summarize_usage(folder)['all']
        self.assertEqual(result['reasoning_missing'], 2)
        self.assertEqual(result.get('reasoning'), {
            'n': 0, 'sum': 0, 'min': None, 'p25': None, 'median': None,
            'p75': None, 'p95': None, 'max': None})
        self.assertEqual(result['completion']['sum'], 2)

    def test_common_cases_use_case_identity_not_first_n_requests(self):
        old = self.run_folder('calibration-01', [
            ('old', 'A', 'A', 'B'), ('shared', 'B', 'A', 'B')])
        self.run_folder('calibration-02', [('shared', 'A', 'A', 'B')])
        for i in (3, 4):
            path = old / f'{i:05d}-response.json'
            response = json.loads(path.read_text(encoding='utf-8'))
            response['usage']['prompt_tokens'] = 100
            self.write(path, response)
        result = diagnostics.summarize_usage(old)
        self.assertEqual(result['all']['input']['sum'], 220)
        self.assertEqual(result['common_with_calibration_02']['input']['sum'], 200)
        self.assertEqual(result['common_with_calibration_02']['dispatches'], 2)
        self.assertEqual(result['common_with_calibration_02']['cases'], 1)

    def test_request_swap_mismatch_is_detected_without_returning_material(self):
        folder = self.run_folder('calibration-02', [('c1', 'A', 'A', 'B')])
        path = folder / '00002-request.json'
        request = json.loads(path.read_text(encoding='utf-8'))
        request['material']['B'] = 'changed'
        self.write(path, request)
        with self.assertRaisesRegex(ValueError, '^PAIR_MATERIAL_MISMATCH$'):
            diagnostics.restore_run(folder)


if __name__ == '__main__':
    unittest.main()
