"""Serial V2/V3 reply pairs with durable private recovery checkpoints.

Only complete pairs contribute effects. A started but unfinished case is never
redispatched on recovery, because its transport outcome may be unknown.
"""
from collections import Counter
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import random
import time

from eval_common import (EvalError, StopEgress, models, private_directory, require_conditions_models, require_models,
                         safe_history, write_json)
from run import aggregate, attribution, bootstrap_ci, evaluate_reply, generation_case, token_count
from run_lock import LOCK_NAME, exclusive_run
from measurement import (ATTRIBUTION_SCOPE, check_rubric, conditions_projection, enrich_differences,
                         require_rubric, require_conditions_rubric)

SEED = 20261027
VARIANTS = ('V2', 'V3')
STATES = ('completed', 'interrupted_unknown', 'not_dispatched')
CHECKPOINT = 'reply-paired.private.jsonl'
REPORT = 'reply-paired.report.json'
CONFIG = 'reply-paired.config.json'
EFFECTS = ('fool_rate', 'stance', 'style', 'assistant_tone', 'fabricated_assertion_rate',
           'fabricated_assertion_count', 'assertion_count', 'latency_ms', 'tokens')
LEGACY_INTERRUPTED = frozenset(('reply-8', 'reply-9'))


def _contact_hash(contact):
    return hashlib.sha256(contact.encode()).hexdigest()[:16]


def _valid_condition(condition, variant, seed):
    if not isinstance(condition, dict) or condition.get('status') != 'ok':
        return False
    if condition.get('source', {}).get('variant') != variant or condition.get('source', {}).get('seed') != seed:
        return False
    metrics = condition.get('metrics', {})
    if not isinstance(metrics, dict) or any(name not in metrics for name in EFFECTS):
        return False
    for name, low, high in (('fool_rate', 0, 1), ('stance', 0, 1), ('style', 1, 5), ('assistant_tone', 0, 1)):
        if type(metrics[name]) is not int or not low <= metrics[name] <= high:
            return False
    bad, count = metrics['fabricated_assertion_count'], metrics['assertion_count']
    if type(bad) is not int or type(count) is not int or not 0 <= bad <= count:
        return False
    ratio = metrics['fabricated_assertion_rate']
    if (not count and ratio is not None) or (count and (type(ratio) not in (int, float) or ratio != bad / count)):
        return False
    latency = metrics['latency_ms']
    if type(latency) not in (int, float) or not math.isfinite(latency) or latency < 0:
        return False
    tokens = metrics['tokens']
    if tokens is not None and (type(tokens) is not int or tokens < 0):
        return False
    details = condition.get('details')
    if not isinstance(details, dict):
        return False
    judgement = details.get('judgement', details)
    return isinstance(judgement, dict) and isinstance(judgement.get('candidate'), str) and bool(judgement['candidate'].strip())


def _read_jsonl(path, tolerate_torn_tail=False):
    try:
        lines = Path(path).read_text(encoding='utf-8').splitlines(keepends=True)
        if tolerate_torn_tail and lines and not lines[-1].endswith('\n'):
            lines.pop()
        records = [json.loads(line) for line in lines if line.strip()]
        if any(not isinstance(record, dict) for record in records):
            raise ValueError()
        return records
    except (ValueError, OSError):
        raise EvalError('INVALID_RESUME_CHECKPOINT') from None


def resume_ledger_paths(directory):
    if directory is None:
        return []
    source = Path(directory).absolute()
    if not source.is_dir():
        raise EvalError('INVALID_RESUME_DIRECTORY')
    source = private_directory(source)
    report_path = source / REPORT
    try:
        if report_path.exists():
            metadata = json.loads(report_path.read_text(encoding='utf-8'))
        elif (source / CHECKPOINT).exists():
            records = _read_jsonl(source / CHECKPOINT, tolerate_torn_tail=True)
            if not records:
                raise ValueError()
            metadata = records[0]
        elif (source / 'reply-V2.report.json').is_file():
            return [source / 'dispatch.jsonl']
        else:
            raise ValueError()
        if not isinstance(metadata, dict):
            raise ValueError()
        paths = metadata.get('dispatch_ledger_paths')
        if not isinstance(paths, list) or not paths or any(not isinstance(path, str) or
                not Path(path).is_absolute() or Path(path).name != 'dispatch.jsonl' for path in paths):
            raise ValueError()
        resolved = [Path(path).resolve() for path in paths]
        if len(resolved) != len(set(resolved)) or resolved[-1] != source / 'dispatch.jsonl':
            raise ValueError()
        return resolved
    except (ValueError, OSError):
        raise EvalError('INVALID_RESUME_DISPATCH_METADATA') from None


