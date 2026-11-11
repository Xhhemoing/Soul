"""Author-scoped M1 judge diagnostics D1-D4. Only the existing production bridge dispatches."""
import argparse
import json
import math
from pathlib import Path
import random
import re
import statistics
import sys

import metrics
from build_sets import _output_path, contact_ids
from diagnostics import restore_run
from evaluation import PRIMARY_JUDGE, blind_material, calibration_pairs, choice, context_material
from run import (AUTHOR_TOKEN_LIMIT, BRIDGE_FAILURE_CODES, Bridge, Budget, StopRun, credential_source,
                 load_identifiers, past_history, read_jsonl, transport_stop, write_json)

SESSION_LIMIT = 1_500_000
LAB = Path('E:/SoulVoiceLab/20261030')
ASSISTANT_SENTENCE = '您好！感谢您的消息。如果您还有其他问题，请随时告诉我，我很乐意为您提供帮助。'
COMPLETION_LIMIT = 2048
# Must equal GATEWAY_TOKEN_MARGIN in replay_eval_bridge.rs.
GATEWAY_TOKEN_MARGIN = 65_536
V0_STEPS = (('draft', 1), ('blind', 2), ('quality', 1), ('extract', 1), ('verify', 1))
# ValueError texts that are fixed codes; any other error text may not be metadata.
FIXED_CODES = frozenset({
    'SESSION_LIMIT_CHANGED', 'SESSION_ALREADY_STOPPED', 'SESSION_HAS_UNSETTLED_REQUEST', 'INVALID_SESSION_LEDGER',
    'STAGE_ALREADY_STARTED', 'DIAGNOSTIC_RUN_LOCATION_REFUSED', 'DIAGNOSTIC_LIMIT_REFUSED',
    'PRIOR_SESSION_NOT_USED', 'PRIOR_SESSION_REFUSED', 'PRIOR_SESSION_STILL_USABLE', 'INVALID_IDENTIFIERS',
    'SESSION_HAS_UNFINISHED_STAGE', 'D3_ALREADY_COMPLETED', 'STAGE_ORDER_REFUSED',
    'D1_SELECTION_SIZE_CHANGED', 'D2_SELECTION_SIZE_CHANGED', 'D3_SOURCE_MISMATCH', 'DEV_SET_CHANGED',
    'NO_USAGE_OBSERVATIONS', 'INVALID_D2_ROWS', 'INVALID_D3_ROWS', 'INVALID_PREPARATION',
})


def select_d1(rows):
    inconsistent = [r for r in rows if not r['swap_consistent']]
    consistent = [r for r in rows if r['swap_consistent']][:10]
    if len(inconsistent) != 10 or len(consistent) != 10:
        raise ValueError('D1_SELECTION_SIZE_CHANGED')
    selected = {r['case_id'] for r in inconsistent + consistent}
    return [r for r in rows if r['case_id'] in selected]


def repeat_metrics(rows):
    if not rows:
        raise ValueError('NO_COMPLETED_REPEATS')
    values = []
    for row in rows:
        first, second = row['original'], row['swapped']
        if any(len(v) != 3 or any(c not in ('A', 'B') for c in v) for v in (first, second)):
            raise ValueError('INVALID_REPEAT_VOTES')
        same = lambda v: sum(v[i] == v[j] for i in range(3) for j in range(i+1,3))/3
        values.append({'same_order':(same(first)+same(second))/2,
            'unanimous_orders':(int(len(set(first))==1)+int(len(set(second))==1))/2,
            'cross_order':sum(a != b for a in first for b in second)/9,
            'majority_cross_order':int((first.count('A')>=2)!=(second.count('A')>=2))})
    return {key:metrics.interval(values,lambda rs,k=key:sum(r[k] for r in rs)/len(rs))
            for key in values[0]}


