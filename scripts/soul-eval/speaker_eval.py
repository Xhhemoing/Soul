"""EXP-009: one speaker-identity field, on the completed EXP-008 C12 cohort."""
from collections import Counter
import copy
import json
from pathlib import Path
import random
import time

from context_eval import _differences
from eval_common import (EvalError, StopEgress, anonymous_index, models, private_directory, project_case,
                         require_conditions_models, require_models, safe_history, source_id)
from paired_reply import (SEED, STATES, _append_checkpoint, _contact_hash, _read_jsonl,
    _valid_condition, _CheckpointJudge, before_case, case_identity, ensure_run_ledger,
    run_configuration, write_numbered_report)
from run import aggregate, attribution, evaluate_reply, token_count
from run_lock import LOCK_NAME, exclusive_run
from measurement import (ATTRIBUTION_SCOPE, check_rubric, conditions_projection,
                         require_rubric, require_conditions_rubric)

CONDITIONS = ('C12', 'C12+speaker')
CHECKPOINT = 'reply-speaker.private.jsonl'
CONFIG = 'reply-speaker.config.json'
REPORT = 'reply-speaker.report.json'


def _valid(condition, name, seed):
    return _valid_condition(condition, 'V3', seed) and condition['source'].get('condition') == name


def speaker_ids(case, rows, base=None):
    """Resolve only C12 source IDs; raw sender identities never leave memory."""
    base = project_case(case, safe_history(rows, case)) if base is None else base
    identifiers = [message['message_id'] for message in base['context']]
    if identifiers != case_identity(case)['context_ids'] or len(identifiers) != len(set(identifiers)):
        raise EvalError('INVALID_SPEAKER_CONTEXT')
    wanted = set(identifiers)
    sources = {}
    for row in rows:
        identifier = source_id(row)
        if identifier in wanted:
            if identifier in sources:
                raise EvalError('INVALID_SPEAKER_CONTEXT')
            sources[identifier] = row
    if set(sources) != wanted:
        raise EvalError('INVALID_SPEAKER_CONTEXT')
    aliases, mapping, scopes = {}, {}, {}
    owner_ids = set()
    for message in base['context']:
        identifier = message['message_id']
        raw = sources[identifier]
        sender = raw.get('sender_id')
        if not isinstance(sender, str) or not sender or message['contact_id'] != case['contact_id'] or message['timestamp'] >= case['as_of'] or identifier in case.get('reference_ids', []):
            raise EvalError('INVALID_SPEAKER_CONTEXT')
        owner = raw.get('sender_scope') == 'self'
        if raw.get('sender_scope') not in ('self', 'third_party') or owner != message['is_owner'] or sender in scopes and scopes[sender] != owner:
            raise EvalError('INVALID_SPEAKER_CONTEXT')
        scopes[sender] = owner
        if owner:
            owner_ids.add(sender)
        if sender not in aliases:
            aliases[sender] = 'speaker_' + anonymous_index(len(aliases))
        mapping[identifier] = aliases[sender]
    if len(owner_ids) > 1:
        raise EvalError('INVALID_SPEAKER_CONTEXT')
    return mapping


