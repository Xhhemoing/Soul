"""Body-free reply measurements, paired score intervals and time sensitivity.

Newcombe method 10 is an approximate score interval combining marginal Wilson
score limits with the sample phi correlation for paired binary outcomes (no
continuity correction). At a constant
marginal phi is undefined; zero is used, giving the uncorrelated score bound.
The exact McNemar test is conditional on discordant pairs, two sided, doubled
smaller Binomial(d, 1/2) tail. Neither method adjusts contact/time dependence.

Time sensitivity resamples whole UTC calendar days floor(as_of / 86400), retaining
all complete pairs in a selected day. It is descriptive, not an independence
claim. No timestamp is inferred for old records lacking as_of.
"""
from collections import Counter, defaultdict
import math
import random
import statistics

from eval_common import EvalError

REPLY_METRICS = ('fool_rate', 'stance', 'style', 'assistant_tone', 'assertion_count',
                 'fabricated_assertion_count', 'fabricated_assertion_rate', 'latency_ms', 'tokens')
BINARY_METRICS = ('fool_rate', 'stance', 'assistant_tone')
NEWCOMBE_METHOD = 'approximate paired Wilson score interval, Newcombe method 10, no continuity correction'
CONDITION_STATUSES = frozenset(('generating', 'generated', 'ok'))
ATTRIBUTION_SCOPE = '裁判的猜测'


def check_rubric(version):
    if version not in ('v1', 'v2'):
        raise EvalError('INVALID_RUBRIC_VERSION')
    return version


def require_rubric(value, version):
    if value.get('rubric_version', 'v1') != check_rubric(version):
        raise EvalError('RUBRIC_VERSION_MISMATCH')


def require_conditions_rubric(records, version):
    for record in records:
        for condition in record.get('conditions', {}).values():
            require_rubric(condition.get('source', {}), version)
            details = condition.get('details', {})
            judgement = details.get('judgement', details)
            if isinstance(judgement, dict) and 'rubric_version' in judgement:
                require_rubric(judgement, version)


def ai_position(case_id, seed):
    return random.Random(str(seed) + ':' + case_id).choice(('A', 'B'))


def metric_projection(metrics):
    # Explicit scalars only: never copy arbitrary metric keys or nested values.
    return {name: value if type(value := metrics.get(name)) in (int, float) and math.isfinite(value) else None
            for name in REPLY_METRICS}


def condition_projection(condition, case_id, seed):
    condition = condition or {}
    status = condition.get('status')
    status = status if type(status) is str and status in CONDITION_STATUSES else None
    details = condition.get('details', {})
    details = details if isinstance(details, dict) else {}
    judgement = details.get('judgement', details)
    judgement = judgement if isinstance(judgement, dict) else {}
    side = judgement.get('ai_side')
    provenance = 'recorded' if side in ('A', 'B') else 'missing'
    legacy = ('rubric_version' not in condition.get('source', {}) or
              condition.get('source', {}).get('kind') == 'legacy_complete')
    if provenance == 'missing' and legacy and condition.get('status') == 'ok' and seed is not None:
        side, provenance = ai_position(case_id, seed), 'seed_derived_legacy'
    return {'status': status, 'metrics': metric_projection(condition.get('metrics', {})),
            'ai_side': side if side in ('A', 'B') else None, 'ai_side_source': provenance,
            'rubric_version': condition.get('source', {}).get('rubric_version', 'v1')}


def conditions_projection(record, names, seed):
    return {name: condition_projection(record.get('conditions', {}).get(name), record['case_id'], seed)
            for name in names}


def interval_status(ci, n, *, independent_units=None):
    if not n:
        status = 'unavailable'
    elif independent_units is not None and independent_units < 2:
        status = 'insufficient_blocks'
    elif ci is None:
        status = 'unavailable'
    elif ci[0] == ci[1]:
        status = 'degenerate'
    else:
        status = 'estimated'
    return {'ci_status': status, 'supports_directional_conclusion': False,
            'interpretation': 'descriptive interval only; degenerate or sparse samples do not establish equivalence or safety'}


def _wilson(success, n):
    z = 1.959963984540054
    p, z2 = success / n, z * z
    center = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0., center - half), min(1., center + half)