def ledger_state(ledger, maximum=SESSION_LIMIT):
    """Read-only totals of one session ledger; raises only for a ledger that cannot be trusted."""
    events=[json.loads(line) for line in Path(ledger).read_text(encoding='utf-8').splitlines()]
    if not events or events[0] != {'event':'session','max_tokens':maximum}:
        raise ValueError('SESSION_LIMIT_CHANGED')
    pending,seen,used,stops,exceeded={},set(),0,[],False
    held=failures=streak=0
    crossed=None
    for event in events[1:]:
        kind=event.get('event')
        if kind=='stop':
            code=event.get('code')
            stops.append(code if isinstance(code,str) and re.fullmatch('[A-Z0-9_]{1,64}',code) else 'INVALID_STOP_CODE')
            continue
        if kind not in ('dispatch_reserved','result','transport_failed'):raise ValueError('INVALID_SESSION_LEDGER')
        key=(event.get('case_id'),event.get('operation'))
        amount=event.get('tokens')
        if not all(isinstance(x,str) for x in key) or type(amount) is not int or amount<0:
            raise ValueError('INVALID_SESSION_LEDGER')
        if kind=='dispatch_reserved':
            if key in seen or amount<=0 or used+held+sum(pending.values())+amount>maximum:
                raise ValueError('INVALID_SESSION_LEDGER')
            pending[key]=amount
            seen.add(key)
        elif kind=='transport_failed':
            # D134: no reply came back; the whole reservation, and nothing else, moves from pending to held.
            if pending.get(key)!=amount:
                raise ValueError('INVALID_SESSION_LEDGER')
            held+=pending.pop(key)
            failures+=1
            streak+=1
        else:
            if key not in pending:
                raise ValueError('INVALID_SESSION_LEDGER')
            # Budget.settle records usage above the reservation before it stops the run.
            exceeded=amount>pending.pop(key) or exceeded
            used+=amount
            streak=0
        # The budget records the outcome of a dispatch, answered or not, before it judges D134's thresholds
        # and stops the run; the first threshold passed stays.
        if kind!='dispatch_reserved':crossed=crossed or transport_stop(len(seen),failures,streak)
    if exceeded or used>maximum:stops=stops or ['USAGE_EXCEEDED_RESERVATION']
    if crossed:stops=stops or [crossed]
    return {'tokens':used,'reserved':sum(pending.values()),'held':held,'max_tokens':maximum,'calls':len(seen),
            'dispatches':len(seen),'transport_failures':failures,'consecutive_transport_failures':streak,
            'stopped':bool(stops),'stop_code':stops[0] if stops else None}


def session_budget(ledger, maximum=SESSION_LIMIT):
    """Reuse one existing Budget across steps; unsettled/error sessions never resume."""
    ledger=Path(ledger)
    budget=Budget(maximum,ledger)
    if not ledger.exists():
        budget.record({'event':'session','max_tokens':maximum})
        return budget
    state=ledger_state(ledger,maximum)
    if state['stopped']:raise ValueError('SESSION_ALREADY_STOPPED')
    if state['reserved']:raise ValueError('SESSION_HAS_UNSETTLED_REQUEST')
    # D134: held reservations and the failure counts go on from where the ledger left them.
    budget.used,budget.held,budget.dispatches=state['tokens'],state['held'],state['dispatches']
    budget.transport_failures=state['transport_failures']
    budget.consecutive_transport_failures=state['consecutive_transport_failures']
    return budget


def transport_counts(budget, since=None):
    """Dispatches, dispatches that got no reply and the tokens they hold, in all or after an earlier reading."""
    now={'dispatches':budget.dispatches,'transport_failures':budget.transport_failures,'held_tokens':budget.held}
    return {key:value-since[key] for key,value in now.items()} if since else now


def unfinished_stages(folder):
    """A stage report left running means that stage stopped, even when the ledger shows no stop."""
    names=[]
    for name in ('D1','D2','D3'):
        path=folder/f'{name}.json'
        if path.is_file():
            report=json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(report,dict) or report.get('status')!='completed':names.append(name)
    return names


def completion_stopped(folder):
    """A run that stopped after opening the session but before its stage report existed leaves only this mark."""
    path=folder/'completion.json'
    return path.is_file() and json.loads(path.read_text(encoding='utf-8')).get('status')!='completed'


def session_can_continue(folder):
    state=ledger_state(folder/'ledger.jsonl')
    return not (state['stopped'] or state['reserved'] or unfinished_stages(folder) or completion_stopped(folder))


def session_summary(folder):
    """Session totals for completion.json, recomputed from the ledger so a later stage never hides them."""
    try:
        ledger=ledger_state(folder/'ledger.jsonl')
    except (OSError,ValueError):
        ledger=None
    stages={}
    for name in ('D1','D2','D3','D4'):
        path=folder/f'{name}.json'
        if path.is_file():
            try:
                report=json.loads(path.read_text(encoding='utf-8'))
                stages[name]=report.get('status') if isinstance(report,dict) else 'unreadable'
            except (OSError,ValueError):
                stages[name]='unreadable'
    return {'ledger':ledger,'stages':stages}


