"""EXP-008: bounded V3 context ablation using private, resumable triples."""
from collections import Counter
import copy
import json
from pathlib import Path
import random
import time

from build_sets import merge_turns
from eval_common import (EvalError, StopEgress, models, private_directory, project_case, require_conditions_models,
                         require_models, safe_history)
from paired_reply import (SEED, STATES, EFFECTS, _append_checkpoint, _contact_hash, _read_jsonl,
    _valid_condition, _ratio_difference, _CheckpointJudge, before_case, case_identity,
    run_configuration, write_numbered_report, ensure_run_ledger)
from run import aggregate, attribution, bootstrap_ci, evaluate_reply, token_count
from run_lock import LOCK_NAME, exclusive_run
from measurement import (ATTRIBUTION_SCOPE, check_rubric, conditions_projection, enrich_differences,
                         require_rubric, require_conditions_rubric)

CONDITIONS = ('C12', 'C40', 'C12+R')
CHECKPOINT = 'reply-context.private.jsonl'
CONFIG = 'reply-context.config.json'
REPORT = 'reply-context.report.json'


def _valid(condition, name, seed):
    return _valid_condition(condition, 'V3', seed) and condition['source'].get('condition') == name


def select_c40(case, rows, turns=None):
    turns = merge_turns(rows) if turns is None else turns
    excluded = set(case.get('reference_ids', []))
    earlier = [turn for turn in turns if turn['contact_id'] == case['contact_id'] and
               turn['last_timestamp'] < case['as_of'] and not excluded.intersection(turn['message_ids'])]
    return project_case(case | {'context': earlier[-40:]}, safe_history(rows, case))


def _retrieval_case(base, history, bridge):
    result = bridge.select_context(base, history, 'C12+R')
    if not isinstance(result, dict) or result.get('until') != base['as_of'] - 1:
        raise EvalError('INVALID_CONTEXT_SELECTION')
    context, retrieved = result.get('context'), result.get('retrieved_ids')
    if not isinstance(context, list) or not isinstance(retrieved, list) or len(retrieved) > 5 or any(
            not isinstance(identifier, str) for identifier in retrieved) or len(retrieved) != len(set(retrieved)):
        raise EvalError('INVALID_CONTEXT_SELECTION')
    known = {message['message_id']: message for message in history}
    base_ids = [message['message_id'] for message in base['context']]
    selected_ids = [message.get('message_id') for message in context if isinstance(message, dict)]
    earliest = min((message['timestamp'] for message in base['context']), default=base['as_of'])
    if len(selected_ids) != len(context) or len(selected_ids) != len(set(selected_ids)) or set(selected_ids) != set(base_ids) | set(retrieved):
        raise EvalError('INVALID_CONTEXT_SELECTION')
    if any(message.get('message_id') not in known or message != known[message['message_id']] or
           message.get('contact_id') != base['contact_id'] or message.get('timestamp', base['as_of']) >= base['as_of'] for message in context):
        raise EvalError('INVALID_CONTEXT_SELECTION')
    if set(retrieved) & set(base_ids) or any(known[identifier]['timestamp'] >= earliest for identifier in retrieved):
        raise EvalError('INVALID_CONTEXT_SELECTION')
    return base | {'context': context}, retrieved


