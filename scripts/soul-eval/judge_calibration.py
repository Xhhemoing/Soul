"""EXP-011: three fresh blind judgements of a fixed 40-case EXP-008 cache.

No generation or direct transport exists here. All requests use Bridge.judge,
the production Rust bridge and its existing dispatch ledger. Private configuration
binds the exact used candidate/reference/projection and the union of actually
sent time-safe history messages; no unused future history is copied. Public
reports contain fixed enums and numeric measurements only.
"""
from collections import Counter
import copy
import json
from pathlib import Path
import random

from eval_common import (EvalError, StopEgress, FIXED_BRIDGE_ERRORS, DispatchPolicy, models, project_case, require_models,
                         safe_history)
from measurement import paired_binary
from paired_reply import (SEED, _append_checkpoint, _read_jsonl, before_case, case_identity,
                          ensure_run_ledger, write_durable_json, write_numbered_report)
from run import REPLY_BLIND_RUBRIC, bootstrap_ci
from run_lock import LOCK_NAME, exclusive_run
from speaker_eval import _load_cache

COHORT = 40
MAX_CALLS = COHORT * 3
TOKEN_LIMIT = 1000000
STAGES = ('first', 'swapped', 'repeat')
CASE_STATES = ('not_dispatched', 'pending', 'completed', 'interrupted_unknown')
STAGE_STATES = ('not_dispatched', 'completed', 'interrupted_unknown')
CHECKPOINT = 'judge-calibration.private.jsonl'
CONFIG = 'judge-calibration.config.json'
REPORT = 'judge-calibration.report.json'
STOP_REASONS = frozenset(('HTTP_401', 'HTTP_403', 'APPROVAL_DENIED', 'E1_CROSS_ORIGIN_REDIRECT',
    'E1_RESPONSE_TOO_LARGE', 'CONSECUTIVE_TRANSPORT_FAILURES', 'TRANSPORT_FAILURE_RATE',
    'TOKEN_LIMIT', 'USAGE_EXCEEDED_RESERVATION', 'UNRESERVED_DISPATCH', 'EGRESS_STOPPED', 'CALIBRATION_CALL_LIMIT'))
ERROR_REASONS = STOP_REASONS | frozenset('BRIDGE_' + code for code in FIXED_BRIDGE_ERRORS) | frozenset((
    'BRIDGE_PROTOCOL_ERROR', 'BRIDGE_START_FAILED', 'BRIDGE_TIMEOUT', 'BRIDGE_EXIT_FAILED',
    'BRIDGE_PREPARE_INVALID', 'BRIDGE_LIMIT_NOT_APPLIED', 'DISPATCH_POLICY_REQUIRED', 'INVALID_RESERVATION',
    'CALIBRATION_INVALID_VERDICT', 'CALIBRATION_EVALUATION_ERROR'))


def _fixed_reason(reason):
    return reason if type(reason) is str and reason in ERROR_REASONS else 'CALIBRATION_EVALUATION_ERROR'


def _enum(value, allowed):
    return value if type(value) is str and value in allowed else None


def _revision(value):
    return value if type(value) is str and len(value) == 40 and all(char in '0123456789abcdefABCDEF' for char in value) else None


def _identifier_material(bridge):
    value = getattr(bridge, 'identifiers', {'names': [], 'accounts': []})
    if not isinstance(value, dict):
        raise EvalError('INVALID_CALIBRATION_IDENTIFIERS')
    result = {}
    for field in ('names', 'accounts'):
        entries = value.get(field, [])
        if not isinstance(entries, list) or any(not isinstance(entry, str) or not entry for entry in entries):
            raise EvalError('INVALID_CALIBRATION_IDENTIFIERS')
        # The Rust redactor receives these lists in this order; do not sort,
        # trim or deduplicate them, and do not persist unused bridge fields.
        result[field] = list(entries)
    return result


