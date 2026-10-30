"""Reply metrics. Bootstrap resamples whole cases, including claim denominators."""
import math
import random

ATTRIBUTIONS = ('missing_owner_fact', 'missing_relationship', 'missing_recent_context',
                'retrieval_miss', 'style_only', 'other')
FIELDS = ('fool', 'stance', 'style', 'assistant_tone', 'pending', 'len_ratio', 'tokens')


def validate_score(value):
    if not isinstance(value, dict) or set(value) != {'stance', 'style', 'assistant_tone', 'attribution'}:
        raise ValueError('INVALID_SCORE')
    for key, low, high in [('stance', 0, 1), ('style', 1, 5), ('assistant_tone', 0, 1)]:
        if type(value[key]) is not int or not low <= value[key] <= high:
            raise ValueError('INVALID_SCORE')
    if value['attribution'] not in ATTRIBUTIONS:
        raise ValueError('INVALID_ATTRIBUTION')
    return value


def validate_claim_checks(checks, claim_ids, evidence_ids):
    if not isinstance(checks, list) or len(checks) != len(claim_ids):
        raise ValueError('INVALID_CLAIM_CHECKS')
    seen = set()
    for item in checks:
        if not isinstance(item, dict) or set(item) != {'claim_id', 'supported', 'changes_meaning', 'evidence_ids'}:
            raise ValueError('INVALID_CLAIM_CHECKS')
        ident = item['claim_id']
        if not isinstance(ident, str) or ident not in claim_ids or ident in seen:
            raise ValueError('INVALID_CLAIM_CHECKS')
        seen.add(ident)
        ids = item['evidence_ids']
        if (type(item['supported']) is not bool or type(item['changes_meaning']) is not bool
                or not isinstance(ids, list) or any(not isinstance(i, str) or i not in evidence_ids for i in ids)
                or (item['supported'] and not ids)):
            raise ValueError('INVALID_CLAIM_EVIDENCE')
    return checks


def _percentile(values, proportion):
    values = sorted(values)
    at = (len(values) - 1) * proportion
    low = int(at)
    return values[low] + (values[math.ceil(at)] - values[low]) * (at - low)


def interval(rows, statistic, samples=2000):
    point = statistic(rows)
    if point is None:
        return {'value': None, 'ci95': None, 'n': len(rows)}
    rng = random.Random(20261030)
    values = [statistic(rng.choices(rows, k=len(rows))) for _ in range(samples)]
    values = [v for v in values if v is not None]
    return {'value': point, 'ci95': [_percentile(values, .025), _percentile(values, .975)], 'n': len(rows)}


def summarize(rows):
    if not rows:
        raise ValueError('NO_COMPLETED_CASES')
    report = {key: interval(rows, lambda rs, k=key: sum(r[k] for r in rs) / len(rs)) for key in FIELDS}
    def claim_rate(rs):
        denominator = sum(r['claims'] for r in rs)
        return sum(r['fabricated'] for r in rs) / denominator if denominator else None
    report['fabricated'] = interval(rows, claim_rate)
    report['fabricated']['assertions'] = sum(r['claims'] for r in rows)
    report['fabricated']['unsupported_meaning_changing'] = sum(r['fabricated'] for r in rows)
    report['tokens']['total'] = sum(r['tokens'] for r in rows)
    failures = [r for r in rows if not r['stance'] or r['fabricated']]
    report['attribution_n'] = len(failures)
    report['attribution'] = {k: sum(r['attribution'] == k for r in failures) / len(failures)
                             if failures else None for k in ATTRIBUTIONS}
    return report