def _load_resume(directory, cases, seed, rubric_version='v1'):
    indexed = {case['case_id']: case for case in cases}
    saved = {}
    checkpoint = directory / CHECKPOINT
    if checkpoint.exists():
        for record in _read_jsonl(checkpoint, tolerate_torn_tail=True):
            case_id = record.get('case_id')
            if case_id not in indexed:
                continue
            case = indexed[case_id]
            if record.get('seed') != seed or record.get('contact_id') != case['contact_id'] or record.get('status') not in STATES:
                raise EvalError('RESUME_CASE_SOURCE_MISMATCH')
            if record.get('case_source') != _case_source(case):
                raise EvalError('RESUME_CASE_SOURCE_MISMATCH')
            conditions = record.get('conditions')
            if not isinstance(conditions, dict) or set(conditions) - set(VARIANTS):
                raise EvalError('INVALID_RESUME_CHECKPOINT')
            for variant, condition in conditions.items():
                if condition.get('status') == 'ok' and not _valid_condition(condition, variant, seed):
                    raise EvalError('INCOMPLETE_RESUME_RESULT')
            if record['status'] == 'completed' and not all(_valid_condition(conditions.get(variant), variant, seed) for variant in VARIANTS):
                raise EvalError('INCOMPLETE_RESUME_RESULT')
            saved[case_id] = record
        # A crash can fall between the final durable condition result and the
        # case marker. Both complete results are sufficient evidence to finish
        # that marker without making another request.
        for record in saved.values():
            if all(_valid_condition(record['conditions'].get(variant), variant, seed) for variant in VARIANTS):
                record.update(status='completed', reason=None, stage=None)
        require_conditions_rubric(saved.values(), rubric_version)
        require_conditions_models(saved.values(), 'RESUME_MODEL_MISMATCH')
        return saved

    try:
        report = json.loads((directory / 'reply-V2.report.json').read_text(encoding='utf-8'))
    except (ValueError, OSError):
        raise EvalError('INVALID_RESUME_REPORT') from None
    if report.get('track') != 'reply' or report.get('variant') != 'V2' or report.get('seed') != seed:
        raise EvalError('RESUME_SEED_OR_VARIANT_MISMATCH')
    require_rubric(report, rubric_version)
    report_cases = {}
    for item in report.get('cases_detail', []):
        if item.get('case_id') in report_cases:
            raise EvalError('DUPLICATE_RESUME_CASE')
        report_cases[item.get('case_id')] = item
    seen = set()
    for old in _read_jsonl(directory / 'reply-V2.private.jsonl'):
        case_id = old.get('case_id')
        if case_id not in indexed:
            continue
        if case_id in seen:
            raise EvalError('DUPLICATE_RESUME_CASE')
        seen.add(case_id)
        # The old runner marked every remaining case as transport failed. Only
        # the two known in-flight cases are excluded; failed bodies are unused.
        if case_id in LEGACY_INTERRUPTED or old.get('status') != 'ok':
            continue
        case, metadata = indexed[case_id], report_cases.get(case_id, {})
        condition = {key: copy.deepcopy(old[key]) for key in ('status', 'metrics', 'details', 'attribution') if key in old}
        require_rubric(old.get('source', {}), rubric_version)
        require_models(old.get('source', {}), 'RESUME_MODEL_MISMATCH')
        condition['source'] = {'variant': 'V2', 'seed': seed, 'kind': 'legacy_complete', 'rubric_version': rubric_version,
                               'models': copy.deepcopy(old['source']['models'])}
        if old.get('contact_id') != case['contact_id'] or metadata.get('contact_hash') != _contact_hash(case['contact_id']):
            raise EvalError('RESUME_CASE_SOURCE_MISMATCH')
        if metadata.get('status') != 'ok' or metadata.get('metrics') != condition.get('metrics') or not _valid_condition(condition, 'V2', seed):
            raise EvalError('INCOMPLETE_RESUME_RESULT')
        saved[case_id] = _initial_record(case, seed) | {'conditions': {'V2': condition}}
    for case_id in LEGACY_INTERRUPTED & indexed.keys():
        saved[case_id] = _initial_record(indexed[case_id], seed) | {
            'status': 'interrupted_unknown', 'reason': 'LEGACY_TRANSPORT_OUTCOME_UNKNOWN'}
    require_conditions_rubric(saved.values(), rubric_version)
    return saved