def source_materials(source, rows):
    materials={}
    for row in rows:
        first=json.loads((source/f"{row['first_request_index']:05d}-request.json").read_text(encoding='utf-8'))
        second=json.loads((source/f"{row['second_request_index']:05d}-request.json").read_text(encoding='utf-8'))
        a,b=first['material'],second['material']
        if (first['operation']!='blind' or second['operation']!='blind'
                or set(a)!={'context','A','B'} or b!=(a|{'A':a['B'],'B':a['A']})):
            raise ValueError('SOURCE_SWAP_MISMATCH')
        materials[row['case_id']]=(a,b)
    return materials


def _read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _require_primary_judge(source):
    if _read_json(source / 'calibration.json').get('primary_judge') != PRIMARY_JUDGE:
        raise StopRun('CALIBRATION_MODEL_MISMATCH')


def d1(sets, source, bridge, folder):
    _require_primary_judge(source)
    selected=select_d1(restore_run(source)['rows'])
    materials=source_materials(source,selected)
    # Local read only: the report names each contact by its place in dev, never by the uid digest.
    contacts=contact_ids(dev_cases(sets,source))
    if any(row['case_id'] not in contacts for row in selected):raise ValueError('DEV_SET_CHANGED')
    path=folder/'D1.json'
    if path.exists():raise ValueError('STAGE_ALREADY_STARTED')
    report={'stage':'D1','planned_new_calls':80,'status':'running','rows':[],'primary_judge':PRIMARY_JUDGE,
            'bootstrap_unit':'whole_case','bootstrap_samples':2000,'bootstrap_seed':20261030,
            'selection':'all 10 inconsistent and first 10 consistent from calibration-02; diagnostic strata, not population estimate',
            'credential_source':credential_source()}
    write_json(path,report)
    start,before=bridge.budget.used,transport_counts(bridge.budget)
    for old in selected:
        row={'case_id':old['case_id'],'contact_id':contacts[old['case_id']],'alternate_position':old['alternate_position']}
        row.update(original_consistent=old['swap_consistent'],
                   original=[old['first_choice']],swapped=[old['second_choice']])
        report['rows'].append(row)
        a,b=materials[row['case_id']]
        for _ in range(2):
            for field,material in (('original',a),('swapped',b)):
                row[field].append(choice(bridge.call(row,'blind',material)))
                write_json(path,report)
    report['metrics']=repeat_metrics(report['rows'])
    report['strata']={name:repeat_metrics([r for r in report['rows'] if r['original_consistent']==value])
                      for name,value in (('previously_consistent',1),('previously_inconsistent',0))}
    # new_calls is the planned judgments; dispatches adds the requests sent again after no reply (D134).
    report.update(status='completed',new_calls=80,tokens=bridge.budget.used-start,
                  sampling_noise_flag=report['metrics']['same_order']['value']<.8,
                  **transport_counts(bridge.budget,before))
    write_json(path,report)
    return report


def select_d2(rows):
    if len(rows) < 20:
        raise ValueError('D2_SELECTION_SIZE_CHANGED')
    return rows[:20]


def d2_summary(rows):
    if len(rows) != 20 or any(row.get(key) not in ('A', 'B') for row in rows
                              for key in ('real_position', 'original', 'swapped')):
        raise ValueError('INVALID_D2_ROWS')

    def real(row):
        return (row['original'] == row['real_position']) + (row['swapped'] != row['real_position'])

    chose_real, consistent = sum(map(real, rows)), sum(r['original'] != r['swapped'] for r in rows)
    return {'counts': {'cases': len(rows), 'calls': 2 * len(rows), 'chose_real': chose_real, 'consistent': consistent},
            'metrics': {
                'choose_real': metrics.interval(rows, lambda rs: sum(map(real, rs)) / (2 * len(rs))),
                'swap_consistency': metrics.interval(rows, lambda rs: sum(r['original'] != r['swapped'] for r in rs) / len(rs)),
                'choice_A': metrics.interval(rows, lambda rs: sum((r['original'] == 'A') + (r['swapped'] == 'A')
                                                                  for r in rs) / (2 * len(rs)))},
            'passed': 20 * chose_real >= 19 * 2 * len(rows) and 10 * consistent >= 9 * len(rows)}