def paired_binary(pairs):
    """Return alternative minus baseline; missing/non-binary values are excluded."""
    valid = [(left, right) for left, right in pairs if type(left) is int and type(right) is int
             and left in (0, 1) and right in (0, 1)]
    table = Counter(str(left) + str(right) for left, right in valid)
    n, discordant = len(valid), table['01'] + table['10']
    result = {'binary_paired_n': n, 'mcnemar_exact': {'discordant': discordant,
              'table': {key: table[key] for key in ('00', '01', '10', '11')},
              'p_two_sided': None, 'method': 'two-sided doubled smaller exact binomial tail'},
              'newcombe_ci95': None, 'newcombe_ci_status': 'unavailable', 'newcombe_method': NEWCOMBE_METHOD}
    if not n:
        return result
    # Integer summation avoids factorial overflow and premature float rounding.
    tail = sum(math.comb(discordant, k) for k in range(min(table['01'], table['10']) + 1))
    result['mcnemar_exact']['p_two_sided'] = min(1., 2 * tail / (1 << discordant))
    left_n, right_n = table['10'] + table['11'], table['01'] + table['11']
    left, right = left_n / n, right_n / n
    ll, lu = _wilson(left_n, n)
    rl, ru = _wilson(right_n, n)
    denominator = math.sqrt(left_n * (n - left_n) * right_n * (n - right_n))
    correlation = (table['11'] * table['00'] - table['10'] * table['01']) / denominator if denominator else 0.
    lower_terms, upper_terms = (right - rl, lu - left), (ru - right, left - ll)
    def width(terms):
        a, b = terms
        return math.sqrt(max(0., a * a + b * b - 2 * correlation * a * b))
    difference = right - left
    result['newcombe_ci95'] = [max(-1., difference - width(lower_terms)), min(1., difference + width(upper_terms))]
    result['newcombe_ci_status'] = interval_status(result['newcombe_ci95'], n)['ci_status']
    result['newcombe_phi'] = correlation if denominator else None
    result['newcombe_boundary_rule'] = 'undefined phi uses zero correlation'
    return result


def time_block_sensitivity(records, names, metric, seed, repetitions=2000):
    blocks = defaultdict(list)
    missing_time, missing_metric = 0, 0
    ratio = metric == 'fabricated_assertion_rate'
    for record in records:
        stamp = record.get('case_source', {}).get('as_of')
        if type(stamp) not in (int, float) or not math.isfinite(stamp):
            missing_time += 1
            continue
        metrics = [record['conditions'][name].get('metrics', {}) for name in names]
        if ratio:
            values = tuple(item.get(key) for item in metrics for key in ('fabricated_assertion_count', 'assertion_count'))
            valid = all(type(x) is int for x in values) and 0 <= values[0] <= values[1] and 0 <= values[2] <= values[3]
        else:
            values = tuple(item.get(metric) for item in metrics)
            valid = all(type(x) in (int, float) and math.isfinite(x) for x in values)
        if not valid:
            missing_metric += 1
            continue
        blocks[math.floor(stamp / 86400)].append(values)
    def effect(sample):
        if not sample:
            return None
        if ratio:
            totals = [sum(row[index] for row in sample) for index in range(4)]
            return totals[2] / totals[3] - totals[0] / totals[1] if totals[1] and totals[3] else None
        return statistics.fmean(right - left for left, right in sample)
    groups = [blocks[key] for key in sorted(blocks)]
    rows = [row for group in groups for row in group]
    observed, ci = effect(rows), None
    rng, samples = random.Random(seed), []
    if len(groups) >= 2 and observed is not None:
        for _ in range(repetitions):
            value = effect([row for group in rng.choices(groups, k=len(groups)) for row in group])
            if value is not None:
                samples.append(value)
        samples.sort()
        if samples:
            ci = [samples[int(.025 * (len(samples) - 1))], samples[int(.975 * (len(samples) - 1))]]
    return {'bootstrap_unit': 'UTC_day_of_as_of', 'block_seconds': 86400, 'blocks': len(groups),
            'included_n': len(rows), 'missing_as_of_n': missing_time, 'missing_metric_n': missing_metric,
            'mean': observed, 'ci95': ci, 'bootstrap_valid_samples': len(samples),
            'scope': 'sensitivity only; UTC days resampled intact; contact and cross-day dependence remain',
            **interval_status(ci, len(rows), independent_units=len(groups))}


def enrich_differences(differences, records, names, seed):
    for metric, effect in differences.items():
        effect.update(interval_status(effect.get('ci95'), effect['n']))
        effect['missing_metric_n'] = len(records) - effect['n']
        if metric in BINARY_METRICS:
            effect.update(paired_binary([(record['conditions'][names[0]]['metrics'].get(metric),
                                         record['conditions'][names[1]]['metrics'].get(metric)) for record in records]))
        effect['as_of_block_sensitivity'] = time_block_sensitivity(records, names, metric, seed)
    return differences