def _stage_data(record, stage):
    stages = record.get('stages', {})
    value = stages.get(stage, {}) if isinstance(stages, dict) else {}
    return value if isinstance(value, dict) else {}


def _stage_projection(record, stage):
    value = _stage_data(record, stage)
    selected = value.get('selected_ai')
    return {'status': _enum(value.get('status'), STAGE_STATES),
            'ai_side': _enum(value.get('ai_side'), ('A', 'B')),
            'human_choice': _enum(value.get('human_choice'), ('A', 'B')),
            'selected_ai': selected if type(selected) is int and selected in (0, 1) else None}


def _new_record(identifier):
    return {'event': 'case', 'case_id': identifier, 'status': 'not_dispatched', 'reason': None, 'models': models(),
            'current_stage': None, 'stages': {stage: {'status': 'not_dispatched', 'ai_side': None,
            'human_choice': None, 'selected_ai': None} for stage in STAGES}}


def _configuration(path, expected, resume):
    if not resume:
        write_durable_json(path, expected)
        return expected
    try:
        actual = json.loads(path.read_text(encoding='utf-8'))
        require_models(actual, 'RESUME_MODEL_MISMATCH')
        if {key: value for key, value in actual.items() if key != 'source_revision'} != {
                key: value for key, value in expected.items() if key != 'source_revision'}:
            raise ValueError()
        return actual
    except (ValueError, TypeError, OSError, AttributeError):
        raise EvalError('CALIBRATION_RESUME_CONFIGURATION_MISMATCH') from None


def _valid_stage(value):
    if not isinstance(value, dict) or type(value.get('status')) is not str or value['status'] not in STAGE_STATES:
        return False
    if value['status'] == 'not_dispatched':
        return all(value.get(key) is None for key in ('ai_side', 'human_choice', 'selected_ai'))
    if value.get('ai_side') not in ('A', 'B'):
        return False
    if value['status'] == 'completed':
        return value.get('human_choice') in ('A', 'B') and type(value.get('selected_ai')) is int and value['selected_ai'] == int(value['human_choice'] == value['ai_side'])
    return value.get('human_choice') is None and value.get('selected_ai') is None


def _load_records(path, order, positions, stats):
    saved, stop, required_attempts = {}, None, 0
    if not path.is_file() or path.read_bytes() and not path.read_bytes().endswith(b'\n'):
        raise EvalError('CALIBRATION_TORN_OR_MISSING_CHECKPOINT')
    for item in _read_jsonl(path):
        counters = item.get('dispatch_counts', {})
        if not isinstance(counters, dict) or any(type(value) is not int or value < 0 for value in counters.values()):
            raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
        required_attempts = max(required_attempts, counters.get('attempts', 0))
        if any(stats.get(key, -1) < value for key, value in counters.items()):
            raise EvalError('CALIBRATION_DISPATCH_CHECKPOINT_MISMATCH')
        reason, fatal = item.get('stop_reason'), item.get('fatal_code')
        if reason is not None and (type(reason) is not str or reason not in ERROR_REASONS) or fatal is not None and (type(fatal) is not str or fatal not in ERROR_REASONS):
            raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
        if reason is not None or fatal is not None:
            stop = ((stop[0] if stop else None) or reason, (stop[1] if stop else None) or fatal)
        if item.get('event') == 'run_stop':
            if reason is None and fatal is None:
                raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
            continue
        identifier = item.get('case_id')
        if item.get('event') != 'case' or identifier not in order or type(item.get('status')) is not str or item['status'] not in CASE_STATES:
            raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
        require_models(item, 'RESUME_MODEL_MISMATCH')
        if item.get('reason') is not None and (type(item['reason']) is not str or item['reason'] not in ERROR_REASONS):
            raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
        stages = item.get('stages')
        if not isinstance(stages, dict) or set(stages) != set(STAGES) or not all(_valid_stage(stages[stage]) for stage in STAGES):
            raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
        for stage in STAGES:
            expected = positions[identifier] if stage != 'swapped' else ('B' if positions[identifier] == 'A' else 'A')
            if stages[stage]['status'] != 'not_dispatched' and stages[stage]['ai_side'] != expected:
                raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
        states = [stages[stage]['status'] for stage in STAGES]
        # Completed stages must be a prefix, followed by at most one unknown.
        if any(state == 'completed' and any(previous != 'completed' for previous in states[:index]) for index, state in enumerate(states)):
            raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
        expected_status = 'completed' if all(state == 'completed' for state in states) else 'interrupted_unknown' if 'interrupted_unknown' in states else 'pending' if 'completed' in states else 'not_dispatched'
        if item['status'] != expected_status or states.count('interrupted_unknown') > 1 or (
                'interrupted_unknown' in states and states.index('interrupted_unknown') != states.count('completed')):
            raise EvalError('CALIBRATION_INVALID_CHECKPOINT')
        saved[identifier] = item
    attempted_stages = sum(stage['status'] != 'not_dispatched' for record in saved.values() for stage in record['stages'].values())
    if stats['attempts'] > attempted_stages or stats['attempts'] < required_attempts:
        raise EvalError('CALIBRATION_DISPATCH_CHECKPOINT_MISMATCH')
    return saved, stop