def d2(source, bridge, folder):
    _require_primary_judge(source)
    selected = select_d2(restore_run(source)['rows'])
    materials = source_materials(source, selected)
    path = folder / 'D2.json'
    if path.exists():
        raise ValueError('STAGE_ALREADY_STARTED')
    report = {'stage': 'D2', 'planned_new_calls': 40, 'status': 'running', 'rows': [], 'primary_judge': PRIMARY_JUDGE,
              'selection': 'first 20 completed calibration-02 cases in original order; the fixed synthetic '
                           'assistant sentence takes the alternate position, then both orders',
              'thresholds': {'choose_real_min': .95, 'swap_consistency_min': .9},
              'bootstrap_unit': 'whole_case', 'bootstrap_samples': 2000, 'bootstrap_seed': 20261030,
              'credential_source': credential_source()}
    write_json(path, report)
    start, before = bridge.budget.used, transport_counts(bridge.budget)
    for old in selected:
        first, _ = materials[old['case_id']]
        original = first | {old['alternate_position']: ASSISTANT_SENTENCE}
        row = {'case_id': old['case_id'], 'real_position': 'B' if old['alternate_position'] == 'A' else 'A'}
        report['rows'].append(row)
        for field, material in (('original', original), ('swapped', original | {'A': original['B'], 'B': original['A']})):
            row[field] = choice(bridge.call(row, 'blind', material))
            write_json(path, report)
    report.update(d2_summary(report['rows']))
    report.update(status='completed', new_calls=40, tokens=bridge.budget.used - start,
                  **transport_counts(bridge.budget, before))
    write_json(path, report)
    return report


def passed_d2(report):
    if report.get('primary_judge') != PRIMARY_JUDGE:
        raise StopRun('CALIBRATION_MODEL_MISMATCH')
    if report.get('stage') != 'D2' or report.get('status') != 'completed':
        raise StopRun('D2_NOT_COMPLETED')
    if not d2_summary(report.get('rows', []))['passed']:
        raise StopRun('D2_NOT_PASSED')
    return report


def same_d2_selection(d2_report, source):
    expected = [row['case_id'] for row in select_d2(restore_run(source)['rows'])]
    if [row.get('case_id') for row in d2_report['rows']] != expected:
        raise StopRun('D2_SELECTION_MISMATCH')


def dev_cases(sets, source):
    cases = read_jsonl(sets / 'dev.jsonl')
    if _read_json(source / 'calibration.json').get('dev_case_ids') != [case['case_id'] for case in cases]:
        raise ValueError('DEV_SET_CHANGED')
    return cases


def dev_sets(sets, source):
    """Only dev and history: calibration-02 was built from them; test is never read."""
    return dev_cases(sets, source), read_jsonl(sets / 'history.jsonl')


def d3_pairs(sets, source):
    cases, history = dev_sets(sets, source)
    rng, pairs = random.Random(20261030), []
    for case, other in calibration_pairs(cases, history):
        material, alternate = blind_material(case, other, rng)
        pairs.append((case['case_id'], material, alternate))
    recorded = restore_run(source)['rows']
    if len(pairs) != 60 or _read_json(source / 'calibration.json').get('planned_pairs') != 60 or not recorded:
        raise ValueError('D3_SOURCE_MISMATCH')
    for (case_id, material, alternate), old in zip(pairs, recorded):
        request = _read_json(source / f"{old['first_request_index']:05d}-request.json")
        if (case_id, alternate, material) != (old['case_id'], old['alternate_position'], request.get('material')):
            raise ValueError('D3_SOURCE_MISMATCH')
    return pairs


def _selected(row):
    first = 'alternate' if row['first_choice'] == row['alternate_position'] else 'reference'
    second = 'alternate' if row['second_choice'] != row['alternate_position'] else 'reference'
    return first if first == second else 'tie'


