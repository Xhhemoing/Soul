"""Offline calibration diagnostics. No sockets, credentials, exports, or dataset reads.

Only ledger.jsonl, calibration.json and ledger-addressed request/response JSON are
read. Returned values contain metadata and numeric summaries, never material or
response text. Existing seeded case bootstrap intervals retain pair dependence.
"""
import json
import math
from pathlib import Path
import random
import re

import metrics


def _read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ValueError('INVALID_DIAGNOSTIC_JSON') from None


def _ledger(folder):
    try:
        events = [json.loads(line) for line in (folder / 'ledger.jsonl').read_text(
            encoding='utf-8').splitlines() if line.strip()]
    except (OSError, ValueError):
        raise ValueError('INVALID_DIAGNOSTIC_LEDGER') from None
    dispatches, seen, settled, unanswered = [], set(), set(), set()
    for event in events:
        if event.get('event') not in ('dispatch_reserved', 'result', 'transport_failed'):
            continue
        match = re.fullmatch(r'blind-([0-9]{5,})', event.get('operation', ''))
        if not match or not isinstance(event.get('case_id'), str):
            raise ValueError('INVALID_CALIBRATION_DISPATCH')
        index = int(match.group(1))
        if event['event'] == 'dispatch_reserved':
            # Against every number seen: one that got no reply is no longer the last of `dispatches`.
            if seen and index <= max(seen):
                raise ValueError('INVALID_CALIBRATION_ORDER')
            seen.add(index)
            dispatches.append({'index': index, 'case_id': event['case_id']})
        else:
            if index not in seen or index in settled or index in unanswered:
                raise ValueError('INVALID_CALIBRATION_SETTLEMENT')
            item = next(row for row in dispatches if row['index'] == index)
            if item['case_id'] != event['case_id']:
                raise ValueError('INVALID_CALIBRATION_SETTLEMENT')
            if event['event'] == 'transport_failed':
                # D134: this dispatch got no reply. The same request sent again under the next number
                # stands in its place, so pairs and the seed bit per pair stay as without it.
                unanswered.add(index)
                dispatches.remove(item)
            else:
                settled.add(index)
    return dispatches, settled, unanswered


def _response(folder, index):
    path = folder / f'{index:05d}-response.json'
    return _read(path) if path.is_file() else None


def _choice(response):
    try:
        value = json.loads(response['text'])
        if (response.get('ok') is not True or not isinstance(value, dict)
                or set(value) != {'human'} or value['human'] not in ('A', 'B')):
            raise ValueError
        return value['human']
    except (KeyError, TypeError, ValueError):
        raise ValueError('INVALID_BLIND_RESULT') from None


def _interval(rows, statistic):
    return metrics.interval(rows, statistic) if rows else {'value': None, 'ci95': None, 'n': 0}