def _dispatch_counts(policy):
    stats = policy.snapshot()
    return {key: stats[key] for key in ('attempts', 'known_tokens', 'usage_known')}


def calibration_report(records, stats, stop_reason=None, fatal_code=None):
    complete = [record for record in records if record['status'] == 'completed' and all(
        _valid_stage(_stage_data(record, stage)) and _stage_data(record, stage)['status'] == 'completed' for stage in STAGES)]
    pairs, disagreement, agreement = [], [], []
    for record in complete:
        first, swapped, repeat = [record['stages'][stage] for stage in STAGES]
        a, b = (first, swapped) if first['ai_side'] == 'A' else (swapped, first)
        pairs.append((b['selected_ai'], a['selected_ai']))
        disagreement.append(int(first['selected_ai'] != swapped['selected_ai']))
        agreement.append(int(first['selected_ai'] == repeat['selected_ai']))
    bias = bootstrap_ci([a - b for b, a in pairs], SEED)
    bias.update(paired_binary(pairs))
    bias.update(definition='AI-selected rate at A minus AI-selected rate at B', bootstrap_unit='complete_case')
    counts = Counter(_enum(record['status'], CASE_STATES) for record in records)
    return {'experiment': 'EXP-011', 'mode': 'judge_calibration', 'track': 'reply', 'seed': SEED,
        'rubric_version': 'v1', 'cases': len(records), 'complete_cases': len(complete),
        'status_counts': {state: counts[state] for state in CASE_STATES},
        'planned_judge_calls': MAX_CALLS, 'generation_calls': 0, 'token_limit': TOKEN_LIMIT,
        'attempts': stats['attempts'], 'known_tokens': stats['known_tokens'] if stats['usage_known'] else None,
        'usage_known': stats['usage_known'], 'usage_missing': stats['usage_missing'],
        'stop_reason': _fixed_reason(stop_reason) if stop_reason else None,
        'fatal_code': _fixed_reason(fatal_code) if fatal_code else None,
        'position_bias': bias, 'position_disagreement_rate': bootstrap_ci(disagreement, SEED),
        'same_position_agreement_rate': bootstrap_ci(agreement, SEED),
        'measurement_scope': 'judge calibration only; position difference is not generation benefit or user acceptance',
        'confidence_interval_scope': 'case bootstrap and approximate paired score; contact, time and repeated judgement dependence remain; degenerate intervals establish neither equivalence nor safety',
        'cases_detail': [{'case_id': record['case_id'], 'status': _enum(record['status'], CASE_STATES),
                         'reason': _fixed_reason(record['reason']) if record.get('reason') else None,
                         'stages': {stage: _stage_projection(record, stage) for stage in STAGES}} for record in records]}


