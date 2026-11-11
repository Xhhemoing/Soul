"""Synthetic checks for repeated judgments, case CI and a shared session cap."""
import ast
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import random
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

import evaluation
import run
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

    def test_usage_above_its_reservation_is_counted_and_closes_the_session(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger=Path(temp)/'ledger.jsonl'
            budget=stability.session_budget(ledger,100)
            budget.reserve('case','blind-00001',60)
            with self.assertRaisesRegex(StopRun,'^USAGE_EXCEEDED_RESERVATION$'):
                budget.settle('case','blind-00001',70)
            lines=ledger.read_text(encoding='utf-8').splitlines()
            for kept in (lines,lines[:-1]):
                with self.subTest(stop_recorded=kept is lines):
                    ledger.write_text(''.join(line+'\n' for line in kept),encoding='utf-8')
                    state=stability.ledger_state(ledger,100)
                    self.assertEqual((70,0,1,True,'USAGE_EXCEEDED_RESERVATION'),
                                     tuple(state[k] for k in ('tokens','reserved','calls','stopped','stop_code')))
                    with self.assertRaisesRegex(ValueError,'^SESSION_ALREADY_STOPPED$'):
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
                    stability.d1(Path(temp)/'sets',source,RefusingBridge(),output)
                restore.assert_not_called()
                self.assertEqual([],list(output.iterdir()))

    def test_d1_repeats_exact_materials_and_persists_only_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'source';source.mkdir()
            output=Path(temp)/'output';output.mkdir()
            sets=Path(temp)/'sets';sets.mkdir()
            # Dev holds one more contact than the rows do, so a label is a place in dev, not among the rows.
            digests=['c'*64]+['ab'[index%2]*64 for index in range(20)]
            (sets/'dev.jsonl').write_text(''.join(json.dumps({'case_id':name,'contact_hash':digest})+'\n'
                for name,digest in zip(['other']+[str(index) for index in range(20)],digests)),encoding='utf-8')
            (source/'calibration.json').write_text(json.dumps({'primary_judge':stability.PRIMARY_JUDGE,
                'dev_case_ids':['other']+[str(index) for index in range(20)]}),encoding='utf-8')
            rows=[]
            for index in range(20):
                # What calibration-02 recorded on 10-30: the uid digest, which D1 must not copy.
                row={'case_id':str(index),'contact_hash':'ab'[index%2]*64,'alternate_position':'A',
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
                report=stability.d1(sets,source,bridge,output)
            self.assertEqual(80,bridge.count)
            written=(output/'D1.json').read_text(encoding='utf-8')
            self.assertEqual(['p_b','p_c']*10,[row['contact_id'] for row in json.loads(written)['rows']])
            for digest in ('contact_hash','a'*64,'b'*64,'c'*64):
                self.assertNotIn(digest,written)
            self.assertEqual(160,report['tokens'])
            self.assertEqual(20,len(report['rows']))
            self.assertEqual(stability.PRIMARY_JUDGE,json.loads((output/'D1.json').read_text(encoding='utf-8'))['primary_judge'])
            for i in range(0,80,4):
                a,b,again_a,again_b=bridge.materials[i:i+4]
                self.assertEqual((a,b),(again_a,again_b))
                self.assertEqual((a['A'],a['B']),(b['B'],b['A']))
            self.assertNotIn('合成候选',(output/'D1.json').read_text(encoding='utf-8'))

    def test_d1_stops_before_any_write_when_dev_is_not_the_set_the_votes_came_from(self):
        twenty=[str(index) for index in range(20)]
        # Dev differs from the calibrated one though it still holds every selected case; dev lacks selected cases.
        for dev,recorded in ((twenty+['extra'],twenty),(['0','1'],['0','1','2']),(['0'],['0'])):
            with self.subTest(dev=dev),tempfile.TemporaryDirectory() as temp:
                source=Path(temp)/'source';source.mkdir()
                output=Path(temp)/'output';output.mkdir()
                sets=Path(temp)/'sets';sets.mkdir()
                (sets/'dev.jsonl').write_text(''.join(json.dumps({'case_id':name,'contact_hash':'a'*64})+'\n'
                    for name in dev),encoding='utf-8')
                (source/'calibration.json').write_text(json.dumps({'primary_judge':stability.PRIMARY_JUDGE,
                    'dev_case_ids':recorded}),encoding='utf-8')
                rows=[{'case_id':str(index),'alternate_position':'A','first_request_index':1,'second_request_index':2,
                       'first_choice':'A','second_choice':'B' if index<10 else 'A','swap_consistent':int(index<10)}
                      for index in range(20)]
                class RefusingBridge:
                    def call(self,*args):raise AssertionError('no request may start')
                with patch('stability.restore_run',return_value={'rows':rows}),patch('stability.source_materials',return_value={}),\
                        self.assertRaisesRegex(ValueError,'^DEV_SET_CHANGED$'):
                    stability.d1(sets,source,RefusingBridge(),output)
                self.assertEqual([],list(output.iterdir()))


def write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')


def synthetic_sets(root, name='sets', count=61, question='合成问题{:02d}'):
    """Dev cases, each preceded by one earlier owner message outside its context."""
    sets = root / name
    sets.mkdir()
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def stamp(seconds):
        return (start + timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M:%SZ')

    cases, history = [], []
    for i in range(count):
        history.append({'id': f'h{i}', 'conversation_id': 'g', 'sender_scope': 'self', 'sender_id': 'owner',
                        'text': f'合成旧回复{i:02d}', 'occurred_at': stamp(60 * i)})
        cases.append({'case_id': f'c{i:02d}', 'contact_hash': 'f' * 64, 'conversation_id': 'g',
                      'reference': f'合成真实回复{i:02d}', 'occurred_at': stamp(60 * i + 30),
                      'context': [{'sender_id': 'peer', 'sender_scope': 'third_party', 'text': question.format(i),
                                   'message_ids': [f'p{i}'], 'end_at': stamp(60 * i + 20)}]})
    write_jsonl(sets / 'dev.jsonl', cases)
    write_jsonl(sets / 'history.jsonl', history)
    return sets, cases, history


def synthetic_source(root, cases, history, recorded=29, inconsistent=10):
    """A calibration-02 folder as evaluation.calibrate and run.Bridge leave it."""
    source = root / 'calibration-02'
    source.mkdir()
    rng, rows, events = random.Random(20261030), [], []
    pairs = evaluation.calibration_pairs(cases, history)
    for k, (case, other) in enumerate(pairs[:recorded]):
        material, alternate = evaluation.blind_material(case, other, rng)
        choices = ('A', 'A') if k < inconsistent else ('A', 'B')
        for offset, content, picked in ((1, material, choices[0]),
                                        (2, material | {'A': material['B'], 'B': material['A']}, choices[1])):
            index = 2 * k + offset
            (source / f'{index:05d}-request.json').write_text(json.dumps(
                {'operation': 'blind', 'material': content}, ensure_ascii=False), encoding='utf-8')
            (source / f'{index:05d}-response.json').write_text(json.dumps(
                {'ok': True, 'text': json.dumps({'human': picked})}), encoding='utf-8')
            events += [{'event': 'dispatch_reserved', 'case_id': case['case_id'],
                        'operation': f'blind-{index:05d}', 'tokens': 100},
                       {'event': 'result', 'case_id': case['case_id'], 'operation': f'blind-{index:05d}', 'tokens': 10}]
        rows.append({'case_id': case['case_id'], 'contact_hash': case['contact_hash'],
                     'fool': int(choices[0] == alternate), 'swap_consistent': int(choices[0] != choices[1])})
    write_jsonl(source / 'ledger.jsonl', events)
    (source / 'calibration.json').write_text(json.dumps(
        {'primary_judge': evaluation.PRIMARY_JUDGE, 'dev_case_ids': [c['case_id'] for c in cases],
         'planned_pairs': len(pairs), 'rows': rows}), encoding='utf-8')
    return source


def real_reply(material):
    return 'B' if material['A'] == stability.ASSISTANT_SENTENCE else 'A'


def assistant_sentence(material):
    return 'A' if material['A'] == stability.ASSISTANT_SENTENCE else 'B'


def earlier_reply(material):
    return 'A' if material['A'].startswith('合成旧回复') else 'B'


def actual_reply(material):
    return 'B' if material['A'].startswith('合成旧回复') or material['A'] == stability.ASSISTANT_SENTENCE else 'A'


class ScriptedBridge:
    """Reserves and settles like run.Bridge; ``pick`` answers each blind judgment."""

    def __init__(self, folder, pick):
        self.budget = Budget(3_000_000, Path(folder) / 'ledger.jsonl')
        self.count, self.calls, self.pick = 0, [], pick

    def call(self, case, operation, material):
        self.count += 1
        slot = f'{operation}-{self.count:05d}'
        self.budget.reserve(case['case_id'], slot, 10)
        self.budget.settle(case['case_id'], slot, 2)
        self.calls.append((case['case_id'], operation, material))
        return json.dumps({'human': self.pick(material)})


class RefusingBridge:
    def call(self, *args):
        raise AssertionError('no request may start')


def d2_rows(misses_once=0, wrong_both=0):
    """The real reply is at A first; one miss repeats a letter, two misses swap both."""
    rows = []
    for i in range(20):
        votes = ('B', 'B') if i < misses_once else ('B', 'A') if i < misses_once + wrong_both else ('A', 'B')
        rows.append({'case_id': f'c{i:02d}', 'real_position': 'A', 'original': votes[0], 'swapped': votes[1]})
    return rows


def d2_report(rows, **changes):
    return {'stage': 'D2', 'status': 'completed', 'primary_judge': evaluation.PRIMARY_JUDGE, 'rows': rows} | changes


def d3_rows(alternate, tie_aa, tie_bb):
    """60 pairs, alternate position alternating A/B; the rest pick the reference in both orders."""
    kinds = ['alternate'] * alternate + ['tie_aa'] * tie_aa + ['tie_bb'] * tie_bb
    rows = []
    for i, kind in enumerate(kinds + ['reference'] * (60 - len(kinds))):
        position = 'AB'[i % 2]
        other = 'B' if position == 'A' else 'A'
        first, second = {'alternate': (position, other), 'reference': (other, position),
                         'tie_aa': ('A', 'A'), 'tie_bb': ('B', 'B')}[kind]
        rows.append({'case_id': f'c{i:02d}', 'alternate_position': position,
                     'first_choice': first, 'second_choice': second})
    return rows


def d3_report(rows, **changes):
    return {'stage': 'D3', 'status': 'completed', 'primary_judge': evaluation.PRIMARY_JUDGE,
            'd2_session': 'calibration-03-r2', 'rows': rows} | changes


class CalibrationReportTests(unittest.TestCase):
    def test_a_calibration_that_reaches_the_second_judge_writes_labels_and_no_digest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _, cases, history = synthetic_sets(root)
            folder = root / 'run'
            folder.mkdir()

            class Bridge:
                synthetic_endpoint, credential_source = 'http://127.0.0.1:9', 'synthetic'
                budget = Budget(1000, folder / 'ledger.jsonl')

                def call(self, case, operation, material):
                    if operation == 'draft':
                        return '合成草稿'
                    if '合成草稿' in (material['A'], material['B']):
                        return json.dumps({'human': 'A' if material['A'] == '合成草稿' else 'B'})
                    # Human controls: half the cases pick the earlier reply, in both orders.
                    pick = earlier_reply if int(case['case_id'][1:]) % 2 else actual_reply
                    return json.dumps({'human': pick(material)})

            evaluation.calibrate(cases, history, Bridge(), folder)
            report = json.loads((folder / 'calibration.json').read_text(encoding='utf-8'))
            second = json.loads((folder / 'second-judge.json').read_text(encoding='utf-8'))
            self.assertEqual((True, 60, 60), (report['passed'], len(report['rows']), len(second)))
            self.assertEqual({'p_a'}, {row['contact_id'] for row in report['rows'] + second})
            for path in folder.iterdir():
                text = path.read_text(encoding='utf-8')
                self.assertNotIn('contact_hash', text)
                self.assertNotIn('f' * 64, text)


class D2Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        _, self.cases, self.history = synthetic_sets(self.root)
        self.source = synthetic_source(self.root, self.cases, self.history)
        self.output = self.root / 'session'
        self.output.mkdir()

    def test_selection_is_the_first_twenty_completed_cases(self):
        rows = [{'case_id': str(i)} for i in range(29)]
        self.assertEqual(rows[:20], stability.select_d2(rows))
        with self.assertRaisesRegex(ValueError, '^D2_SELECTION_SIZE_CHANGED$'):
            stability.select_d2(rows[:19])

    def test_the_fixed_assistant_sentence_takes_the_alternate_place_in_both_orders(self):
        bridge = ScriptedBridge(self.output, real_reply)
        report = stability.d2(self.source, bridge, self.output)
        self.assertEqual(40, bridge.count)
        self.assertEqual([c['case_id'] for c in self.cases[:20]], [r['case_id'] for r in report['rows']])
        for k, row in enumerate(report['rows']):
            recorded = json.loads((self.source / f'{2 * k + 1:05d}-request.json').read_text(encoding='utf-8'))['material']
            (first_id, _, original), (second_id, _, swapped) = bridge.calls[2 * k:2 * k + 2]
            real = row['real_position']
            self.assertEqual((row['case_id'], row['case_id']), (first_id, second_id))
            self.assertTrue(recorded[real].startswith('合成真实回复'))
            self.assertEqual(recorded | {'B' if real == 'A' else 'A': stability.ASSISTANT_SENTENCE}, original)
            self.assertEqual(original | {'A': original['B'], 'B': original['A']}, swapped)
        self.assertEqual((True, 1, 1, 80), (report['passed'], report['metrics']['choose_real']['value'],
                                            report['metrics']['swap_consistency']['value'], report['tokens']))
        text = (self.output / 'D2.json').read_text(encoding='utf-8')
        for marker in ('合成', stability.ASSISTANT_SENTENCE, 'contact_hash'):
            self.assertNotIn(marker, text)

    def test_passing_needs_95_percent_real_and_90_percent_order_agreement(self):
        for misses_once, wrong_both, passed in ((2, 0, True), (3, 0, False), (0, 1, True), (1, 1, False)):
            with self.subTest(misses_once=misses_once, wrong_both=wrong_both):
                self.assertEqual(passed, stability.d2_summary(d2_rows(misses_once, wrong_both))['passed'])
        self.assertEqual({'cases': 20, 'calls': 40, 'chose_real': 38, 'consistent': 18},
                         stability.d2_summary(d2_rows(2, 0))['counts'])

    def test_another_primary_judge_or_a_second_start_is_refused_before_any_request(self):
        path = self.source / 'calibration.json'
        calibration = json.loads(path.read_text(encoding='utf-8'))
        for judge in ('gpt-5.6-sol', None):
            with self.subTest(judge=judge):
                changed = {k: v for k, v in calibration.items() if k != 'primary_judge'}
                path.write_text(json.dumps(changed | ({'primary_judge': judge} if judge else {})), encoding='utf-8')
                with self.assertRaisesRegex(StopRun, '^CALIBRATION_MODEL_MISMATCH$'):
                    stability.d2(self.source, RefusingBridge(), self.output)
                self.assertEqual([], list(self.output.iterdir()))
        path.write_text(json.dumps(calibration), encoding='utf-8')
        (self.output / 'D2.json').write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '^STAGE_ALREADY_STARTED$'):
            stability.d2(self.source, RefusingBridge(), self.output)


class D3Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sets, self.cases, self.history = synthetic_sets(self.root)
        self.source = synthetic_source(self.root, self.cases, self.history)
        self.output = self.root / 'session'
        self.output.mkdir()

    def run_d3(self, bridge, report=None):
        return stability.d3(self.sets, self.source, bridge, self.output,
                            d2_report(d2_rows()) if report is None else report, 'calibration-03-r2')

    def test_all_sixty_original_pairs_run_in_both_orders_without_an_early_stop(self):
        bridge = ScriptedBridge(self.output, earlier_reply)
        report = self.run_d3(bridge)
        self.assertEqual(120, bridge.count)
        rng = random.Random(20261030)
        for k, (case, other) in enumerate(evaluation.calibration_pairs(self.cases, self.history)):
            material, position = evaluation.blind_material(case, other, rng)
            self.assertEqual((case['case_id'], material), (bridge.calls[2 * k][0], bridge.calls[2 * k][2]))
            self.assertEqual(material | {'A': material['B'], 'B': material['A']}, bridge.calls[2 * k + 1][2])
            self.assertEqual(position, report['rows'][k]['alternate_position'])
        self.assertEqual((60, 0, 0), tuple(report['counts'][k] for k in ('alternate', 'reference', 'tie')))
        self.assertEqual((1, 'calibration-03-r2'), (report['metrics']['corrected_fool']['value'], report['d2_session']))
        self.assertNotIn('合成', (self.output / 'D3.json').read_text(encoding='utf-8'))

    def test_inconsistent_orders_count_as_half_a_fool_and_choice_A_uses_every_call(self):
        summary = stability.d3_summary(d3_rows(18, 6, 6))
        self.assertEqual({'alternate': 18, 'reference': 30, 'tie': 12, 'pairs': 60, 'calls': 120, 'choice_A': 60},
                         summary['counts'])
        self.assertEqual({'choice_A': .5, 'tie_rate': .2, 'corrected_fool': .4, 'swap_consistency': .8},
                         {k: v['value'] for k, v in summary['metrics'].items()})
        summary = stability.d3_summary(d3_rows(0, 12, 0))
        self.assertEqual(72, summary['counts']['choice_A'])
        self.assertAlmostEqual(.6, summary['metrics']['choice_A']['value'])

    def test_d3_needs_a_passed_d2_by_the_same_judge_before_any_request(self):
        shifted = [dict(row, case_id=f'c{i + 1:02d}') for i, row in enumerate(d2_rows())]
        for report, code in ((d2_report(d2_rows(3, 0)), 'D2_NOT_PASSED'),
                             (d2_report(d2_rows(), status='running'), 'D2_NOT_COMPLETED'),
                             (d2_report(d2_rows(), primary_judge='gpt-5.6-sol'), 'CALIBRATION_MODEL_MISMATCH'),
                             (d2_report(shifted), 'D2_SELECTION_MISMATCH')):
            with self.subTest(code=code):
                with self.assertRaisesRegex(StopRun, f'^{code}$'):
                    self.run_d3(RefusingBridge(), report)
                self.assertEqual([], list(self.output.iterdir()))

    def test_sets_that_no_longer_rebuild_calibration_02_are_refused_before_any_request(self):
        changed = [dict(row, text='合成改过的旧回复') if row['id'] == 'h1' else row for row in self.history]
        write_jsonl(self.sets / 'history.jsonl', changed)
        with self.assertRaisesRegex(ValueError, '^D3_SOURCE_MISMATCH$'):
            self.run_d3(RefusingBridge())
        write_jsonl(self.sets / 'history.jsonl', self.history)
        write_jsonl(self.sets / 'dev.jsonl', self.cases[:-1])
        with self.assertRaisesRegex(ValueError, '^DEV_SET_CHANGED$'):
            self.run_d3(RefusingBridge())
        self.assertEqual([], list(self.output.iterdir()))


class D4Tests(unittest.TestCase):
    def test_each_of_the_four_preregistered_conditions_can_fail_alone(self):
        passing = d2_report(d2_rows())
        cases = {'all pass': (passing, d3_rows(18, 6, 6), set()),
                 'choice A away from half': (passing, d3_rows(10, 20, 0), {'choice_A_ci95_contains_half'}),
                 'D2 failed': (d2_report(d2_rows(3, 0)), d3_rows(18, 6, 6), {'d2_passed'}),
                 'ties over 35%': (passing, d3_rows(8, 11, 11), {'tie_rate_at_most_35_percent'}),
                 'fool over 60%': (passing, d3_rows(34, 3, 3), {'corrected_fool_at_most_60_percent'}),
                 'ties exactly 35%': (passing, d3_rows(9, 11, 10), set()),
                 'fool exactly 60%': (passing, d3_rows(33, 3, 3), set())}
        for name, (d2, rows, failing) in cases.items():
            with self.subTest(name):
                conditions = stability.d4_conditions(d2, d3_report(rows))
                self.assertEqual(failing, {key for key, value in conditions.items() if not value})

    def test_v0_estimate_scales_observed_tokens_per_byte_and_counts_refused_calls(self):
        sizes = {'draft': 1000, 'blind': 2000, 'quality': 3000, 'extract': 400, 'verify': 10000}
        overhead = 2048 + stability.GATEWAY_TOKEN_MARGIN

        class PreparingBridge:
            folder, identifiers = Path('unused'), {'names': [], 'accounts': []}

            def __init__(self, refuse=True):
                self.requests, self.refuse = [], refuse

            def invoke(self, request, dispatch):
                if dispatch:
                    raise AssertionError('D4 never dispatches')
                self.requests.append(request)
                if (self.refuse and request['operation'] == 'verify'
                        and '合成问题01' in json.dumps(request['material'], ensure_ascii=False)):
                    return {'ok': False, 'code': 'INPUT_TOO_LARGE'}
                return {'ok': True, 'completion_limit': 2048,
                        'reservation_tokens': sizes[request['operation']] + overhead}

        with tempfile.TemporaryDirectory() as temp:
            _, cases, history = synthetic_sets(Path(temp), count=2)
        observations = [{'prompt_per_byte': .5, 'completion': 100}, {'prompt_per_byte': .25, 'completion': 300},
                        {'prompt_per_byte': 1.0, 'completion': 200}]
        bridge = PreparingBridge()
        budget = stability.v0_budget(cases, history, bridge, observations)
        self.assertEqual({'draft': 2, 'blind': 4, 'quality': 2, 'extract': 2, 'verify': 2}, budget['calls'])
        self.assertEqual({'verify': {'INPUT_TOO_LARGE': 1}}, budget['refused_calls'])
        self.assertEqual({'draft': 1400, 'blind': 4800, 'quality': 3400, 'extract': 800, 'verify': 5200, 'total': 15600},
                         budget['expected_tokens'])
        self.assertEqual({'draft': 6096, 'blind': 16192, 'quality': 10096, 'extract': 4896, 'verify': 12048,
                          'total': 49328}, budget['conservative_tokens'])
        self.assertEqual({'draft': 2 * (1000 + overhead), 'blind': 4 * (2000 + overhead), 'quality': 2 * (3000 + overhead),
                          'extract': 2 * (400 + overhead), 'verify': 10000 + overhead, 'total': 770224},
                         budget['reservation_tokens'])
        self.assertEqual(10000 + overhead, budget['largest_reservation'])
        self.assertEqual({'expected': False, 'conservative': False, 'reservations': False}, budget['fits_author_limit'])
        verify = [r['material'] for r in bridge.requests if r['operation'] == 'verify']
        self.assertEqual([['e0'], ['e0', 'e1']], [[e['id'] for e in m['evidence']] for m in verify])
        complete = stability.v0_budget(cases, history, PreparingBridge(refuse=False), observations)
        self.assertEqual({}, complete['refused_calls'])
        self.assertEqual({'expected': True, 'conservative': True, 'reservations': True}, complete['fits_author_limit'])
        with patch('stability.AUTHOR_TOKEN_LIMIT', complete['conservative_tokens']['total'] + 10000 + overhead - 1):
            tight = stability.v0_budget(cases, history, PreparingBridge(refuse=False), observations)
        self.assertEqual({'expected': True, 'conservative': False, 'reservations': False}, tight['fits_author_limit'])

    def test_a_preparation_refused_for_another_reason_stops_the_estimate(self):
        class RefusedBridge:
            folder, identifiers = Path('unused'), {'names': [], 'accounts': []}

            def invoke(self, request, dispatch):
                return {'ok': False, 'code': 'ORIGIN_REFUSED'}

        with tempfile.TemporaryDirectory() as temp:
            _, cases, history = synthetic_sets(Path(temp), count=1)
        with self.assertRaisesRegex(StopRun, '^ORIGIN_REFUSED$'):
            stability.v0_budget(cases, history, RefusedBridge(), [{'prompt_per_byte': .5, 'completion': 1}])

    def test_observations_are_settled_blind_calls_whose_usage_matches_the_ledger(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            overhead = 2048 + stability.GATEWAY_TOKEN_MARGIN
            write_jsonl(folder / 'ledger.jsonl', [
                {'event': 'session', 'max_tokens': 1500000},
                {'event': 'dispatch_reserved', 'case_id': 'c00', 'operation': 'blind-00001', 'tokens': 4000 + overhead},
                {'event': 'result', 'case_id': 'c00', 'operation': 'blind-00001', 'tokens': 2100},
                {'event': 'dispatch_reserved', 'case_id': 'c00', 'operation': 'draft-00002', 'tokens': 999 + overhead},
                {'event': 'result', 'case_id': 'c00', 'operation': 'draft-00002', 'tokens': 50},
                {'event': 'dispatch_reserved', 'case_id': 'c01', 'operation': 'blind-00003', 'tokens': 4000 + overhead}])
            for index, usage in ((1, {'prompt_tokens': 2000, 'completion_tokens': 100}),
                                 (2, {'prompt_tokens': 40, 'completion_tokens': 10})):
                (folder / f'{index:05d}-request.json').write_text(json.dumps({'completion_limit': 2048}), encoding='utf-8')
                (folder / f'{index:05d}-response.json').write_text(json.dumps({'usage': usage}), encoding='utf-8')
            self.assertEqual([{'prompt_per_byte': .5, 'completion': 100}], stability.blind_observations(folder))
            (folder / '00001-response.json').write_text(json.dumps(
                {'usage': {'prompt_tokens': 2000, 'completion_tokens': 99}}), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '^INVALID_SESSION_LEDGER$'):
                stability.blind_observations(folder)


class BridgeContractTests(unittest.TestCase):
    def test_gateway_margin_mirrors_the_bridge_constant(self):
        source = Path(__file__).resolve().parents[3] / 'crates/soulcore/examples/replay_eval_bridge.rs'
        value = re.search(r'const GATEWAY_TOKEN_MARGIN: usize = ([0-9_]+);', source.read_text(encoding='utf-8'))
        self.assertEqual(int(value.group(1).replace('_', '')), stability.GATEWAY_TOKEN_MARGIN)

    def test_v0_operations_are_bridge_operations(self):
        source = Path(__file__).resolve().parents[3] / 'crates/soulcore/examples/replay_eval_bridge.rs'
        operations = set(re.findall(r'"(\w+)" => \(E1Purpose::', source.read_text(encoding='utf-8')))
        self.assertIn('blind', operations)
        self.assertLessEqual({operation for operation, _ in stability.V0_STEPS}, operations)

    def test_every_operation_the_runner_sends_is_a_bridge_operation(self):
        # The fakes answer whatever name the caller uses; only the bridge source says which names dispatch.
        here = Path(__file__).resolve().parent
        source = here.parents[2] / 'crates/soulcore/examples/replay_eval_bridge.rs'
        operations = set(re.findall(r'"(\w+)" => \(E1Purpose::', source.read_text(encoding='utf-8')))

        def sent(name):
            calls = [node for node in ast.walk(ast.parse((here / name).read_text(encoding='utf-8')))
                     if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'call']
            # A name that is not a literal cannot be read here, so it fails instead of passing unseen.
            self.assertTrue(all(isinstance(call.args[1], ast.Constant) for call in calls), name)
            return {call.args[1].value for call in calls}

        self.assertIn('verify', sent('evaluation.py'))
        self.assertEqual({'blind'}, sent('stability.py'))
        self.assertLessEqual(sent('evaluation.py'), operations)

    def test_a_preparation_request_carries_the_dispatch_request_fields(self):
        captured = []

        def invoke(bridge, request, dispatch):
            captured.append(request)
            return ({'ok': True, 'text': '{"human":"A"}', 'scoreable': True,
                     'usage': {'prompt_tokens': 1, 'completion_tokens': 1}} if dispatch
                    else {'ok': True, 'reservation_tokens': 100})

        with tempfile.TemporaryDirectory() as temp, patch.object(run.Bridge, 'invoke', invoke):
            folder = Path(temp)
            bridge = run.Bridge('unused', Budget(1000, folder / 'ledger.jsonl'), folder,
                                synthetic_endpoint='http://127.0.0.1:9', identifiers={'names': ['合成甲'], 'accounts': []})
            bridge.call({'case_id': 'c'}, 'verify', {'claims': []})
            prepared = stability.prepare_request(bridge, 'verify', {'claims': []})
        self.assertEqual({k: v for k, v in captured[0].items() if k != 'id'},
                         {k: v for k, v in prepared.items() if k != 'id'})

    def test_d4_bridge_refuses_a_dispatch_before_writing_anything(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            bridge = run.Bridge('unused', stability.PrepareOnly(), folder, synthetic_endpoint='http://127.0.0.1:9')
            with patch.object(run.Bridge, 'invoke') as invoke, self.assertRaises(StopRun):
                bridge.call({'case_id': 'c'}, 'blind', {'A': '合成甲', 'B': '合成乙'})
            invoke.assert_not_called()
            self.assertEqual([], list(folder.iterdir()))


class StageCommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lab = self.root / 'lab'
        self.lab.mkdir()
        _, cases, history = synthetic_sets(self.lab, name='reply-sets')
        synthetic_source(self.lab, cases, history)
        self.identifiers = self.root / 'identifiers.json'
        self.identifiers.write_text(json.dumps({'names': [], 'accounts': []}), encoding='utf-8')
        self.pick, self.dispatched, outer = actual_reply, [], self
        self.usage = {'prompt_tokens': 4000, 'completion_tokens': 900}

        def invoke(bridge, request, dispatch):
            if not dispatch:
                return {'ok': True, 'reservation_tokens': 70000, 'completion_limit': 2048}
            outer.dispatched.append(request['material'])
            return {'ok': True, 'text': json.dumps({'human': outer.pick(request['material'])}), 'scoreable': True,
                    'usage': outer.usage}

        for patcher in (patch('stability.LAB', self.lab), patch.object(run.Bridge, 'invoke', invoke)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def stage(self, stage, session, *extra):
        stderr, stdout = io.StringIO(), io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(stdout):
            code = stability.main(['--stage', stage, '--session-dir', str(self.lab / session), '--bridge', 'unused',
                                   '--endpoint', 'https://api.xhh.cloudns.be/v1', '--identifiers', str(self.identifiers),
                                   '--max-tokens', '1500000', *extra])
        self.stdout = stdout.getvalue()
        return code, stderr.getvalue()

    def ledger(self, session):
        return [json.loads(line) for line in (self.lab / session / 'ledger.jsonl').read_text(encoding='utf-8').splitlines()]

    def snapshot(self, session):
        return {path.name: path.read_text(encoding='utf-8') for path in (self.lab / session).iterdir()}

    def completion(self, session):
        return json.loads((self.lab / session / 'completion.json').read_text(encoding='utf-8'))

    def test_d1_to_d4_share_one_session_ledger_and_d4_never_dispatches(self):
        summaries = {}
        for stage in ('D1', 'D2', 'D3', 'D4'):
            with self.subTest(stage=stage):
                self.assertEqual((0, ''), self.stage(stage, 'calibration-03-r2'))
                summaries[stage] = json.loads(self.stdout)
        d1 = json.loads((self.lab / 'calibration-03-r2' / 'D1.json').read_text(encoding='utf-8'))
        self.assertIsInstance(d1['sampling_noise_flag'], bool)
        self.assertIs(d1['sampling_noise_flag'], summaries['D1']['sampling_noise_flag'])
        self.assertEqual({'p_a'}, {row['contact_id'] for row in d1['rows']})
        for name, text in self.snapshot('calibration-03-r2').items():
            with self.subTest(file=name):
                self.assertNotIn('contact_hash', text)
                self.assertNotIn('f' * 64, text)
        self.assertEqual((True, True), (summaries['D2']['passed'], summaries['D4']['passed']))
        self.assertEqual(240, len(self.dispatched))
        ledger = self.ledger('calibration-03-r2')
        self.assertEqual({'event': 'session', 'max_tokens': 1500000}, ledger[0])
        self.assertEqual([f'blind-{i:05d}' for i in range(1, 241)],
                         [e['operation'] for e in ledger if e['event'] == 'dispatch_reserved'])
        self.assertEqual(240 * 4900, sum(e['tokens'] for e in ledger if e['event'] == 'result'))
        report = json.loads((self.lab / 'calibration-03-r2' / 'D4.json').read_text(encoding='utf-8'))
        self.assertEqual((True, 'calibration-03-r2', 0), (report['passed'], report['d2_session'], report['new_calls']))
        self.assertEqual(61, report['v0_budget_estimate']['cases'])
        completion = self.completion('calibration-03-r2')
        self.assertEqual(('completed', 'D4', 0), (completion['status'], completion['stage'], completion['new_calls']))
        self.assertNotIn('credential_source', completion)
        self.assertEqual({'tokens': 240 * 4900, 'reserved': 0, 'held': 0, 'max_tokens': 1500000, 'calls': 240,
                          'dispatches': 240, 'transport_failures': 0, 'consecutive_transport_failures': 0,
                          'stopped': False, 'stop_code': None}, completion['session']['ledger'])
        self.assertEqual(dict.fromkeys(('D1', 'D2', 'D3', 'D4'), 'completed'), completion['session']['stages'])
        self.assertEqual(completion['session']['ledger'], report['session_ledger'])
        before = self.snapshot('calibration-03-r2')
        for stage in ('D2', 'D4'):
            with self.subTest(repeated=stage):
                self.assertEqual((2, 'DIAGNOSTIC_STOPPED STAGE_ALREADY_STARTED\n'), self.stage(stage, 'calibration-03-r2'))
        self.assertEqual(before, self.snapshot('calibration-03-r2'))
        self.assertEqual(240, len(self.dispatched))

    def test_d3_takes_a_prior_d2_only_from_a_session_that_cannot_continue_and_only_once(self):
        self.assertEqual((0, ''), self.stage('D2', 'calibration-03-r2'))
        prior = str(self.lab / 'calibration-03-r2')
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED PRIOR_SESSION_STILL_USABLE\n'),
                         self.stage('D3', 'calibration-03-r3', '--prior-session', prior))
        self.assertFalse((self.lab / 'calibration-03-r3').exists())
        self.pick = lambda material: 'C'
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED DIAGNOSTIC_INPUT_OR_RESULT_INVALID\n'),
                         self.stage('D3', 'calibration-03-r2'))
        self.pick = actual_reply
        self.assertEqual((0, ''), self.stage('D3', 'calibration-03-r3', '--prior-session', prior))
        self.assertEqual((0, ''), self.stage('D4', 'calibration-03-r3'))
        self.assertEqual([f'blind-{i:05d}' for i in range(1, 121)],
                         [e['operation'] for e in self.ledger('calibration-03-r3') if e['event'] == 'dispatch_reserved'])
        for name in ('D3', 'D4'):
            report = json.loads((self.lab / 'calibration-03-r3' / f'{name}.json').read_text(encoding='utf-8'))
            self.assertEqual('calibration-03-r2', report['d2_session'])
        before = self.snapshot('calibration-03-r3')
        for stage in ('D1', 'D2'):
            with self.subTest(earlier=stage):
                self.assertEqual((2, 'DIAGNOSTIC_STOPPED STAGE_ORDER_REFUSED\n'), self.stage(stage, 'calibration-03-r3'))
        self.assertEqual(before, self.snapshot('calibration-03-r3'))
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED D3_ALREADY_COMPLETED\n'),
                         self.stage('D3', 'calibration-03-r4', '--prior-session', prior))
        self.assertFalse((self.lab / 'calibration-03-r4').exists())
        self.assertEqual(40 + 1 + 120, len(self.dispatched))

    @unittest.skipUnless(sys.platform == 'win32', 'directory junctions are a Windows feature')
    def test_the_completed_d3_scan_reads_nothing_through_a_junction_out_of_the_lab(self):
        import _winapi
        self.assertEqual((0, ''), self.stage('D2', 'calibration-03-r2'))
        self.pick = lambda material: 'C'
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED DIAGNOSTIC_INPUT_OR_RESULT_INVALID\n'),
                         self.stage('D3', 'calibration-03-r2'))
        self.pick = actual_reply
        outside = self.root / 'outside'
        outside.mkdir()
        (outside / 'D3.json').write_text('not json', encoding='utf-8')
        _winapi.CreateJunction(str(outside), str(self.lab / 'calibration-03-link'))
        self.assertEqual((0, ''), self.stage('D3', 'calibration-03-r3', '--prior-session',
                                             str(self.lab / 'calibration-03-r2')))

    def test_a_stage_stopped_outside_the_ledger_blocks_later_stages_of_its_session(self):
        self.pick = lambda material: 'C'
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED DIAGNOSTIC_INPUT_OR_RESULT_INVALID\n'),
                         self.stage('D1', 'calibration-03-r2'))
        self.assertNotIn('stop', [e['event'] for e in self.ledger('calibration-03-r2')])
        completion = self.completion('calibration-03-r2')
        self.assertEqual(('stopped', 'D1', 'DIAGNOSTIC_INPUT_OR_RESULT_INVALID'),
                         (completion['status'], completion['stage'], completion['code']))
        self.assertEqual({'D1': 'running'}, completion['session']['stages'])
        self.pick = actual_reply
        before = self.snapshot('calibration-03-r2')
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED SESSION_ALREADY_STOPPED\n'), self.stage('D2', 'calibration-03-r2'))
        self.assertEqual((before, 1), (self.snapshot('calibration-03-r2'), len(self.dispatched)))

    def test_an_interrupted_stage_leaves_no_completion_record_and_still_blocks_its_session(self):
        with patch('stability.choice', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.stage('D1', 'calibration-03-r2')
        self.assertFalse((self.lab / 'calibration-03-r2' / 'completion.json').exists())
        self.assertEqual(['session', 'dispatch_reserved', 'result'], [e['event'] for e in self.ledger('calibration-03-r2')])
        before = self.snapshot('calibration-03-r2')
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED SESSION_HAS_UNFINISHED_STAGE\n'), self.stage('D2', 'calibration-03-r2'))
        self.assertEqual((before, 1), (self.snapshot('calibration-03-r2'), len(self.dispatched)))

    def test_a_stage_stopped_before_its_first_request_still_closes_its_session(self):
        with patch('stability.select_d2', side_effect=ValueError('D2_SELECTION_SIZE_CHANGED')):
            self.assertEqual((2, 'DIAGNOSTIC_STOPPED D2_SELECTION_SIZE_CHANGED\n'), self.stage('D2', 'calibration-03-r2'))
        self.assertEqual([{'event': 'session', 'max_tokens': 1500000}], self.ledger('calibration-03-r2'))
        completion = self.completion('calibration-03-r2')
        self.assertEqual(('stopped', 'D2_SELECTION_SIZE_CHANGED', {}),
                         (completion['status'], completion['code'], completion['session']['stages']))
        before = self.snapshot('calibration-03-r2')
        for stage in ('D1', 'D2', 'D3'):
            with self.subTest(stage=stage):
                self.assertEqual((2, 'DIAGNOSTIC_STOPPED SESSION_ALREADY_STOPPED\n'), self.stage(stage, 'calibration-03-r2'))
        self.assertEqual(before, self.snapshot('calibration-03-r2'))
        self.assertEqual([], self.dispatched)

    def test_a_session_closed_before_its_d3_sent_anything_lends_its_passed_d2(self):
        self.assertEqual((0, ''), self.stage('D2', 'calibration-03-r2'))
        with patch('stability.d3_pairs', side_effect=ValueError('D3_SOURCE_MISMATCH')):
            self.assertEqual((2, 'DIAGNOSTIC_STOPPED D3_SOURCE_MISMATCH\n'), self.stage('D3', 'calibration-03-r2'))
        self.assertEqual({'D2': 'completed'}, self.completion('calibration-03-r2')['session']['stages'])
        before = self.snapshot('calibration-03-r2')
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED SESSION_ALREADY_STOPPED\n'), self.stage('D3', 'calibration-03-r2'))
        self.assertEqual(before, self.snapshot('calibration-03-r2'))
        self.assertEqual((0, ''), self.stage('D3', 'calibration-03-r3', '--prior-session',
                                             str(self.lab / 'calibration-03-r2')))
        self.assertEqual(40 + 120, len(self.dispatched))

    def test_a_stopped_d4_can_run_again_because_it_never_dispatches(self):
        for stage in ('D2', 'D3'):
            self.assertEqual((0, ''), self.stage(stage, 'calibration-03-r2'))
        with patch('stability.v0_budget', side_effect=StopRun('PREPARATION_REFUSED')):
            self.assertEqual((2, 'DIAGNOSTIC_STOPPED PREPARATION_REFUSED\n'), self.stage('D4', 'calibration-03-r2'))
        self.assertEqual(('stopped', 'D4'), tuple(self.completion('calibration-03-r2')[k] for k in ('status', 'stage')))
        self.assertFalse((self.lab / 'calibration-03-r2' / 'D4.json').exists())
        self.assertEqual((0, ''), self.stage('D4', 'calibration-03-r2'))
        self.assertEqual(('completed', 'D4'), tuple(self.completion('calibration-03-r2')[k] for k in ('status', 'stage')))
        self.assertEqual(160, len(self.dispatched))

    def test_usage_above_a_reservation_closes_the_session_but_keeps_its_totals_and_lends_its_d2(self):
        self.assertEqual((0, ''), self.stage('D2', 'calibration-03-r2'))
        self.usage = {'prompt_tokens': 70000, 'completion_tokens': 1}
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED USAGE_EXCEEDED_RESERVATION\n'), self.stage('D3', 'calibration-03-r2'))
        session = self.completion('calibration-03-r2')['session']
        self.assertEqual({'tokens': 40 * 4900 + 70001, 'reserved': 0, 'held': 0, 'max_tokens': 1500000, 'calls': 41,
                          'dispatches': 41, 'transport_failures': 0, 'consecutive_transport_failures': 0,
                          'stopped': True, 'stop_code': 'USAGE_EXCEEDED_RESERVATION'}, session['ledger'])
        self.assertEqual({'D2': 'completed', 'D3': 'running'}, session['stages'])
        self.usage = {'prompt_tokens': 4000, 'completion_tokens': 900}
        self.assertEqual((0, ''), self.stage('D3', 'calibration-03-r3', '--prior-session',
                                             str(self.lab / 'calibration-03-r2')))
        self.assertEqual(40 + 1 + 120, len(self.dispatched))

    def test_a_refused_location_gets_no_file(self):
        outside = self.root / 'calibration-03-outside'
        outside.mkdir()
        for folder in (self.lab / 'calibration-02', outside):
            with self.subTest(folder=folder.name):
                before = sorted(path.name for path in folder.iterdir())
                self.assertEqual((2, 'DIAGNOSTIC_STOPPED DIAGNOSTIC_RUN_LOCATION_REFUSED\n'), self.stage('D2', folder))
                self.assertEqual(before, sorted(path.name for path in folder.iterdir()))
        self.assertEqual([], self.dispatched)

    def test_d4_follows_only_a_recorded_d2_session_inside_the_lab(self):
        session = self.lab / 'calibration-03-r7'
        session.mkdir()
        write_jsonl(session / 'ledger.jsonl', [{'event': 'session', 'max_tokens': 1500000}])
        for d2_session, code in (('../outside', 'DIAGNOSTIC_RUN_LOCATION_REFUSED'), (None, 'D2_REPORT_MISSING'),
                                 ('calibration-03-r8', 'D2_REPORT_MISSING')):
            with self.subTest(d2_session=d2_session):
                (session / 'D3.json').write_text(json.dumps(d3_report(d3_rows(18, 6, 6), d2_session=d2_session)),
                                                 encoding='utf-8')
                self.assertEqual((2, f'DIAGNOSTIC_STOPPED {code}\n'), self.stage('D4', 'calibration-03-r7'))
                self.assertFalse((session / 'D4.json').exists())

    def test_prior_session_is_for_d3_only_and_must_be_another_diagnostic_session(self):
        self.assertEqual((0, ''), self.stage('D2', 'calibration-03-r2'))
        prior = str(self.lab / 'calibration-03-r2')
        for stage in ('D1', 'D2', 'D4'):
            with self.subTest(stage=stage):
                self.assertEqual((2, 'DIAGNOSTIC_STOPPED PRIOR_SESSION_NOT_USED\n'),
                                 self.stage(stage, 'calibration-03-r5', '--prior-session', prior))
        outside = self.root / 'calibration-03-outside'
        outside.mkdir()
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED DIAGNOSTIC_RUN_LOCATION_REFUSED\n'),
                         self.stage('D3', 'calibration-03-r5', '--prior-session', str(outside)))
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED PRIOR_SESSION_REFUSED\n'),
                         self.stage('D3', 'calibration-03-r2', '--prior-session', prior))
        (self.lab / 'calibration-03-r6').mkdir()
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED PRIOR_SESSION_NOT_USED\n'),
                         self.stage('D3', 'calibration-03-r2', '--prior-session', str(self.lab / 'calibration-03-r6')))
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED D2_REPORT_MISSING\n'), self.stage('D3', 'calibration-03-r5'))
        self.assertFalse((self.lab / 'calibration-03-r5').exists())
        self.assertEqual(40, len(self.dispatched))

    def test_a_stopped_or_unsettled_session_refuses_the_next_stage_with_its_code(self):
        for name, tail, code in (('calibration-03-stopped', {'event': 'stop', 'code': 'TRANSPORT_FAILED'},
                                  'SESSION_ALREADY_STOPPED'),
                                 ('calibration-03-unsettled', {'event': 'dispatch_reserved', 'case_id': 'c00',
                                                               'operation': 'blind-00001', 'tokens': 70000},
                                  'SESSION_HAS_UNSETTLED_REQUEST')):
            with self.subTest(code=code):
                (self.lab / name).mkdir()
                write_jsonl(self.lab / name / 'ledger.jsonl', [{'event': 'session', 'max_tokens': 1500000}, tail])
                before = self.snapshot(name)
                self.assertEqual((2, f'DIAGNOSTIC_STOPPED {code}\n'), self.stage('D2', name))
                self.assertEqual(before, self.snapshot(name))
        self.assertEqual([], self.dispatched)

    def test_a_failed_d2_blocks_d3_and_d4_needs_a_completed_d3(self):
        self.pick = assistant_sentence
        self.assertEqual((0, ''), self.stage('D2', 'calibration-03-r2'))
        self.assertFalse(json.loads((self.lab / 'calibration-03-r2' / 'D2.json').read_text(encoding='utf-8'))['passed'])
        events = len(self.ledger('calibration-03-r2'))
        completion = (self.lab / 'calibration-03-r2' / 'completion.json').read_text(encoding='utf-8')
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED D2_NOT_PASSED\n'), self.stage('D3', 'calibration-03-r2'))
        self.assertEqual((2, 'DIAGNOSTIC_STOPPED D3_NOT_COMPLETED\n'), self.stage('D4', 'calibration-03-r2'))
        self.assertEqual(events, len(self.ledger('calibration-03-r2')))
        self.assertEqual(completion, (self.lab / 'calibration-03-r2' / 'completion.json').read_text(encoding='utf-8'))
        self.assertFalse((self.lab / 'calibration-03-r2' / 'D4.json').exists())
        self.assertEqual(40, len(self.dispatched))


if __name__=='__main__':unittest.main()