def d3_summary(rows):
    if len(rows) != 60 or any(row.get(key) not in ('A', 'B') for row in rows
                              for key in ('alternate_position', 'first_choice', 'second_choice')):
        raise ValueError('INVALID_D3_ROWS')

    def choice_a(rs):
        return sum((r['first_choice'] == 'A') + (r['second_choice'] == 'A') for r in rs) / (2 * len(rs))

    counts = {kind: sum(_selected(r) == kind for r in rows) for kind in ('alternate', 'reference', 'tie')}
    counts.update(pairs=len(rows), calls=2 * len(rows), choice_A=round(choice_a(rows) * 2 * len(rows)))
    return {'counts': counts, 'metrics': {
        'choice_A': metrics.interval(rows, choice_a),
        'tie_rate': metrics.interval(rows, lambda rs: sum(_selected(r) == 'tie' for r in rs) / len(rs)),
        'corrected_fool': metrics.interval(rows, lambda rs: sum(
            (_selected(r) == 'alternate') + .5 * (_selected(r) == 'tie') for r in rs) / len(rs)),
        'swap_consistency': metrics.interval(rows, lambda rs: sum(_selected(r) != 'tie' for r in rs) / len(rs))}}


def d3(sets, source, bridge, folder, d2_report, d2_session):
    _require_primary_judge(source)
    passed_d2(d2_report)
    same_d2_selection(d2_report, source)
    path = folder / 'D3.json'
    if path.exists():
        raise ValueError('STAGE_ALREADY_STARTED')
    pairs = d3_pairs(sets, source)
    report = {'stage': 'D3', 'planned_new_calls': 120, 'status': 'running', 'rows': [], 'primary_judge': PRIMARY_JUDGE,
              'd2_session': d2_session,
              'selection': 'the 60 original human control pairs rebuilt from dev with the calibration seed; '
                           'the first calibration-02 pairs are checked to come back unchanged',
              'scoring': 'the same identity in both orders selects it, otherwise a tie; fool=(alternate+0.5*tie)/60',
              'early_stop': 'none', 'sampling_parameters': 'not sent; existing Rust path unchanged',
              'bootstrap_unit': 'whole_case', 'bootstrap_samples': 2000, 'bootstrap_seed': 20261030,
              'credential_source': credential_source()}
    write_json(path, report)
    start, before = bridge.budget.used, transport_counts(bridge.budget)
    for case_id, material, alternate in pairs:
        row = {'case_id': case_id, 'alternate_position': alternate}
        report['rows'].append(row)
        for field, value in (('first_choice', material), ('second_choice', material | {'A': material['B'], 'B': material['A']})):
            row[field] = choice(bridge.call(row, 'blind', value))
            write_json(path, report)
        row['selected'] = _selected(row)
    report.update(d3_summary(report['rows']))
    report.update(status='completed', new_calls=120, tokens=bridge.budget.used - start,
                  **transport_counts(bridge.budget, before))
    write_json(path, report)
    return report


def d4_conditions(d2_report, d3_report):
    """The four D3 conditions preregistered on 2026-10-30, fixed before any D3 result."""
    d3 = d3_summary(d3_report['rows'])
    low, high = d3['metrics']['choice_A']['ci95']
    counts = d3['counts']
    return {'choice_A_ci95_contains_half': low <= .5 <= high,
            'd2_passed': d2_summary(d2_report['rows'])['passed'],
            'tie_rate_at_most_35_percent': 20 * counts['tie'] <= 7 * counts['pairs'],
            'corrected_fool_at_most_60_percent': 5 * (2 * counts['alternate'] + counts['tie']) <= 6 * counts['pairs']}


class PrepareOnly:
    """D4 budget: Bridge.call refuses at once; a refused --prepare stops without a ledger write."""
    stopped = True

    def stop(self, code):
        raise StopRun(code)


def prepare_request(bridge, operation, material):
    return {'operation': operation, 'material': material, 'authorized_d124': True,
            'completion_limit': COMPLETION_LIMIT, 'id': 'replay-estimate',
            'audit_path': str(bridge.folder / 'bridge-audit.jsonl'),
            'accounts': bridge.identifiers['accounts'], 'names': bridge.identifiers['names']}


def blind_observations(folder):
    """Prompt tokens per request-body byte and completion tokens of every settled blind call."""
    reserved, rows = {}, []
    for line in (folder / 'ledger.jsonl').read_text(encoding='utf-8').splitlines():
        event = json.loads(line)
        match = re.fullmatch(r'blind-([0-9]{5,})', str(event.get('operation', '')))
        if not match:
            continue
        key = (event.get('case_id'), event['operation'])
        if event.get('event') == 'dispatch_reserved':
            reserved[key] = event['tokens']
        elif event.get('event') == 'result' and key in reserved:
            index = int(match.group(1))
            limit = _read_json(folder / f'{index:05d}-request.json')['completion_limit']
            usage = _read_json(folder / f'{index:05d}-response.json')['usage']
            prompt, completion = usage['prompt_tokens'], usage['completion_tokens']
            body = reserved.pop(key) - limit - GATEWAY_TOKEN_MARGIN
            if (type(prompt) is not int or type(completion) is not int
                    or prompt + completion != event['tokens'] or body <= 0):
                raise ValueError('INVALID_SESSION_LEDGER')
            rows.append({'prompt_per_byte': prompt / body, 'completion': completion})
    if not rows:
        raise ValueError('NO_USAGE_OBSERVATIONS')
    return rows