def _load_cache(directory, cases, seed, expected_count, rubric_version='v1'):
    if directory is None or not Path(directory).is_dir():
        raise EvalError('INVALID_SPEAKER_CACHE')
    source = private_directory(directory)
    try:
        metadata = json.loads((source / 'c12-cache.metadata.json').read_text(encoding='utf-8'))
        require_rubric(metadata, rubric_version)
        require_models(metadata, 'CACHE_MODEL_MISMATCH')
        expected = {'format': 'soul-speaker-cache-v1', 'experiment': 'EXP-008', 'seed': seed, 'variant': 'V3', 'condition': 'C12'}
        if any(metadata.get(key) != value for key, value in expected.items()) or not isinstance(metadata.get('source_run'), str) or not metadata['source_run']:
            raise ValueError()
        identifiers, count = metadata['completed_case_ids'], metadata['expected_count']
        if type(count) is not int or count < 1 or expected_count is not None and count != expected_count:
            raise ValueError()
        if not isinstance(identifiers, list) or len(identifiers) != count or any(not isinstance(identifier, str) for identifier in identifiers) or len(set(identifiers)) != count:
            raise ValueError()
        indexed = {case['case_id']: case for case in cases}
        sources = metadata['case_sources']
        if set(sources) != set(identifiers) or any(identifier not in indexed or sources[identifier] != case_identity(indexed[identifier]) for identifier in sources):
            raise ValueError()
        cached = {}
        for record in _read_jsonl(source / 'c12-cache.private.jsonl'):
            identifier = record['case_id']
            value, case = record['condition'], indexed[identifier]
            require_rubric(value.get('source', {}), rubric_version)
            if identifier not in sources or identifier in cached or record.get('contact_id') != case['contact_id'] or record.get('as_of') != case['as_of']:
                raise ValueError()
            if not _valid(value, 'C12', seed) or value['source'].get('kind') != 'exp008_complete' or value['source'].get('source_run') != metadata['source_run'] or not isinstance(value['source'].get('previous_source'), dict) or not value['source']['previous_source']:
                raise ValueError()
            require_models(value['source']['previous_source'], 'CACHE_MODEL_MISMATCH')
            cached[identifier] = value
        if set(cached) != set(identifiers):
            raise ValueError()
        require_conditions_rubric([{'conditions': cached}], rubric_version)
        require_conditions_models([{'conditions': cached}], 'CACHE_MODEL_MISMATCH')
        return cached, metadata
    except (ValueError, KeyError, TypeError, OSError):
        raise EvalError('INVALID_SPEAKER_CACHE') from None


def _load_records(path, cases, seed):
    indexed, saved = {case['case_id']: case for case in cases}, {}
    for record in _read_jsonl(path, tolerate_torn_tail=True):
        identifier = record.get('case_id')
        if identifier not in indexed or record.get('seed') != seed or record.get('case_source') != case_identity(indexed[identifier]) or record.get('status') not in STATES:
            raise EvalError('RESUME_CASE_SOURCE_MISMATCH')
        conditions = record.get('conditions')
        if not isinstance(conditions, dict) or set(conditions) - set(CONDITIONS) or any(
                condition.get('status') == 'ok' and not _valid(condition, name, seed) for name, condition in conditions.items()):
            raise EvalError('INCOMPLETE_RESUME_RESULT')
        complete = all(_valid(conditions.get(name), name, seed) for name in CONDITIONS)
        if record['status'] == 'completed' and not complete:
            raise EvalError('INCOMPLETE_RESUME_RESULT')
        if complete:
            record.update(status='completed', reason=None, stage=None)
        saved[identifier] = record
    return saved