def _case_source(case):
    # Existing case IDs, contact IDs and message primary keys identify source;
    # no new content hash or frozen baseline is introduced.
    return {key: copy.deepcopy(case.get(key)) for key in ('case_id', 'contact_id', 'as_of', 'reference_ids', 'context')}


def _initial_record(case, seed):
    return {'case_id': case['case_id'], 'contact_id': case['contact_id'], 'seed': seed,
            'case_source': _case_source(case), 'status': 'not_dispatched', 'conditions': {}}


def _append_checkpoint(path, record):
    with path.open('a', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + '\n')
        stream.flush()
        os.fsync(stream.fileno())


def case_identity(case):
    return {key: copy.deepcopy(case.get(key)) for key in ('case_id', 'contact_id', 'as_of', 'reference_ids')} | {
        'context_ids': [identifier for turn in case.get('context', [])
                        for identifier in turn.get('message_ids', [turn['message_id']] if 'message_id' in turn else [])]}


def write_durable_json(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def run_configuration(path, expected, resume):
    if not resume:
        write_durable_json(path, expected)
        return expected
    try:
        actual = json.loads(Path(path).read_text(encoding='utf-8'))
        actual.setdefault('rubric_version', 'v1')
        require_models(actual, 'RESUME_MODEL_MISMATCH')
        expected = {'rubric_version': 'v1', **expected}
        if {key: value for key, value in actual.items() if key not in ('case_order', 'source_revision')} != {
                key: value for key, value in expected.items() if key not in ('case_order', 'source_revision')}:
            raise ValueError()
        if len(actual['case_order']) != len(set(actual['case_order'])) or set(actual['case_order']) != set(expected['case_order']):
            raise ValueError()
        return actual
    except (ValueError, KeyError, TypeError, OSError):
        raise EvalError('RESUME_CONFIGURATION_MISMATCH') from None


def ensure_run_ledger(output, resume, policy=None):
    ledger = output / 'dispatch.jsonl'
    if resume:
        if not ledger.is_file() or policy is not None and any(not path.is_file() for path in policy.paths):
            raise EvalError('MISSING_DISPATCH_LEDGER')
    else:
        with ledger.open('x', encoding='utf-8') as stream:
            stream.flush()
            os.fsync(stream.fileno())


def write_numbered_report(output, filename, report):
    sequence = 1
    path = output / filename
    while path.exists():
        sequence += 1
        path = output / filename.replace('.report.json', f'.report-{sequence:04d}.json')
    report['report_sequence'] = sequence
    report['report_file'] = path.name
    write_durable_json(path, report)


def before_case(bridge, policy):
    if policy is not None and hasattr(policy, 'before_case'):
        try:
            policy.before_case()
        except StopEgress as error:
            bridge.stop_reason = getattr(bridge, 'stop_reason', None) or str(error)
            bridge.stopped.set()
            raise


def _ratio_difference(records, seed, repetitions=2000, variants=VARIANTS):
    counts = [tuple(record['conditions'][variant]['metrics'][name] for variant in variants
                    for name in ('fabricated_assertion_count', 'assertion_count')) for record in records]
    def difference(sample):
        totals = [sum(item[index] for item in sample) for index in range(4)]
        return totals[2] / totals[3] - totals[0] / totals[1] if totals[1] and totals[3] else None
    observed = difference(counts)
    result = {'n': len(counts), 'mean': observed, 'ci95': None, 'bootstrap_unit': 'paired_case',
              'definition': f'{variants[1]} sum(fabricated)/sum(assertions) minus {variants[0]} sum(fabricated)/sum(assertions)'}
    if observed is None:
        return result
    rng = random.Random(seed)
    samples = [difference(rng.choices(counts, k=len(counts))) for _ in range(repetitions)]
    valid = sorted(value for value in samples if value is not None)
    result['bootstrap_valid_samples'] = len(valid)
    if valid:
        result['ci95'] = [valid[int(.025 * (len(valid) - 1))], valid[int(.975 * (len(valid) - 1))]]
    return result


def paired_report(records, seed=SEED, rubric_version='v1'):
    require_conditions_rubric(records, rubric_version)
    complete = [record for record in records if record['status'] == 'completed' and
                all(_valid_condition(record['conditions'].get(variant), variant, seed) for variant in VARIANTS)]
    variants = {}
    for variant in VARIANTS:
        rows = [{'case_id': record['case_id'], 'contact_id': record['contact_id']} | record['conditions'][variant]
                for record in complete]
        variants[variant] = aggregate(rows, 'reply', variant, seed)
        variants[variant].pop('cases_detail')
    differences = {name: bootstrap_ci([
        record['conditions']['V3']['metrics'][name] - record['conditions']['V2']['metrics'][name]
        for record in complete if type(record['conditions']['V3']['metrics'].get(name)) in (int, float) and
        type(record['conditions']['V2']['metrics'].get(name)) in (int, float)], seed)
        for name in EFFECTS if name != 'fabricated_assertion_rate'}
    for metric in differences.values():
        metric['bootstrap_unit'] = 'paired_case'
    differences['fabricated_assertion_rate'] = _ratio_difference(complete, seed)
    enrich_differences(differences, complete, VARIANTS, seed)
    contacts = Counter(record['contact_id'] for record in records)
    paired_contacts = Counter(record['contact_id'] for record in complete)
    states = Counter(record['status'] for record in records)
    return {'track': 'reply', 'mode': 'paired', 'variants_order': list(VARIANTS), 'seed': seed,
            'cases': len(records), 'paired_n': len(complete), 'status_counts': {state: states[state] for state in STATES},
            'reused_v2': sum(record['conditions'].get('V2', {}).get('source', {}).get('kind') == 'legacy_complete' for record in records),
            'anonymous_contacts': len(contacts), 'max_cases_per_contact': max(contacts.values(), default=0),
            'paired_anonymous_contacts': len(paired_contacts), 'paired_max_cases_per_contact': max(paired_contacts.values(), default=0),
            'variants': variants, 'paired_differences': differences, 'rubric_version': rubric_version,
            'failure_attribution_scope': ATTRIBUTION_SCOPE,
            'confidence_interval_scope': 'case bootstrap; overlapping contexts/contact correlation are not adjusted',
            'cases_detail': [{'case_id': record['case_id'], 'contact_hash': _contact_hash(record['contact_id']),
                              'status': record['status'], 'reason': record.get('reason'),
                              'conditions': conditions_projection(record, VARIANTS, seed)} for record in records]}


class _CheckpointJudge:
    def __init__(self, bridge, record, condition, variant, checkpoint, label=None):
        self.bridge, self.record, self.condition = bridge, record, condition
        self.variant, self.checkpoint = variant, checkpoint
        self.label = label or variant

    def judge(self, task, data, case, history, rubric):
        self.record['stage'] = self.label + ':' + task
        _append_checkpoint(self.checkpoint, self.record)
        result = self.bridge.judge(task, data, case, history, rubric, variant=self.variant)
        self.condition['details'].setdefault('judge_calls', []).append({'task': task, 'result': result})
        _append_checkpoint(self.checkpoint, self.record)
        return result


@exclusive_run
def run_paired(cases, rows, bridge, out, seed=SEED, resume_from=None, resume=False, source_revision=None, rubric_version='v1'):
    check_rubric(rubric_version)
    if seed != SEED:
        raise EvalError('PAIRED_REQUIRES_SEED_20261027')
    if len({case['case_id'] for case in cases}) != len(cases):
        raise EvalError('DUPLICATE_CASE_ID')
    if resume and resume_from:
        raise EvalError('RESUME_OPTIONS_CONFLICT')
    target = Path(out).absolute().resolve()
    if resume_from is not None and not Path(resume_from).is_dir():
        raise EvalError('INVALID_RESUME_DIRECTORY')
    prior_directory = private_directory(resume_from) if resume_from else None
    if prior_directory is not None and (target == prior_directory or prior_directory in target.parents or target in prior_directory.parents):
        raise EvalError('RESUME_OUTPUT_MUST_BE_SEPARATE')
    if target.exists() and any(path.name != LOCK_NAME for path in target.iterdir()) and not resume:
        raise EvalError('OUTPUT_EXISTS')
    resume_directory = target if resume else prior_directory
    saved = _load_resume(resume_directory, cases, seed, rubric_version) if resume_directory else {}
    output = private_directory(out)
    policy = getattr(bridge, 'dispatch_policy', None)
    ensure_run_ledger(output, resume, policy)
    checkpoint = output / CHECKPOINT
    # Exclusive creation prevents accidental overwrite, including concurrent runs.
    if not resume:
        with checkpoint.open('x', encoding='utf-8'):
            pass
    elif not checkpoint.is_file() or checkpoint.read_bytes() and not checkpoint.read_bytes().endswith(b'\n'):
        raise EvalError('TORN_CHECKPOINT_REQUIRES_SEPARATE_OUTPUT')
    ordered = list(cases)
    random.Random(seed).shuffle(ordered)
    expected = {'format': 'soul-paired-run-v1', 'seed': seed, 'variants': list(VARIANTS), 'rubric_version': rubric_version,
                'models': models(), 'source_revision': source_revision, 'case_order': [case['case_id'] for case in ordered],
                'case_sources': {case['case_id']: case_identity(case) for case in cases},
                'dispatch_ledger_paths': [str(path) for path in policy.paths] if policy is not None else [str(output / 'dispatch.jsonl')]}
    config = run_configuration(output / CONFIG, expected, resume)
    indexed = {case['case_id']: case for case in cases}
    ordered = [indexed[identifier] for identifier in config['case_order']]
    records = [copy.deepcopy(saved.get(case['case_id'], _initial_record(case, seed))) for case in ordered]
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
        record['status'] = 'interrupted_unknown'
        record['reason'] = 'IN_FLIGHT_OUTCOME_UNKNOWN'
        try:
            history = safe_history(rows, case)
            safe = generation_case(case, history)
            for variant in VARIANTS:
                if _valid_condition(record['conditions'].get(variant), variant, seed):
                    continue
                started = time.monotonic()
                condition = {'status': 'generating', 'metrics': {}, 'details': {},
                             'source': {'variant': variant, 'seed': seed, 'kind': 'new', 'rubric_version': rubric_version,
                                        'models': models()}}
                record['conditions'][variant] = condition
                record['stage'] = variant + ':draft'
                _append_checkpoint(checkpoint, record)
                response = bridge.call('draft', safe, history, variant)
                condition['details']['generation'] = response
                condition['generation_latency_ms'] = (time.monotonic() - started) * 1000
                condition['status'] = 'generated'
                _append_checkpoint(checkpoint, record)
            for variant in VARIANTS:
                condition = record['conditions'][variant]
                if _valid_condition(condition, variant, seed):
                    continue
                started = time.monotonic()
                judge = _CheckpointJudge(bridge, record, condition, variant, checkpoint)
                response = condition['details']['generation']
                metrics, judgement = evaluate_reply(response, case, safe, history, judge, seed, rubric_version)
                metrics['latency_ms'] = condition['generation_latency_ms'] + (time.monotonic() - started) * 1000
                metrics['tokens'] = token_count(response)
                condition['details']['judgement'] = judgement
                condition['metrics'] = metrics
                condition['attribution'] = attribution(metrics, 'reply', case, safe, judgement, history, judge)
                condition['status'] = 'ok'
                _append_checkpoint(checkpoint, record)
            if not all(_valid_condition(record['conditions'].get(variant), variant, seed) for variant in VARIANTS):
                raise EvalError('INCOMPLETE_PAIRED_RESULT')
            record.update(status='completed', reason=None, stage=None)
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
    report = paired_report(records, seed, rubric_version)
    report['bridge_fatal_code'] = getattr(bridge, 'fatal_code', None)
    report['stop_reason'] = getattr(bridge, 'stop_reason', None)
    report['stopped'] = bridge.stopped.is_set()
    report['stopped_after_refusal'] = report['stop_reason'] in ('HTTP_401', 'HTTP_403', 'APPROVAL_DENIED')
    report['source_revision'] = config['source_revision']
    report['execution_source_revision'] = source_revision
    if policy is not None:
        report['dispatch'] = policy.snapshot()
        report['dispatch_ledger_paths'] = [str(path) for path in policy.paths]
    write_numbered_report(output, REPORT, report)
    return report