def _load_cache(directory, cases, seed, rubric_version='v1'):
    if directory is None:
        return {}, set(), None
    if not Path(directory).is_dir():
        raise EvalError('INVALID_C12_CACHE')
    source = private_directory(directory)
    try:
        metadata = json.loads((source / 'c12-cache.metadata.json').read_text(encoding='utf-8'))
        require_rubric(metadata, rubric_version)
        require_models(metadata, 'CACHE_MODEL_MISMATCH')
        expected = {'format': 'soul-context-cache-v1', 'experiment': 'EXP-007', 'seed': seed, 'variant': 'V3', 'condition': 'C12'}
        if any(metadata.get(key) != value for key, value in expected.items()) or not isinstance(metadata.get('source_run'), str):
            raise ValueError()
        completed, unknown = metadata['completed_case_ids'], metadata['interrupted_case_ids']
        if any(not isinstance(items, list) or any(not isinstance(identifier, str) for identifier in items) or
               len(items) != len(set(items)) for items in (completed, unknown)) or set(completed) & set(unknown):
            raise ValueError()
        indexed = {case['case_id']: case for case in cases}
        sources = metadata['case_sources']
        if set(sources) != set(completed) | set(unknown) or any(identifier not in indexed or
                sources[identifier] != case_identity(indexed[identifier]) for identifier in sources):
            raise ValueError()
        cached = {}
        for record in _read_jsonl(source / 'c12-cache.private.jsonl'):
            identifier = record['case_id']
            value = record['condition']
            require_rubric(value.get('source', {}), rubric_version)
            case = indexed[identifier]
            if identifier not in completed or identifier in cached or record.get('contact_id') != case['contact_id'] or record.get('as_of') != case['as_of']:
                raise ValueError()
            if not _valid(value, 'C12', seed) or value['source'].get('source_run') != metadata['source_run'] or value['source'].get('kind') != 'exp007_complete':
                raise ValueError()
            cached[identifier] = value
        if set(cached) != set(completed):
            raise ValueError()
        require_conditions_rubric([{'conditions': cached}], rubric_version)
        require_conditions_models([{'conditions': cached}], 'CACHE_MODEL_MISMATCH')
        return cached, set(unknown), metadata
    except (ValueError, KeyError, TypeError, OSError):
        raise EvalError('INVALID_C12_CACHE') from None


def _new_record(case, seed, cached, unknown):
    identifier = case['case_id']
    return {'case_id': identifier, 'contact_id': case['contact_id'], 'seed': seed,
        'case_source': case_identity(case), 'status': 'interrupted_unknown' if identifier in unknown else 'not_dispatched',
        'reason': 'INHERITED_EXP007_INTERRUPTED_UNKNOWN' if identifier in unknown else None,
        'inherited_interrupted_unknown': identifier in unknown,
        'conditions': {'C12': copy.deepcopy(cached[identifier])} if identifier in cached else {}}


def _load_records(path, cases, seed):
    indexed = {case['case_id']: case for case in cases}
    saved = {}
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


def _differences(records, alternative, seed):
    metrics = {name: bootstrap_ci([
        record['conditions'][alternative]['metrics'][name] - record['conditions']['C12']['metrics'][name]
        for record in records if type(record['conditions'][alternative]['metrics'].get(name)) in (int, float) and
        type(record['conditions']['C12']['metrics'].get(name)) in (int, float)], seed)
        for name in EFFECTS if name != 'fabricated_assertion_rate'}
    for metric in metrics.values():
        metric['bootstrap_unit'] = 'paired_case'
    metrics['fabricated_assertion_rate'] = _ratio_difference(records, seed, variants=('C12', alternative))
    return enrich_differences(metrics, records, ('C12', alternative), seed)


def context_report(records, seed=SEED, rubric_version='v1'):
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
    complete_contacts = Counter(record['contact_id'] for record in completed)
    counts = Counter(record['status'] for record in records)
    reused = lambda record: record['conditions'].get('C12', {}).get('source', {}).get('kind') == 'exp007_complete'
    return {'experiment': 'EXP-008', 'track': 'reply', 'mode': 'context', 'variant': 'V3', 'seed': seed,
        'conditions_order': list(CONDITIONS), 'cases': len(records), 'triple_n': len(completed), 'rubric_version': rubric_version,
        'failure_attribution_scope': ATTRIBUTION_SCOPE,
        'status_counts': {state: counts[state] for state in STATES}, 'reused_c12': sum(map(reused, records)),
        'reused_c12_in_completed_triples': sum(map(reused, completed)),
        'inherited_interrupted_unknown': sum(record.get('inherited_interrupted_unknown', False) for record in records),
        'anonymous_contacts': len(contacts), 'max_cases_per_contact': max(contacts.values(), default=0),
        'completed_anonymous_contacts': len(complete_contacts), 'completed_max_cases_per_contact': max(complete_contacts.values(), default=0),
        'conditions': conditions, 'paired_differences': {name + '-C12': _differences(completed, name, seed) for name in CONDITIONS[1:]},
        'confidence_interval_scope': 'case bootstrap; overlapping contexts/contact correlation are not adjusted',
        'generation_tokens_scope': 'complete triples including cached EXP-007 C12; judges excluded; fresh dispatch budget excludes cache',
        'cases_detail': [{'case_id': record['case_id'], 'contact_hash': _contact_hash(record['contact_id']),
            'status': record['status'], 'reason': record.get('reason'),
            'conditions': conditions_projection(record, CONDITIONS, seed),
            'retrieved_ids': record['conditions'].get('C12+R', {}).get('selection', {}).get('retrieved_ids', [])} for record in records]}


