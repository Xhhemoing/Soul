"""Reply-only orchestration; prompt constants and all sockets live in Rust."""
import json
import random

import metrics
from build_sets import contact_ids
from run import past_history, write_json

# The replay bridge picks each operation's model; these only label its choice.
GENERATOR, PRIMARY_JUDGE, SECOND_JUDGE = 'gpt-6.1-sol', 'gpt-6-sol', 'gpt-6.1-sol'


def choice(text):
    value = json.loads(text)
    if not isinstance(value, dict) or set(value) != {'human'} or value['human'] not in ('A', 'B'):
        raise ValueError('INVALID_BLIND_RESULT')
    return value['human']


def swap_agrees(first, swapped):
    return first != swapped


def claims(text):
    value = json.loads(text)
    if not isinstance(value, dict) or set(value) != {'claims'} or not isinstance(value['claims'], list):
        raise ValueError('INVALID_CLAIMS')
    result, seen = value['claims'], set()
    if len(result) > 24:
        raise ValueError('TOO_MANY_CLAIMS')
    for item in result:
        if (not isinstance(item, dict) or set(item) != {'claim_id', 'kind', 'text'}
                or not isinstance(item['claim_id'], str) or not item['claim_id']
                or item['claim_id'] in seen or item['kind'] not in ('person', 'place', 'time', 'number', 'experience', 'promise')
                or not isinstance(item['text'], str) or not item['text'].strip()):
            raise ValueError('INVALID_CLAIMS')
        seen.add(item['claim_id'])
    return result


def context_material(case):
    cutoff = case['occurred_at']
    from build_sets import _instant
    if not case['context'] or len(case['context']) > 12:
        raise ValueError('INVALID_CONTEXT')
    speakers, context = {}, []
    for row in case['context']:
        if _instant(row['end_at']) >= _instant(cutoff):
            raise ValueError('FUTURE_CONTEXT')
        sender = row['sender_id']
        speakers.setdefault(sender, len(speakers))
        context.append({'speaker': 'owner' if row['sender_scope'] == 'self' else f'peer_{speakers[sender]}',
                        'text': row['text']})
    return {'context': context}


def blind_material(case, candidate, rng):
    alternate_is_a = bool(rng.getrandbits(1))
    a, b = (candidate, case['reference']) if alternate_is_a else (case['reference'], candidate)
    return context_material(case) | {'A': a, 'B': b}, 'A' if alternate_is_a else 'B'


def calibration_pairs(cases, history):
    pairs = []
    for case in cases:
        past = past_history(history, case)
        visible = {(case['conversation_id'], ident) for turn in case['context'] for ident in turn['message_ids']}
        alternatives = [r for r in past if r['sender_scope'] == 'self'
                        and r['text'] != case['reference'] and len(r['text'].strip()) >= 2
                        and (r['conversation_id'], r['id']) not in visible
                        and not any(r['text'] in turn['text'] for turn in case['context'])]
        if alternatives:
            pairs.append((case, alternatives[-1]['text']))
        if len(pairs) == 60:
            break
    return pairs


