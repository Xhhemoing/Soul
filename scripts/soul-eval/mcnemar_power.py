"""Exact-test power planning for independent, identically distributed binary pairs.

q = P(01) + P(10) is the unconditional discordance probability.
delta = P(01) - P(10) is the unconditional net effect, so abs(delta) <= q.
For n total pairs, D ~ Binomial(n, q), and B | D=d ~ Binomial(d, r),
where r=(1+delta/q)/2 when q>0. Concordant pairs need no further split.

Reject iff min(1, 2*sum(comb(d,k), k=0..min(B,d-B))/2**d) <= alpha.
The reported power sums this rejection probability over random D; it never
replaces D with its expectation or uses an asymptotic/normal approximation.
This is the doubled smaller-tail conditional two-sided test in measurement.py,
not mid-p or an unconditional exact test. Integer comparisons determine its
rejection region exactly for the supplied binary float alpha; probability sums
use double precision (very small tails may underflow).

Sequential search returns the FIRST n meeting the target. Discrete power can
decrease with n, so binary search would be invalid. Runtime is O(max_pairs**2),
with O(max_pairs) memory; the explicit limit prevents accidental unbounded work.
The iid assumption excludes contact/time clustering, multiplicity, attrition,
and judge error. Real planning inputs remain for M1-8; there are no data reads.

Synthetic example: python mcnemar_power.py --q .3 --delta .15 --max-pairs 2000
Library: exact_power(n, q, delta, alpha=.05) -> float;
required_pairs(q, delta, alpha=.05, power=.8, max_pairs=2000) -> JSON-safe dict.
CLI exit 0 includes an explicit target_not_reached result; invalid input exits 2.
"""
import argparse
import json
import math


MAX_PAIRS = 5000
METHOD = 'conditional two-sided exact McNemar, doubled smaller binomial tail'
ASSUMPTIONS = ('independent identically distributed complete binary pairs; fixed q and delta; '
               'no clustering, multiplicity, attrition or judge-error adjustment')


def _number(name, value):
    if type(value) not in (int, float):
        raise ValueError(f'{name} must be a finite number')
    try:
        value = float(value)
    except OverflowError as error:
        raise ValueError(f'{name} must be a finite number') from error
    if not math.isfinite(value):
        raise ValueError(f'{name} must be a finite number')
    return value


def _model(q, delta, alpha):
    q, delta, alpha = (_number(name, value) for name, value in
                       (('q', q), ('delta', delta), ('alpha', alpha)))
    if not 0 <= q <= 1:
        raise ValueError('q must satisfy 0 <= q <= 1')
    if abs(delta) > q:
        raise ValueError('delta must satisfy abs(delta) <= q')
    if not 0 < alpha < 1:
        raise ValueError('alpha must satisfy 0 < alpha < 1')
    return q, delta, alpha


def _count(name, value, minimum):
    if type(value) is not int or not minimum <= value <= MAX_PAIRS:
        raise ValueError(f'{name} must be an integer in [{minimum}, {MAX_PAIRS}]')


def _binomial(n, p):
    """Normalized mode-outward recurrence avoids p**n / factorial underflow."""
    weights = [0.] * (n + 1)
    if p == 0 or p == 1:
        weights[n if p == 1 else 0] = 1.
        return weights
    mode = min(n, int((n + 1) * p))
    weights[mode] = 1.
    for k in range(mode, 0, -1):
        weights[k - 1] = weights[k] * (k / (n - k + 1)) * ((1 - p) / p)
    for k in range(mode, n):
        weights[k + 1] = weights[k] * ((n - k) / (k + 1)) * (p / (1 - p))
    scale = math.fsum(weights)
    return [weight / scale for weight in weights]