def restore_run(folder):
    """Restore original/swap judgments, consuming one seed bit per original pair.

    ``reference`` is the case's actual target reply, ``alternate`` another earlier
    human reply. Both are human controls. Selecting ``reference`` therefore does
    not identify an AI-vs-human classification. Incomplete pairs have no inferred
    response or fabricated report row. Report metrics are checked, never trusted
    as a substitute for response parsing.
    """
    folder = Path(folder)
    report = _read(folder / 'calibration.json')
    recorded = report['rows']
    dispatches, settled, unanswered = _ledger(folder)
    rng, rows, incomplete = random.Random(20261030), [], []
    position = 0
    while position < len(dispatches):
        first = dispatches[position]
        # blind_material consumes exactly one bit. The swapped request consumes
        # none; consuming one for each request changes every later identity.
        alternate = 'A' if rng.getrandbits(1) else 'B'
        second = dispatches[position + 1] if position + 1 < len(dispatches) else None
        if second is not None and second['case_id'] != first['case_id']:
            raise ValueError('CALIBRATION_PAIR_CASE_MISMATCH')
        members = [first] + ([second] if second else [])
        if second is None or any(row['index'] not in settled for row in members):
            incomplete.append({'case_id': first['case_id'],
                               'first_request_index': first['index'],
                               'second_request_index': second['index'] if second else None,
                               'alternate_position': alternate})
            position += len(members)
            continue
        responses = [_response(folder, member['index']) for member in members]
        if any(response is None for response in responses):
            raise ValueError('COMPLETED_RESPONSE_MISSING')
        first_choice, second_choice = map(_choice, responses)
        requests = [_read(folder / f'{member["index"]:05d}-request.json') for member in members]
        a, b = (request.get('material') for request in requests)
        if (not isinstance(a, dict) or not isinstance(b, dict)
                or not {'A', 'B', 'context'} <= a.keys()
                or b != (a | {'A': a['B'], 'B': a['A']})):
            raise ValueError('PAIR_MATERIAL_MISMATCH')
        identities = ['alternate' if first_choice == alternate else 'reference',
                      'alternate' if second_choice != alternate else 'reference']
        row = {'case_id': first['case_id'], 'first_request_index': first['index'],
               'second_request_index': second['index'], 'first_choice': first_choice,
               'second_choice': second_choice, 'alternate_position': alternate,
               'selected_identities': identities, 'fool': int(first_choice == alternate),
               'swap_consistent': int(first_choice != second_choice)}
        if len(rows) >= len(recorded):
            raise ValueError('CALIBRATION_ROW_MISMATCH')
        original = recorded[len(rows)]
        if any(original.get(key) != row[key] for key in ('case_id', 'fool', 'swap_consistent')):
            raise ValueError('CALIBRATION_ROW_MISMATCH')
        # The recorded contact field is left behind: old reports hold a uid digest there.
        rows.append(row)
        position += 2
    if len(rows) != len(recorded):
        raise ValueError('CALIBRATION_ROW_MISMATCH')
    choices = [row[key] for row in rows for key in ('first_choice', 'second_choice')]
    # `dispatches` are the requests that stand for a judgment; one that got no reply (D134) is counted apart.
    counts = {'dispatches': len(dispatches), 'unanswered_dispatches': len(unanswered), 'complete_pairs': len(rows),
              'incomplete_pairs': len(incomplete), 'choice_A': choices.count('A'),
              'choice_B': choices.count('B'), 'first_A': sum(r['first_choice'] == 'A' for r in rows),
              'second_A': sum(r['second_choice'] == 'A' for r in rows),
              'fooled': sum(r['fool'] for r in rows),
              'consistent': sum(r['swap_consistent'] for r in rows)}
    for identity in ('alternate', 'reference'):
        counts[f'consistent_{identity}'] = sum(
            r['swap_consistent'] and r['selected_identities'][0] == identity for r in rows)
    for selected in ('A', 'B'):
        counts[f'inconsistent_{selected}{selected}'] = sum(
            r['first_choice'] == selected and r['second_choice'] == selected for r in rows)
    intervals = {
        'choice_A': _interval(rows, lambda rs: sum(
            (r['first_choice'] == 'A') + (r['second_choice'] == 'A') for r in rs) / (2 * len(rs))),
        'first_A': _interval(rows, lambda rs: sum(r['first_choice'] == 'A' for r in rs) / len(rs)),
        'second_A': _interval(rows, lambda rs: sum(r['second_choice'] == 'A' for r in rs) / len(rs)),
        'fool': _interval(rows, lambda rs: sum(r['fool'] for r in rs) / len(rs)),
        'swap_consistency': _interval(rows, lambda rs: sum(r['swap_consistent'] for r in rs) / len(rs))}
    return {'rows': rows, 'counts': counts, 'intervals': intervals, 'incomplete_pairs': incomplete}