def speaker_report(records, seed=SEED, rubric_version='v1'):
    require_conditions_rubric(records, rubric_version)
    completed = [record for record in records if record['status'] == 'completed' and
                 all(_valid(record['conditions'].get(name), name, seed) for name in CONDITIONS)]
    conditions = {}
    for name in CONDITIONS:
        rows = [{'case_id': record['case_id'], 'contact_id': record['contact_id']} | record['conditions'][name] for record in completed]
        conditions[name] = aggregate(rows, 'reply', 'V3', seed)
        conditions[name].pop('cases_detail')
        conditions[name]['condition'] = name
    contacts = Counter(record['contact_id'] for record in records)
    pair_contacts = Counter(record['contact_id'] for record in completed)
    counts = Counter(record['status'] for record in records)
    reused = lambda record: record['conditions'].get('C12', {}).get('source', {}).get('kind') == 'exp008_complete'
    return {'experiment': 'EXP-009', 'track': 'reply', 'mode': 'speaker', 'variant': 'V3', 'seed': seed,
        'conditions_order': list(CONDITIONS), 'cases': len(records), 'paired_n': len(completed), 'rubric_version': rubric_version,
        'failure_attribution_scope': ATTRIBUTION_SCOPE,
        'status_counts': {state: counts[state] for state in STATES}, 'reused_c12': sum(map(reused, records)),
        'reused_c12_in_completed_pairs': sum(map(reused, completed)),
        'anonymous_contacts': len(contacts), 'max_cases_per_contact': max(contacts.values(), default=0),
        'paired_anonymous_contacts': len(pair_contacts), 'paired_max_cases_per_contact': max(pair_contacts.values(), default=0),
        'conditions': conditions, 'paired_differences': {'C12+speaker-C12': _differences(completed, 'C12+speaker', seed)},
        'confidence_interval_scope': 'case bootstrap; overlapping contexts/contact correlation are not adjusted',
        'generation_tokens_scope': 'complete pairs including cached EXP-008 C12; judges excluded; new dispatch budget excludes cache',
        'cases_detail': [{'case_id': record['case_id'], 'contact_hash': _contact_hash(record['contact_id']),
                          'status': record['status'], 'reason': record.get('reason'),
                          'conditions': conditions_projection(record, CONDITIONS, seed)} for record in records]}