def _conditional_powers(maximum, r, alpha):
    """Yield Pr(reject | D=d), d=0..maximum, with exact integer cutoffs.

    If S(d,c)=sum(comb(d,k), k<=c), then S(d+1,c)=2*S(d,c)-comb(d,c).
    Carry the previous cutoff forward, extending it while the exact alpha
    comparison holds. The two tails cannot overlap because alpha < 1.
    """
    numerator, denominator = alpha.as_integer_ratio()
    cutoff, tail, coefficient = -1, 0, 0
    yield 0.
    for d in range(1, maximum + 1):
        tail = 2 * tail - coefficient
        if cutoff >= 0:
            coefficient = coefficient * d // (d - cutoff)
        candidate = (coefficient * (d - cutoff) // (cutoff + 1)
                     if cutoff >= 0 else 1)
        while cutoff + 1 <= (d - 1) // 2:
            if 2 * (tail + candidate) * denominator > numerator * (1 << d):
                break
            cutoff += 1
            tail += candidate
            coefficient = candidate
            candidate = coefficient * (d - cutoff) // (cutoff + 1)
        if cutoff < 0:
            yield 0.
        elif r == 0 or r == 1:
            yield 1.
        else:
            probabilities = _binomial(d, r)
            yield min(1., math.fsum(probabilities[:cutoff + 1]
                                    + probabilities[d - cutoff:]))


def _mixture(n, q, conditional):
    if q == 0:
        return 0.
    if q == 1:
        return conditional[n]
    return min(1., math.fsum(weight * value for weight, value in
                            zip(_binomial(n, q), conditional)))


def exact_power(pairs, q, delta, alpha=.05):
    """Unconditional rejection probability at a total pair count, 0..MAX_PAIRS."""
    _count('pairs', pairs, 0)
    q, delta, alpha = _model(q, delta, alpha)
    if q == 0:
        return 0.
    # Reflection makes the direction symmetry explicit without changing power.
    r = (1 + abs(delta) / q) / 2
    conditional = list(_conditional_powers(pairs, r, alpha))
    return _mixture(pairs, q, conditional)


def required_pairs(q, delta, alpha=.05, power=.8, max_pairs=2000):
    """Find the first n>=1 meeting 0<power<1, or report the searched range."""
    _count('max_pairs', max_pairs, 1)
    q, delta, alpha = _model(q, delta, alpha)
    power = _number('power', power)
    if not 0 < power < 1:
        raise ValueError('power must satisfy 0 < power < 1')
    result = {'status': 'target_not_reached', 'required_pairs': None,
              'achieved_power': None, 'searched_through': max_pairs,
              'max_power_in_range': 0., 'max_power_pairs': 1,
              'parameters': {'q': q, 'delta': delta, 'alpha': alpha,
                             'power': power, 'max_pairs': max_pairs},
              'method': METHOD, 'assumptions': ASSUMPTIONS,
              'search': 'ascending exhaustive first crossing, not monotone binary search',
              'numeric': 'exact integer rejection cutoffs; double precision probability sums',
              'scope': 'planning only; real inputs pending M1-8'}
    if q == 0:
        return result
    r = (1 + abs(delta) / q) / 2
    conditional = []
    for n, probability in enumerate(_conditional_powers(max_pairs, r, alpha)):
        conditional.append(probability)
        if n == 0:
            continue
        achieved = _mixture(n, q, conditional)
        if achieved > result['max_power_in_range']:
            result['max_power_in_range'], result['max_power_pairs'] = achieved, n
        if achieved >= power:
            result.update(status='achieved', required_pairs=n, achieved_power=achieved,
                          searched_through=n)
            return result
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--q', type=float, required=True, help='unconditional discordance probability')
    parser.add_argument('--delta', type=float, required=True,
                        help='unconditional signed net effect; abs(delta) <= q')
    parser.add_argument('--alpha', type=float, default=.05, help='two-sided alpha, strictly between 0 and 1')
    parser.add_argument('--power', type=float, default=.8, help='target power, strictly between 0 and 1')
    parser.add_argument('--max-pairs', type=int, default=2000, help=f'search limit, 1..{MAX_PAIRS}')
    args = parser.parse_args(argv)
    try:
        result = required_pairs(args.q, args.delta, args.alpha, args.power, args.max_pairs)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