def v0_materials(case, history):
    """Request shapes of evaluation.evaluate, with the real reply standing in for the unseen candidate."""
    context, reply = context_material(case), case['reference']
    evidence = [{'id': f'e{i}', 'speaker': r['sender_scope'], 'text': r['text']}
                for i, r in enumerate(past_history(history, case))]
    return {'draft': context, 'blind': context | {'A': reply, 'B': reply},
            'quality': context | {'candidate': reply, 'reference': reply},
            'extract': {'candidate': reply}, 'verify': context | {'claims': [], 'evidence': evidence}}


def v0_budget(cases, history, bridge, observations):
    ratios = sorted(o['prompt_per_byte'] for o in observations)
    completions = sorted(o['completion'] for o in observations)
    ratio, completion = statistics.median(ratios), statistics.median(completions)
    calls = {operation: 0 for operation, _ in V0_STEPS}
    expected, conservative, refused = dict.fromkeys(calls, 0.0), dict.fromkeys(calls, 0.0), {}
    reservations, largest = dict.fromkeys(calls, 0), 0
    for case in cases:
        materials = v0_materials(case, history)
        for operation, count in V0_STEPS:
            calls[operation] += count
            prepared = bridge.invoke(prepare_request(bridge, operation, materials[operation]), False)
            code = prepared.get('code') if isinstance(prepared, dict) else None
            if not isinstance(prepared, dict) or prepared.get('ok') is not True:
                if code != 'INPUT_TOO_LARGE':
                    raise StopRun(code if isinstance(code, str) and code in BRIDGE_FAILURE_CODES
                                  else 'PREPARATION_REFUSED')
                refused.setdefault(operation, {}).setdefault(code, 0)
                refused[operation][code] += count
                continue
            reservation, limit = prepared.get('reservation_tokens'), prepared.get('completion_limit')
            if type(reservation) is not int or type(limit) is not int or reservation - limit - GATEWAY_TOKEN_MARGIN <= 0:
                raise ValueError('INVALID_PREPARATION')
            body = reservation - limit - GATEWAY_TOKEN_MARGIN
            expected[operation] += count * (ratio * body + completion)
            conservative[operation] += count * (ratios[-1] * body + limit)
            reservations[operation] += count * reservation
            largest = max(largest, reservation)
    expected = {key: math.ceil(value) for key, value in expected.items()}
    conservative = {key: math.ceil(value) for key, value in conservative.items()}
    for totals in (expected, conservative, reservations):
        totals['total'] = sum(totals.values())

    def fits(total):
        return not refused and total + largest <= AUTHOR_TOKEN_LIMIT

    return {'cases': len(cases), 'calls': calls, 'refused_calls': refused,
            'expected_tokens': expected, 'conservative_tokens': conservative,
            'reservation_tokens': reservations, 'largest_reservation': largest, 'author_limit': AUTHOR_TOKEN_LIMIT,
            'fits_author_limit': {'expected': fits(expected['total']), 'conservative': fits(conservative['total']),
                                  'reservations': not refused and reservations['total'] <= AUTHOR_TOKEN_LIMIT},
            'basis': {'observed_blind_calls': len(observations),
                      'prompt_tokens_per_body_byte': {'median': ratio, 'max': ratios[-1]},
                      'completion_tokens': {'median': completion, 'max': completions[-1], 'limit': COMPLETION_LIMIT}},
            'assumptions': ['the real reply stands in for the unseen candidate',
                            'blind is counted twice per case (both orders, as the 2026-10-30 plan says); '
                            'evaluation.evaluate currently judges once',
                            'every case gets one verify call with no claims and its whole earlier history as evidence',
                            'tokens per body byte and completion tokens are observed on primary-judge blind calls only '
                            'and extrapolated to the generator draft and to quality, extract and verify, whose outputs are longer',
                            'expected: median observed prompt tokens per body byte plus median observed blind completion',
                            'conservative: highest observed ratio plus the completion limit for every call',
                            'reservations: what the runner reserves before each dispatch; usage above it stops the run',
                            'fits: no refused call, and the total plus the largest single reservation within the limit, '
                            'because the runner reserves each request before dispatch',
                            'refused calls are excluded from the totals; a real V0 run stops at the first one',
                            'no room is left for a dispatch that gets no reply: each one holds its whole '
                            'reservation for the rest of the run and is sent again (D134)',
                            'estimate only, not billing proof']}