@exclusive_run
def run_speaker_eval(cases, rows, bridge, out, cache_dir, seed=SEED, resume=False, source_revision=None, expected_count=None, rubric_version='v1'):
    check_rubric(rubric_version)
    if seed != SEED or len({case['case_id'] for case in cases}) != len(cases):
        raise EvalError('INVALID_SPEAKER_EVAL_OPTIONS')
    target = Path(out).absolute().resolve()
    if target.exists() and any(path.name != LOCK_NAME for path in target.iterdir()) and not resume:
        raise EvalError('OUTPUT_EXISTS')
    if resume and not (target / CHECKPOINT).is_file():
        raise EvalError('INVALID_RESUME_CHECKPOINT')
    cached, metadata = _load_cache(cache_dir, cases, seed, expected_count, rubric_version)
    ordered = list(cases)
    random.Random(seed).shuffle(ordered)
    ordered = [case for case in ordered if case['case_id'] in cached]
    # Verify the entire fixed cohort before spending on its first case.
    prepared = {}
    for case in ordered:
        base = project_case(case, safe_history(rows, case))
        prepared[case['case_id']] = (base, speaker_ids(case, rows, base))
    output = private_directory(out)
    policy = getattr(bridge, 'dispatch_policy', None)
    ensure_run_ledger(output, resume, policy)
    expected = {'format': 'soul-speaker-run-v1', 'seed': seed, 'variant': 'V3', 'conditions': list(CONDITIONS), 'rubric_version': rubric_version,
        'models': models(), 'source_revision': source_revision, 'token_limit': 3000000, 'expected_count': metadata['expected_count'],
        'judge_context': 'original C12 projection and identical time-safe history; no speaker_ids',
        'generation_change': 'speaker_ids only, aliases assigned by first identity appearance within this C12',
        'case_order': [case['case_id'] for case in ordered],
        'source_case_count': len(cases), 'case_sources': {case['case_id']: case_identity(case) for case in cases},
        'cache_directory': str(Path(cache_dir).resolve()), 'cache_metadata': metadata,
        'dispatch_ledger_paths': [str(path) for path in policy.paths] if policy is not None else [str(output / 'dispatch.jsonl')]}
    config = run_configuration(output / CONFIG, expected, resume)
    indexed = {case['case_id']: case for case in ordered}
    ordered = [indexed[identifier] for identifier in config['case_order']]
    checkpoint = output / CHECKPOINT
    saved = _load_records(checkpoint, ordered, seed) if resume else {}
    require_conditions_rubric(saved.values(), rubric_version)
    require_conditions_models(saved.values(), 'RESUME_MODEL_MISMATCH')
    if not resume:
        with checkpoint.open('x', encoding='utf-8'):
            pass
    elif checkpoint.read_bytes() and not checkpoint.read_bytes().endswith(b'\n'):
        raise EvalError('TORN_CHECKPOINT_REQUIRES_SEPARATE_OUTPUT')
    records = [copy.deepcopy(saved.get(case['case_id'], {'case_id': case['case_id'], 'contact_id': case['contact_id'],
        'case_source': case_identity(case), 'seed': seed, 'status': 'not_dispatched', 'reason': None,
        'conditions': {'C12': copy.deepcopy(cached[case['case_id']])}})) for case in ordered]
    for record in records:
        if policy is not None:
            record['dispatch_ledger_paths'] = [str(path) for path in policy.paths]
        _append_checkpoint(checkpoint, record)
    for case, record in zip(ordered, records):
        if record['status'] in ('completed', 'interrupted_unknown'):
            continue
        if bridge.stopped.is_set() or getattr(bridge, 'fatal_code', None):
            break
        attempts_before = policy.snapshot()['attempts'] if policy is not None else None
        try:
            before_case(bridge, policy)
        except StopEgress as error:
            record['reason'] = str(error)
            _append_checkpoint(checkpoint, record)
            break
        record.update(status='interrupted_unknown', reason='IN_FLIGHT_OUTCOME_UNKNOWN', stage='C12+speaker:draft')
        try:
            history = safe_history(rows, case)
            base, aliases = prepared[case['case_id']]
            condition = {'status': 'generating', 'metrics': {}, 'details': {},
                'source': {'variant': 'V3', 'condition': 'C12+speaker', 'seed': seed, 'kind': 'new', 'rubric_version': rubric_version,
                           'models': models()},
                'speaker_ids': aliases}
            record['conditions']['C12+speaker'] = condition
            _append_checkpoint(checkpoint, record)
            started = time.monotonic()
            response = bridge.call('draft', base, history, 'V3', payload={'speaker_ids': aliases})
            condition['generation_latency_ms'] = (time.monotonic() - started) * 1000
            condition['details']['generation'], condition['status'] = response, 'generated'
            _append_checkpoint(checkpoint, record)
            judge = _CheckpointJudge(bridge, record, condition, 'V3', checkpoint, label='C12+speaker')
            started = time.monotonic()
            metrics, judgement = evaluate_reply(response, case, base, history, judge, seed, rubric_version)
            metrics['latency_ms'] = condition['generation_latency_ms'] + (time.monotonic() - started) * 1000
            metrics['tokens'] = token_count(response)
            condition['metrics'], condition['details']['judgement'] = metrics, judgement
            condition['attribution'] = attribution(metrics, 'reply', case, base, judgement, history, judge)
            condition['status'] = 'ok'
            _append_checkpoint(checkpoint, record)
            if not all(_valid(record['conditions'].get(name), name, seed) for name in CONDITIONS):
                raise EvalError('INCOMPLETE_SPEAKER_RESULT')
            record.update(status='completed', reason=None, stage=None)
        except (StopEgress, EvalError) as error:
            record['reason'] = str(error)
            if policy is not None and policy.snapshot()['attempts'] == attempts_before:
                record['status'] = 'not_dispatched'
        except Exception:
            record['reason'] = 'EVALUATION_ERROR'
        _append_checkpoint(checkpoint, record)
    report = speaker_report(records, seed, rubric_version)
    report.update(source_case_count=len(cases), source_revision=config['source_revision'], execution_source_revision=source_revision,
        cache_source_run=metadata['source_run'], judge_context=config['judge_context'], generation_change=config['generation_change'],
        bridge_fatal_code=getattr(bridge, 'fatal_code', None), stop_reason=getattr(bridge, 'stop_reason', None), stopped=bridge.stopped.is_set())
    if policy is not None:
        report['dispatch'], report['dispatch_ledger_paths'] = policy.snapshot(), [str(path) for path in policy.paths]
    write_numbered_report(output, REPORT, report)
    return report