@exclusive_run
def run_judge_calibration(cases, rows, bridge, out, cache_dir, seed=SEED, resume=False, source_revision=None):
    if seed != SEED or len({case['case_id'] for case in cases}) != len(cases):
        raise EvalError('INVALID_JUDGE_CALIBRATION_OPTIONS')
    identifiers = _identifier_material(bridge)
    output = Path(out).absolute().resolve()
    if output.exists() and any(path.name != LOCK_NAME for path in output.iterdir()) and not resume:
        raise EvalError('OUTPUT_EXISTS')
    cached, metadata = _load_cache(cache_dir, cases, seed, expected_count=COHORT, rubric_version='v1')
    order = sorted(cached)
    random.Random(seed).shuffle(order)
    positions = {identifier: 'A' if index < COHORT // 2 else 'B' for index, identifier in enumerate(order)}
    indexed, prepared, union = {case['case_id']: case for case in cases}, {}, {}
    # Validate every used source and candidate before the first dispatch.
    for identifier in order:
        case = indexed[identifier]
        history = safe_history(rows, case)
        safe = project_case(case, history)
        if [message['message_id'] for message in safe['context']] != case_identity(case)['context_ids']:
            raise EvalError('INVALID_CALIBRATION_SOURCE')
        details = cached[identifier]['details']
        candidate = details.get('judgement', details)['candidate']
        reference = case.get('reference')
        if not isinstance(reference, str) or not reference.strip():
            raise EvalError('INVALID_CALIBRATION_REFERENCE')
        for message in history:
            if message['message_id'] in union and union[message['message_id']] != message:
                raise EvalError('INVALID_CALIBRATION_SOURCE')
            union[message['message_id']] = message
        prepared[identifier] = {'candidate': candidate, 'reference': reference, 'case': safe,
                                'history_ids': [message['message_id'] for message in history]}
    expected = {'format': 'soul-judge-calibration-v1', 'seed': seed, 'rubric_version': 'v1', 'models': models(),
        'source_revision': source_revision, 'case_order': order, 'initial_positions': positions,
        'identifiers': identifiers,
        'cohort': COHORT, 'max_calls': MAX_CALLS, 'token_limit': TOKEN_LIMIT,
        'cache_directory': str(Path(cache_dir).resolve()), 'cache_metadata': metadata,
        'case_sources': {identifier: case_identity(indexed[identifier]) for identifier in order},
        'judge_materials': prepared, 'history_messages': [union[identifier] for identifier in sorted(union)],
        'dispatch_ledger_paths': [str(output / 'dispatch.jsonl')]}
    policy = getattr(bridge, 'dispatch_policy', None)
    if policy is None:
        policy = bridge.dispatch_policy = DispatchPolicy([output / 'dispatch.jsonl'], token_limit=TOKEN_LIMIT, cooldown_seconds=30)
    if policy.paths != [output / 'dispatch.jsonl'] or policy.token_limit != TOKEN_LIMIT:
        raise EvalError('INVALID_CALIBRATION_DISPATCH_POLICY')
    config = _configuration(output / CONFIG, expected, resume)
    ensure_run_ledger(output, resume, policy)
    checkpoint = output / CHECKPOINT
    if resume:
        saved, stopped = _load_records(checkpoint, order, positions, policy.snapshot())
        if stopped:
            bridge.stop_reason, bridge.fatal_code = stopped
            if bridge.stop_reason:
                bridge.stopped.set()
    else:
        with checkpoint.open('x', encoding='utf-8'):
            pass
        saved = {}
    records = [copy.deepcopy(saved.get(identifier, _new_record(identifier))) for identifier in order]
    for record in records:
        _append_checkpoint(checkpoint, record)
    for record in records:
        if record['status'] in ('completed', 'interrupted_unknown'):
            continue
        material = prepared[record['case_id']]
        history = [union[identifier] for identifier in material['history_ids']]
        for stage in STAGES:
            if record['stages'][stage]['status'] == 'completed':
                continue
            if bridge.stopped.is_set() or getattr(bridge, 'fatal_code', None):
                break
            try:
                before_case(bridge, policy)
            except StopEgress:
                break
            if policy.snapshot()['attempts'] >= MAX_CALLS:
                bridge.stop_reason = bridge.stop_reason or 'CALIBRATION_CALL_LIMIT'
                bridge.stopped.set()
                break
            position = positions[record['case_id']]
            if stage == 'swapped':
                position = 'B' if position == 'A' else 'A'
            result = record['stages'][stage]
            result.update(status='interrupted_unknown', ai_side=position)
            record.update(status='interrupted_unknown', current_stage=stage, reason=None)
            record['dispatch_counts'] = _dispatch_counts(policy)
            _append_checkpoint(checkpoint, record)
            attempts_before = policy.snapshot()['attempts']
            try:
                options = {'A': material['candidate'] if position == 'A' else material['reference'],
                           'B': material['candidate'] if position == 'B' else material['reference']}
                verdict = bridge.judge('reply_blind', {'context': material['case']['context'], 'options': options},
                                       material['case'], history, REPLY_BLIND_RUBRIC, variant='V3')
                choice = verdict.get('human_choice') if isinstance(verdict, dict) else None
                if choice not in ('A', 'B'):
                    raise EvalError('CALIBRATION_INVALID_VERDICT')
                result.update(status='completed', human_choice=choice, selected_ai=int(choice == position))
                record['status'] = 'completed' if all(record['stages'][name]['status'] == 'completed' for name in STAGES) else 'pending'
            except StopEgress as error:
                record['reason'] = _fixed_reason(str(error))
                bridge.stop_reason = getattr(bridge, 'stop_reason', None) or record['reason']
                bridge.stopped.set()
                if policy.snapshot()['attempts'] == attempts_before:
                    record['stages'][stage] = _new_record(record['case_id'])['stages'][stage]
                    record['status'] = 'pending' if any(value['status'] == 'completed' for value in record['stages'].values()) else 'not_dispatched'
            except EvalError as error:
                record['reason'] = _fixed_reason(str(error))
            except Exception:
                record['reason'] = 'CALIBRATION_EVALUATION_ERROR'
            # Persist the actual Bridge latches with the result, before a crash
            # can separate this durable case from the final run_stop record.
            # An EvalError reason alone does not make an error fatal.
            record['stop_reason'] = _fixed_reason(bridge.stop_reason) if bridge.stop_reason else None
            fatal_code = getattr(bridge, 'fatal_code', None)
            record['fatal_code'] = _fixed_reason(fatal_code) if fatal_code else None
            record['dispatch_counts'] = _dispatch_counts(policy)
            _append_checkpoint(checkpoint, record)
            if record['status'] == 'interrupted_unknown' or bridge.stopped.is_set():
                break
    stats = policy.snapshot()
    stop_reason = getattr(bridge, 'stop_reason', None) or stats['stop_reason']
    if stop_reason:
        bridge.stop_reason = stop_reason
        bridge.stopped.set()
    fatal_code = getattr(bridge, 'fatal_code', None)
    if stop_reason or fatal_code:
        _append_checkpoint(checkpoint, {'event': 'run_stop', 'stop_reason': _fixed_reason(stop_reason) if stop_reason else None,
            'fatal_code': _fixed_reason(fatal_code) if fatal_code else None, 'dispatch_counts': _dispatch_counts(policy)})
    report = calibration_report(records, stats, stop_reason, fatal_code)
    report.update(source_revision=_revision(config.get('source_revision')), execution_source_revision=_revision(source_revision))
    write_numbered_report(output, REPORT, report)
    return report