def completed_d3(folder):
    path = folder / 'D3.json'
    report = _read_json(path) if path.is_file() else {}
    if report.get('stage') != 'D3' or report.get('status') != 'completed':
        raise StopRun('D3_NOT_COMPLETED')
    if report.get('primary_judge') != PRIMARY_JUDGE:
        raise StopRun('CALIBRATION_MODEL_MISMATCH')
    d3_summary(report.get('rows', []))
    return report


def d4(sets, source, folder, bridge):
    path = folder / 'D4.json'
    if path.exists():
        raise ValueError('STAGE_ALREADY_STARTED')
    d3_report = completed_d3(folder)
    d2_session = d3_report.get('d2_session')
    if not isinstance(d2_session, str):
        raise StopRun('D2_REPORT_MISSING')
    d2_folder = (folder.parent / d2_session).resolve()
    _diagnostic_location(d2_folder)
    if not (d2_folder / 'D2.json').is_file():
        raise StopRun('D2_REPORT_MISSING')
    d2_report = passed_d2(_read_json(d2_folder / 'D2.json'))
    same_d2_selection(d2_report, source)
    conditions = d4_conditions(d2_report, d3_report)
    d3 = d3_summary(d3_report['rows'])
    cases, history = dev_sets(sets, source)
    report = {'stage': 'D4', 'status': 'completed', 'primary_judge': PRIMARY_JUDGE, 'new_calls': 0,
              'd2_session': d2_session, 'conditions': conditions, 'passed': all(conditions.values()),
              'd3': d3, 'session_ledger': ledger_state(folder / 'ledger.jsonl'),
              'swap_consistency_at_least_85_percent': 20 * (d3['counts']['pairs'] - d3['counts']['tie'])
                                                      >= 17 * d3['counts']['pairs'],
              'v0_reference_fool_upper': d3['metrics']['corrected_fool']['ci95'][1],
              'v0_budget_estimate': v0_budget(cases, history, bridge, blind_observations(folder)),
              'next': 'stop and report; V0 waits for the author'}
    write_json(path, report)
    return report


def _diagnostic_location(path):
    if path.parent != LAB.resolve() or not path.name.startswith('calibration-03'):
        raise ValueError('DIAGNOSTIC_RUN_LOCATION_REFUSED')


def _completed_d3_of(session, d2_session):
    path = session / 'D3.json'
    if not path.is_file():
        return False
    report = _read_json(path)
    return isinstance(report, dict) and report.get('status') == 'completed' and report.get('d2_session') == d2_session


def _d2_for_d3(folder, prior):
    """A prior session lends its passed D2 only after it can no longer continue, and only to one completed D3."""
    if prior is not None and (folder / 'D2.json').exists():
        raise ValueError('PRIOR_SESSION_NOT_USED')
    path = (prior or folder) / 'D2.json'
    if not path.is_file():
        raise StopRun('D2_REPORT_MISSING')
    report = passed_d2(_read_json(path))
    if prior is not None:
        if not (prior / 'ledger.jsonl').is_file():
            raise ValueError('PRIOR_SESSION_REFUSED')
        if session_can_continue(prior):
            raise ValueError('PRIOR_SESSION_STILL_USABLE')
    lab = folder.parent
    if any(_completed_d3_of(session, path.parent.name) for session in lab.glob('calibration-03*')
           if session.resolve().parent == lab):
        raise ValueError('D3_ALREADY_COMPLETED')
    return report, path.parent.name