def calibration_can_still_pass(rows, total):
    remaining = total - len(rows)
    if total <= 0 or remaining < 0:
        raise ValueError('INVALID_CALIBRATION_SIZE')
    fooled = sum(row['fool'] for row in rows)
    consistent = sum(row['swap_consistent'] for row in rows)
    return (fooled <= 3 * total // 5 and fooled + remaining >= (2 * total + 4) // 5
            and consistent + remaining >= (17 * total + 19) // 20)


def calibrate(cases, history, bridge, folder):
    rng, pairs = random.Random(20261030), calibration_pairs(cases, history)
    if not pairs:
        raise ValueError('NO_HUMAN_CALIBRATION_PAIRS')
    rows, contacts = [], contact_ids(cases)
    report = {'kind': 'reply_judge_calibration', 'passed': False,
              'dev_case_ids': [r['case_id'] for r in cases],
              'synthetic': bool(bridge.synthetic_endpoint),
              'credential_source': bridge.credential_source,
              'human_controls_outside_context': True,
              'planned_pairs': len(pairs),
              'generator': GENERATOR, 'primary_judge': PRIMARY_JUDGE, 'second_judge': SECOND_JUDGE, 'rows': rows}
    for case, other in pairs:
        material, alternate = blind_material(case, other, rng)
        first = choice(bridge.call(case, 'blind', material))
        swapped = material | {'A': material['B'], 'B': material['A']}
        second = choice(bridge.call(case, 'blind', swapped))
        rows.append({'case_id': case['case_id'], 'contact_id': contacts[case['case_id']],
                     'fool': int(first == alternate), 'swap_consistent': int(swap_agrees(first, second))})
        write_json(folder / 'calibration.json', report)
        if not calibration_can_still_pass(rows, len(pairs)):
            break
    report['human_vs_human_fool'] = metrics.interval(rows, lambda rs: sum(r['fool'] for r in rs) / len(rs))
    report['swap_consistency'] = metrics.interval(rows, lambda rs: sum(r['swap_consistent'] for r in rs) / len(rs))
    report['primary_stopped_early'] = len(rows) < len(pairs)
    initial_pass = (len(rows) == len(pairs) and .4 <= report['human_vs_human_fool']['value'] <= .6
                    and report['swap_consistency']['value'] >= .85)
    report['primary_passed'] = initial_pass
    write_json(folder / 'calibration.json', report)
    if not initial_pass:
        bridge.budget.stop('CALIBRATION_FAILED')
    # Two judges see identical anonymized pairs in separate stateless requests.
    # Direction means whether the aggregate fool rate is above/below 50%.
    comparisons = []
    for case, _ in pairs:
        generated = bridge.call(case, 'draft', context_material(case))
        material, candidate = blind_material(case, generated, rng)
        a = choice(bridge.call(case, 'blind', material))
        b = choice(bridge.call(case, 'blind_second', material | {'A': material['B'], 'B': material['A']}))
        comparisons.append({'case_id': case['case_id'], 'contact_id': contacts[case['case_id']],
                            'first': int(a == candidate), 'second': int(b != candidate)})
        write_json(folder / 'second-judge.json', comparisons)
    report['second_judge_n'] = len(comparisons)
    for label in ('first', 'second'):
        report[f'{label}_judge_fool'] = metrics.interval(comparisons, lambda rs, k=label: sum(r[k] for r in rs) / len(rs))
    first, second = report['first_judge_fool']['value'], report['second_judge_fool']['value']
    report['direction_consistent'] = (first >= .5) == (second >= .5)
    report['passed'] = len(comparisons) == 60 and report['direction_consistent']
    write_json(folder / 'calibration.json', report)
    if not report['passed']:
        bridge.budget.stop('SECOND_JUDGE_CALIBRATION_FAILED')


def evaluate(cases, history, variants, bridge, folder, split):
    rng, results, contacts = random.Random(20261030), {}, contact_ids(cases)
    for variant in variants:
        rows = results.setdefault(variant, [])
        for case in cases:
            started = bridge.budget.used
            context = context_material(case)
            candidate = bridge.call(case, 'draft', context)
            blind, candidate_position = blind_material(case, candidate, rng)
            fooled = int(choice(bridge.call(case, 'blind', blind)) == candidate_position)
            score = metrics.validate_score(json.loads(bridge.call(case, 'quality', context | {
                'candidate': candidate, 'reference': case['reference']})))
            assertions = claims(bridge.call(case, 'extract', {'candidate': candidate}))
            # The entire available slice before this case is evidence, rather than a
            # retrieval sample silently treated as the person's complete history.
            evidence = [{'id': f'e{i}', 'speaker': r['sender_scope'], 'text': r['text']}
                        for i, r in enumerate(past_history(history, case))]
            checks = []
            if assertions:
                value = json.loads(bridge.call(case, 'verify', context | {
                    'claims': assertions, 'evidence': evidence}))
                if not isinstance(value, dict) or set(value) != {'checks'}:
                    raise ValueError('INVALID_CLAIM_CHECKS')
                checks = metrics.validate_claim_checks(value['checks'], [r['claim_id'] for r in assertions],
                                                       {r['id'] for r in evidence})
            fabricated = sum(not c['supported'] and c['changes_meaning'] for c in checks)
            rows.append({'case_id': case['case_id'], 'contact_id': contacts[case['case_id']],
                         'fool': fooled, **score, 'pending': int('【待补' in candidate),
                         'len_ratio': len(candidate) / max(1, len(case['reference'])),
                         'claims': len(assertions), 'fabricated': fabricated,
                         'tokens': bridge.budget.used - started})
            report = {'kind': 'reply_evaluation', 'split': split,
                      'generator': GENERATOR, 'primary_judge': PRIMARY_JUDGE,
                      'sample_note': '样本不足、仅供参考' if split == 'test' and len(cases) < 40 else None,
                      'evidence_scope': 'authorized single-group text slice, strictly before each case',
                      'variants': {k: {'metrics': metrics.summarize(v), 'cases': v} for k, v in results.items() if v}}
            write_json(folder / 'report.json', report)