@exclusive_run
def run_context_eval(cases, rows, bridge, out, cache_dir=None, seed=SEED, resume=False, max_completed=40, source_revision=None, rubric_version='v1'):
    check_rubric(rubric_version)
    if seed != SEED or type(max_completed) is not int or not 1 <= max_completed <= 40:
        raise EvalError('INVALID_CONTEXT_EVAL_OPTIONS')
    if len({case['case_id'] for case in cases}) != len(cases):
        raise EvalError('DUPLICATE_CASE_ID')
    target = Path(out).absolute().resolve()
    if cache_dir is not None:
        source = Path(cache_dir).absolute().resolve()
        if target == source or target in source.parents or source in target.parents:
            raise EvalError('CACHE_OUTPUT_MUST_BE_SEPARATE')
    if target.exists() and any(path.name != LOCK_NAME for path in target.iterdir()) and not resume:
        raise EvalError('OUTPUT_EXISTS')
    if resume and not (target / CHECKPOINT).is_file():
        raise EvalError('INVALID_RESUME_CHECKPOINT')
    cached, unknown, cache_metadata = _load_cache(cache_dir, cases, seed, rubric_version)
    output = private_directory(out)
    policy = getattr(bridge, 'dispatch_policy', None)
    ensure_run_ledger(output, resume, policy)
    ordered = list(cases)
    random.Random(seed).shuffle(ordered)
    expected = {'format': 'soul-context-run-v1', 'seed': seed, 'variant': 'V3', 'conditions': list(CONDITIONS), 'rubric_version': rubric_version,
        'models': models(), 'source_revision': source_revision, 'max_completed': max_completed, 'token_limit': 3000000,
        'judge_context': 'original C12 projection and identical time-safe history for every condition',
        'dispatch_ledger_paths': [str(path) for path in policy.paths] if policy is not None else [str(output / 'dispatch.jsonl')],
        'case_order': [case['case_id'] for case in ordered], 'case_sources': {case['case_id']: case_identity(case) for case in cases},
        'cache_directory': str(Path(cache_dir).resolve()) if cache_dir is not None else None, 'cache_metadata': cache_metadata}
    config = run_configuration(output / CONFIG, expected, resume)
    indexed = {case['case_id']: case for case in cases}
    ordered = [indexed[identifier] for identifier in config['case_order']]
    checkpoint = output / CHECKPOINT
    saved = _load_records(checkpoint, cases, seed) if resume else {}
    require_conditions_rubric(saved.values(), rubric_version)
    require_conditions_models(saved.values(), 'RESUME_MODEL_MISMATCH')
    if not resume:
        with checkpoint.open('x', encoding='utf-8'):
            pass
    elif checkpoint.read_bytes() and not checkpoint.read_bytes().endswith(b'\n'):
        raise EvalError('TORN_CHECKPOINT_REQUIRES_SEPARATE_OUTPUT')
    records = [copy.deepcopy(saved.get(case['case_id'], _new_record(case, seed, cached, unknown))) for case in ordered]
    for record in records:
        if policy is not None:
            record['dispatch_ledger_paths'] = [str(path) for path in policy.paths]
        _append_checkpoint(checkpoint, record)
    turns = merge_turns(rows)
    completed_count = sum(record['status'] == 'completed' for record in records)
    for case, record in zip(ordered, records):
        if record['status'] in ('completed', 'interrupted_unknown'):
            continue
        if completed_count >= max_completed or bridge.stopped.is_set() or getattr(bridge, 'fatal_code', None):
            break
        attempts_before = policy.snapshot()['attempts'] if policy is not None else None
        try:
            before_case(bridge, policy)
        except StopEgress as error:
            record['reason'] = str(error)
            _append_checkpoint(checkpoint, record)
            break
        record.update(status='interrupted_unknown', reason='IN_FLIGHT_OUTCOME_UNKNOWN')
        try:
            history = safe_history(rows, case)
            base = project_case(case, history)
            retrieval, retrieved_ids = _retrieval_case(base, history, bridge)
            selected = {'C12': base, 'C40': select_c40(case, rows, turns), 'C12+R': retrieval}
            for name in CONDITIONS:
                if _valid(record['conditions'].get(name), name, seed):
                    continue
                condition = {'status': 'generating', 'metrics': {}, 'details': {},
                    'source': {'variant': 'V3', 'condition': name, 'seed': seed, 'kind': 'new', 'rubric_version': rubric_version,
                               'models': models()},
                    'selection': {'context_ids': [message['message_id'] for message in selected[name]['context']],
                                  'retrieved_ids': retrieved_ids if name == 'C12+R' else [], 'until': case['as_of'] - 1}}
                record['conditions'][name] = condition
                record['stage'] = name + ':draft'
                _append_checkpoint(checkpoint, record)
                started = time.monotonic()
                response = bridge.call('draft', selected[name], history, 'V3')
                condition['generation_latency_ms'] = (time.monotonic() - started) * 1000
                condition['details']['generation'] = response
                condition['status'] = 'generated'
                _append_checkpoint(checkpoint, record)
            for name in CONDITIONS:
                condition = record['conditions'][name]
                if _valid(condition, name, seed):
                    continue
                judge = _CheckpointJudge(bridge, record, condition, 'V3', checkpoint, label=name)
                started = time.monotonic()
                response = condition['details']['generation']
                metrics, judgement = evaluate_reply(response, case, base, history, judge, seed, rubric_version)
                metrics['latency_ms'] = condition['generation_latency_ms'] + (time.monotonic() - started) * 1000
                metrics['tokens'] = token_count(response)
                condition['metrics'], condition['details']['judgement'] = metrics, judgement
                condition['attribution'] = attribution(metrics, 'reply', case, base, judgement, history, judge)
                condition['status'] = 'ok'
                _append_checkpoint(checkpoint, record)
            if not all(_valid(record['conditions'].get(name), name, seed) for name in CONDITIONS):
                raise EvalError('INCOMPLETE_CONTEXT_RESULT')
            record.update(status='completed', reason=None, stage=None)
            completed_count += 1
        except StopEgress as error:
            record['reason'] = str(error)
            if policy is not None and policy.snapshot()['attempts'] == attempts_before:
                record['status'] = 'not_dispatched'
        except EvalError as error:
            record['reason'] = str(error)
            if policy is not None and policy.snapshot()['attempts'] == attempts_before:
                record['status'] = 'not_dispatched'
        except Exception:
            record['reason'] = 'EVALUATION_ERROR'
        _append_checkpoint(checkpoint, record)
    report = context_report(records, seed, rubric_version)
    report.update(max_completed=max_completed, source_revision=config['source_revision'], execution_source_revision=source_revision,
        judge_context=config['judge_context'],
        bridge_fatal_code=getattr(bridge, 'fatal_code', None), stop_reason=getattr(bridge, 'stop_reason', None), stopped=bridge.stopped.is_set())
    if policy is not None:
        report['dispatch'] = policy.snapshot()
        report['dispatch_ledger_paths'] = [str(path) for path in policy.paths]
    write_numbered_report(output, REPORT, report)
    return report
