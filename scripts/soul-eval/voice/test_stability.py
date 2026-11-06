"""Synthetic checks for repeated judgments, case CI and a shared session cap."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import stability
from run import Budget, StopRun


class StabilityTests(unittest.TestCase):
    def test_selection_includes_all_ten_disagreements_and_first_ten_agreements(self):
        rows = [{'case_id':str(i), 'swap_consistent':int(i % 3 != 0)} for i in range(29)]
        chosen = stability.select_d1(rows)
        self.assertEqual(20, len(chosen))
        self.assertEqual([str(i) for i in range(0,29,3)], [r['case_id'] for r in chosen if not r['swap_consistent']])
        self.assertEqual([r['case_id'] for r in rows if r['swap_consistent']][:10],
                         [r['case_id'] for r in chosen if r['swap_consistent']])

    def test_same_order_can_be_stable_but_order_sensitive(self):
        row = {'original':['A']*3, 'swapped':['A']*3}
        report = stability.repeat_metrics([row])
        self.assertEqual(1,report['same_order']['value'])
        self.assertEqual(0,report['cross_order']['value'])
        self.assertEqual(0,report['majority_cross_order']['value'])

    def test_pairwise_self_consistency_is_distinct_from_unanimity(self):
        row = {'original':['A','A','B'], 'swapped':['B','B','A']}
        report = stability.repeat_metrics([row])
        self.assertAlmostEqual(1/3,report['same_order']['value'])
        self.assertEqual(0,report['unanimous_orders']['value'])
        self.assertAlmostEqual(5/9,report['cross_order']['value'])
        self.assertEqual(1,report['majority_cross_order']['value'])

    def test_stable_identity_has_full_agreement_and_case_based_CI(self):
        report = stability.repeat_metrics([{'original':['A']*3,'swapped':['B']*3}]*4)
        for key in ('same_order','cross_order','majority_cross_order','unanimous_orders'):
            self.assertEqual({'value':1,'ci95':[1,1],'n':4},report[key])

    def test_malformed_or_partial_votes_cannot_be_reported_as_complete(self):
        for row in ({'original':['A']*2,'swapped':['B']*3},
                    {'original':['X']*3,'swapped':['B']*3}):
            with self.assertRaisesRegex(ValueError,'INVALID_REPEAT_VOTES'):
                stability.repeat_metrics([row])

    def test_shared_budget_counts_prior_stage_and_does_not_reset_cap(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger=Path(temp)/'ledger.jsonl'
            first=stability.session_budget(ledger,100)
            first.reserve('case','blind-00001',60)
            first.settle('case','blind-00001',40)
            second=stability.session_budget(ledger,100)
            self.assertEqual(40,second.used)
            with self.assertRaisesRegex(StopRun,'TOKEN_LIMIT_BEFORE_DISPATCH'):
                second.reserve('case','blind-00002',61)

    def test_unknown_usage_or_prior_stop_forbids_another_stage(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger=Path(temp)/'ledger.jsonl'
            budget=stability.session_budget(ledger,100)
            budget.reserve('case','blind-00001',60)
            with self.assertRaisesRegex(ValueError,'SESSION_HAS_UNSETTLED_REQUEST'):
                stability.session_budget(ledger,100)
            budget.settle('case','blind-00001',40)
            try:budget.stop('HTTP_401')
            except StopRun:pass
            with self.assertRaisesRegex(ValueError,'SESSION_ALREADY_STOPPED'):
                stability.session_budget(ledger,100)

    def test_duplicate_settlement_and_changed_cap_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger=Path(temp)/'ledger.jsonl'
            budget=stability.session_budget(ledger,100)
            with self.assertRaisesRegex(ValueError,'SESSION_LIMIT_CHANGED'):
                stability.session_budget(ledger,101)
            budget.reserve('case','blind-00001',60)
            budget.settle('case','blind-00001',40)
            budget.record({'event':'result','case_id':'case','operation':'blind-00001','tokens':40})
            with self.assertRaisesRegex(ValueError,'INVALID_SESSION_LEDGER'):
                stability.session_budget(ledger,100)

    def test_d1_refuses_old_votes_of_another_or_unrecorded_primary_judge_before_any_write(self):
        for calibration in ({'primary_judge':'gpt-5.6-sol'},{'primary_judge':'gpt-6.1-sol'},{}):
            with self.subTest(calibration=calibration),tempfile.TemporaryDirectory() as temp:
                source=Path(temp)/'source';source.mkdir()
                output=Path(temp)/'output';output.mkdir()
                (source/'calibration.json').write_text(json.dumps(calibration),encoding='utf-8')
                class RefusingBridge:
                    def call(self,*args):raise AssertionError('no request may start')
                with patch('stability.restore_run') as restore,self.assertRaisesRegex(stability.StopRun,'^CALIBRATION_MODEL_MISMATCH$'):
                    stability.d1(source,RefusingBridge(),output)
                restore.assert_not_called()
                self.assertEqual([],list(output.iterdir()))

    def test_d1_repeats_exact_materials_and_persists_only_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'source';source.mkdir()
            output=Path(temp)/'output';output.mkdir()
            (source/'calibration.json').write_text(json.dumps({'primary_judge':stability.PRIMARY_JUDGE}),encoding='utf-8')
            rows=[]
            for index in range(20):
                row={'case_id':str(index),'contact_hash':'a'*64,'alternate_position':'A',
                     'first_request_index':index*2+1,'second_request_index':index*2+2,
                     'first_choice':'A','second_choice':'B' if index<10 else 'A',
                     'swap_consistent':int(index<10)}
                rows.append(row)
                material={'A':'合成候选甲','B':'合成候选乙','context':[]}
                for offset,content in ((1,material),(2,material|{'A':material['B'],'B':material['A']})):
                    (source/f'{index*2+offset:05d}-request.json').write_text(
                        json.dumps({'operation':'blind','material':content}),encoding='utf-8')
            class SyntheticBridge:
                count=0
                budget=Budget(10000,output/'ledger.jsonl')
                materials=[]
                def call(self,case,operation,material):
                    self.count+=1
                    slot=f'blind-{self.count:05d}'
                    self.materials.append(material)
                    self.budget.reserve(case['case_id'],slot,10)
                    self.budget.settle(case['case_id'],slot,2)
                    return '{"human":"A"}'
            bridge=SyntheticBridge()
            with patch('stability.restore_run',return_value={'rows':rows}):
                report=stability.d1(source,bridge,output)
            self.assertEqual(80,bridge.count)
            self.assertEqual(160,report['tokens'])
            self.assertEqual(20,len(report['rows']))
            self.assertEqual(stability.PRIMARY_JUDGE,json.loads((output/'D1.json').read_text(encoding='utf-8'))['primary_judge'])
            for i in range(0,80,4):
                a,b,again_a,again_b=bridge.materials[i:i+4]
                self.assertEqual((a,b),(again_a,again_b))
                self.assertEqual((a['A'],a['B']),(b['B'],b['A']))
            self.assertNotIn('合成候选',(output/'D1.json').read_text(encoding='utf-8'))


if __name__=='__main__':unittest.main()