def _distribution(values):
    values = sorted(values)
    if not values:
        return {'n': 0, 'sum': 0, 'min': None, 'p25': None, 'median': None,
                'p75': None, 'p95': None, 'max': None}

    def percentile(proportion):
        at = (len(values) - 1) * proportion
        low = int(at)
        return values[low] + (values[math.ceil(at)] - values[low]) * (at - low)

    return {'n': len(values), 'sum': sum(values), 'min': values[0],
            'p25': percentile(.25), 'median': percentile(.5), 'p75': percentile(.75),
            'p95': percentile(.95), 'max': values[-1]}


def _number(value):
    return type(value) is int and value >= 0


def _usage_group(folder, dispatches):
    values = {key: [] for key in ('input', 'completion', 'cached', 'reasoning', 'material_text_chars',
                                  'context_text_chars', 'material_json_chars', 'context_json_chars')}
    counts = {'dispatches': len(dispatches), 'cases': len({r['case_id'] for r in dispatches}),
              'usage_missing': 0, 'input_missing': 0, 'completion_missing': 0,
              'cached_missing': 0, 'reasoning_missing': 0, 'completion_at_2048': 0}
    for row in dispatches:
        index = row['index']
        response = _response(folder, index)
        usage = response.get('usage') if isinstance(response, dict) else None
        if not isinstance(usage, dict):
            counts['usage_missing'] += 1
        else:
            for field, source in (('input', 'prompt_tokens'), ('completion', 'completion_tokens'),
                                  ('cached', 'cached_tokens')):
                value = usage.get(source)
                if _number(value):
                    values[field].append(value)
                else:
                    counts[f'{field}_missing'] += 1
            reasoning = usage.get('reasoning_tokens')
            details = usage.get('completion_tokens_details')
            if reasoning is None and isinstance(details, dict):
                reasoning = details.get('reasoning_tokens')
            if _number(reasoning):
                values['reasoning'].append(reasoning)
            else:
                counts['reasoning_missing'] += 1
            counts['completion_at_2048'] += int(usage.get('completion_tokens') == 2048)
        request = _read(folder / f'{index:05d}-request.json')
        material = request['material']
        context = material['context']
        context_chars = sum(len(turn['text']) for turn in context)
        material_chars = context_chars + sum(len(material.get(key, '')) for key in ('A', 'B'))
        values['context_text_chars'].append(context_chars)
        values['material_text_chars'].append(material_chars)
        for key, value in (('material', material), ('context', context)):
            values[f'{key}_json_chars'].append(len(json.dumps(
                value, ensure_ascii=False, separators=(',', ':'))))
    return counts | {key: _distribution(value) for key, value in values.items()}


def summarize_usage(folder):
    """Numeric distributions for all calls and completed cases shared with 02.

    Quantiles use linear interpolation at (n-1)*p. Text lengths sum context.text
    plus A/B strings; JSON lengths use compact ensure_ascii=False serialization.
    Neither is the final redacted endpoint prompt or a token count. Missing
    cached/reasoning is counted only within responses with usage; wholly unknown
    usage has a separate count. Historic Rust EndpointUsage discarded reasoning,
    so missing reasoning cannot be recovered from completion or visible text.
    Request length distributions include pending dispatches; usage distributions
    only include numeric fields actually saved. A dispatch that got no reply (D134)
    is left out: the same request sent again is counted. Common cases use IDs, never the
    first N calls, and keep original call indices.
    """
    folder = Path(folder)
    dispatches, _, _ = _ledger(folder)
    own_cases = {row['case_id'] for row in _read(folder / 'calibration.json')['rows']}
    peer = folder if folder.name == 'calibration-02' else folder.parent / 'calibration-02'
    common_cases = own_cases & {row['case_id'] for row in _read(peer / 'calibration.json')['rows']}
    return {'all': _usage_group(folder, dispatches),
            'common_with_calibration_02': _usage_group(
                folder, [row for row in dispatches if row['case_id'] in common_cases])}