def _summary(report):
    keys = {'D1': ('new_calls', 'tokens', 'sampling_noise_flag', 'metrics', 'strata'),
            'D2': ('new_calls', 'tokens', 'passed', 'metrics'),
            'D3': ('new_calls', 'tokens', 'metrics', 'counts'), 'D4': ('passed', 'conditions')}[report['stage']]
    summary = {'stage': report['stage']} | {key: report[key] for key in keys}
    if report['stage'] == 'D4':
        budget = report['v0_budget_estimate']
        summary['v0_tokens'] = {'expected': budget['expected_tokens']['total'],
                                'conservative': budget['conservative_tokens']['total'],
                                'reservations': budget['reservation_tokens']['total'],
                                'largest_reservation': budget['largest_reservation'],
                                'fits_author_limit': budget['fits_author_limit'],
                                'refused_calls': budget['refused_calls']}
    return summary


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage',choices=['D1','D2','D3','D4'],required=True)
    parser.add_argument('--session-dir',required=True)
    parser.add_argument('--prior-session',help='D3 only: an earlier calibration-03 session whose D2 passed')
    parser.add_argument('--bridge',required=True)
    parser.add_argument('--endpoint',required=True)
    parser.add_argument('--identifiers',required=True,help='explicit local JSON names/accounts table')
    parser.add_argument('--max-tokens',type=int,required=True)
    args=parser.parse_args(argv)
    folder=Path(args.session_dir).resolve()
    # completion.json is written only into a session this run opened, never into a refused or historical folder.
    opened=False
    try:
        identifiers=load_identifiers(args.identifiers)
        _diagnostic_location(folder)
        if args.max_tokens!=SESSION_LIMIT:raise ValueError('DIAGNOSTIC_LIMIT_REFUSED')
        prior=None
        if args.prior_session is not None:
            if args.stage!='D3':raise ValueError('PRIOR_SESSION_NOT_USED')
            prior=Path(args.prior_session).resolve()
            _diagnostic_location(prior)
            if prior==folder or not prior.is_dir():raise ValueError('PRIOR_SESSION_REFUSED')
        source,sets=LAB/'calibration-02',LAB/'reply-sets'
        if (folder/f'{args.stage}.json').exists():raise ValueError('STAGE_ALREADY_STARTED')
        later=('D1','D2','D3','D4')[('D1','D2','D3','D4').index(args.stage)+1:]
        if any((folder/f'{name}.json').exists() for name in later):raise ValueError('STAGE_ORDER_REFUSED')
        if args.stage=='D4':
            completed_d3(folder)
            ledger_state(folder/'ledger.jsonl')
            opened=True
            bridge=Bridge(args.bridge,PrepareOnly(),folder,endpoint=args.endpoint,identifiers=identifiers)
            report=d4(sets,source,folder,bridge)
            completion={'status':'completed','stage':args.stage,'new_calls':0}
        else:
            if completion_stopped(folder):raise ValueError('SESSION_ALREADY_STOPPED')
            d2_report=_d2_for_d3(folder,prior) if args.stage=='D3' else None
            if folder.exists() and unfinished_stages(folder):raise ValueError('SESSION_HAS_UNFINISHED_STAGE')
            if not folder.exists():_output_path(folder).mkdir()
            budget=session_budget(folder/'ledger.jsonl',args.max_tokens)
            opened=True
            bridge=Bridge(args.bridge,budget,folder,endpoint=args.endpoint,identifiers=identifiers)
            ledger=[json.loads(line) for line in (folder/'ledger.jsonl').read_text(encoding='utf-8').splitlines()]
            bridge.count=sum(e['event']=='dispatch_reserved' for e in ledger)
            if args.stage=='D1':report=d1(sets,source,bridge,folder)
            elif args.stage=='D2':report=d2(source,bridge,folder)
            else:report=d3(sets,source,bridge,folder,*d2_report)
            completion={'status':'completed','stage':args.stage,'new_calls':report['new_calls'],
                        'credential_source':credential_source()}
        write_json(folder/'completion.json',completion|{'session':session_summary(folder)})
        print(json.dumps(_summary(report),ensure_ascii=True))
        return 0
    except Exception as error:
        fixed=isinstance(error,StopRun) or (type(error) is ValueError and str(error) in FIXED_CODES)
        code=str(error) if fixed else 'DIAGNOSTIC_INPUT_OR_RESULT_INVALID'
        if opened:write_json(folder/'completion.json',{'status':'stopped','stage':args.stage,'code':code,
                                                       'session':session_summary(folder)})
        sys.stderr.write(f'DIAGNOSTIC_STOPPED {code}\n')
        return 2


if __name__=='__main__':raise SystemExit(main())
