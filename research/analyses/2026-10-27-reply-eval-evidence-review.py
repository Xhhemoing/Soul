"""Recompute the statistics cited in 2026-10-27-reply-eval-evidence-review.md.

Standard library only. Case ids and token means come from committed run records;
other counts are copied from the experiment cards named next to each constant.
No network calls and no private data:

    python -B research/analyses/2026-10-27-reply-eval-evidence-review.py
"""
import json
import math
import random
import sys
from pathlib import Path

EXPERIMENTS = Path(__file__).resolve().parents[1] / 'experiments'
EXP7 = 'EXP-007-real-three-tracks/runs/2026-10-27-03-paired-recovery-interrupted.json'
EXP8_FIRST = 'EXP-008-context-selection/runs/2026-10-27-01-interrupted.json'
EXP8 = 'EXP-008-context-selection/runs/2026-10-27-02-resumed.json'
EXP9 = 'EXP-009-speaker-representation/runs/2026-10-27-01-interrupted.json'
SEED = 20261027  # --seed of EXP-007/008/009; run.py seeds the blind A/B side with f'{seed}:{case_id}'
Z_ALPHA, Z_POWER = 1.959964, 0.841621  # two-sided alpha 0.05, power 0.80


def load(path):
    return json.loads((EXPERIMENTS / path).read_text(encoding='utf-8'))


def case_ids(path, *keys, status='completed'):
    node = load(path)
    for key in keys:
        node = node[key]
    return {row['case_id'] for row in node if status is None or row['status'] == status}


def ai_side(case_id):
    return random.Random(f'{SEED}:{case_id}').choice(('A', 'B'))


def binomial(n, p):
    return [math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(n + 1)]


def position_only_tail(at_a, at_b, fooled):
    """Largest P(at least `fooled`) for a judge that calls side A human with any fixed probability q."""
    best = 0.0
    for step in range(1001):
        pa, pb = binomial(at_a, step / 1000), binomial(at_b, 1 - step / 1000)
        best = max(best, sum(x * y for i, x in enumerate(pa) for j, y in enumerate(pb) if i + j >= fooled))
    return best


def pairs_needed(delta, psi):
    """Connor (1987) McNemar sample size for paired difference delta with discordant share psi."""
    return (Z_ALPHA * math.sqrt(psi) + Z_POWER * math.sqrt(psi - delta ** 2)) ** 2 / delta ** 2


def detectable(n, psi):
    if pairs_needed(psi, psi) > n:
        return None
    low, high = 1e-9, psi
    for _ in range(100):
        middle = (low + high) / 2
        low, high = (middle, high) if pairs_needed(middle, psi) > n else (low, middle)
    return high


def chi_square(failures, attempts):
    rate = sum(failures) / sum(attempts)
    return sum((f - n * rate) ** 2 * (1 / (n * rate) + 1 / (n * (1 - rate))) for f, n in zip(failures, attempts))


def allocations(total, caps):
    if len(caps) == 1:
        if total <= caps[0]:
            yield (total,)
        return
    for first in range(min(total, caps[0]) + 1):
        for rest in allocations(total - first, caps[1:]):
            yield (first, *rest)


def exact_homogeneity(failures, attempts):
    """Fixed-denominator reference only; ignores adaptive stopping/segment selection.

    Multivariate hypergeometric allocation is exact under fixed segment lengths,
    which the historical stopped runs do not satisfy. Not valid IID evidence.
    """
    observed, whole = chi_square(failures, attempts), math.comb(sum(attempts), sum(failures))
    p = sum(math.prod(math.comb(n, f) for n, f in zip(attempts, alloc)) / whole
            for alloc in allocations(sum(failures), attempts) if chi_square(alloc, attempts) >= observed - 1e-9)
    return observed, p


def wilson(failures, n, z=Z_ALPHA):
    rate, z2 = failures / n, z * z
    centre, half = rate + z2 / (2 * n), z * math.sqrt(rate * (1 - rate) / n + z2 / (4 * n * n))
    return (centre - half) / (1 + z2 / n), (centre + half) / (1 + z2 / n)


def first_stops(rate_at, horizon, run_limit, min_attempts, rate_trips):
    """P(the rule first stops right after attempt t), t = 0..horizon, for independent failures."""
    minimum = [0] + [next((f for f in range(t + 1) if rate_trips(t, f)), t + 1) for t in range(1, horizon + 1)]
    alive, stops = {(0, 0): 1.0}, [0.0] * (horizon + 1)
    for t in range(1, horizon + 1):
        p, nxt = rate_at(t), {}
        for (failed, run), weight in alive.items():
            for state, chance in (((failed + 1, run + 1), p), ((failed, 0), 1 - p)):
                if state[1] >= run_limit or (t >= min_attempts and state[0] >= minimum[t]):
                    stops[t] += weight * chance
                else:
                    nxt[state] = nxt.get(state, 0.0) + weight * chance
        alive = nxt
    return stops


def fisher_two_sided(a, n1, c, n2):
    total, k = n1 + n2, a + c
    pmf = {x: math.comb(n1, x) * math.comb(n2, k - x) / math.comb(total, k) for x in range(max(0, k - n2), min(n1, k) + 1)}
    return sum(v for v in pmf.values() if v <= pmf[a] * (1 + 1e-9))


# Current: dispatch_policy.py as described in the EXP-008/009 cards. Alternative: the comparison rule in the review.
CURRENT = dict(run_limit=3, min_attempts=20, rate_trips=lambda t, f: 10 * f > t)
ALTERNATIVE = dict(run_limit=5, min_attempts=50, rate_trips=lambda t, f: wilson(f, t)[0] > 0.05)
def main():
    sys.stdout.reconfigure(encoding='utf-8')
    e7 = case_ids(EXP7, 'paired_results', 'cases_detail')
    e8 = case_ids(EXP8, 'results', 'cases_detail')
    e9 = case_ids(EXP9, 'results', 'cases_detail')
    legacy_v2 = case_ids(EXP7, 'recovery', 'legacy_v2_cached', status=None)
    cached = e7 & e8
    print('## 用例')
    print(f'EXP-007 配对 {len(e7)}；EXP-008 三条件 {len(e8)}，其中沿用 EXP-007 V3 缓存 {len(cached)}；'
          f'EXP-009 {len(e9)}，全在缓存内：{e9 <= cached}')
    print(f'至少一个条件完整评分的不同用例：{len(e7 | legacy_v2 | e8 | e9)}')

    # Fooled counts are the cards' fool_rate × n (EXP-007 card table, EXP-008/009 card tables).
    print('\n## 盲判位置')
    for label, ids, fooled in (('EXP-007', e7, {'V2': 4, 'V3': 6}),
                               ('EXP-008', e8, {'C12': 27, 'C40': 27, 'C12+R': 25}),
                               ('EXP-009', e9, {'C12': 4, 'C12+speaker': 4})):
        at_a = sum(ai_side(case) == 'A' for case in ids)
        at_b = len(ids) - at_a
        tails = '，'.join(f'{name} {k}/{len(ids)} 时 {position_only_tail(at_a, at_b, k):.3f}' for name, k in fooled.items())
        print(f'{label}: AI 在 A 位 {at_a}/{len(ids)}，纯位置上限 {max(at_a, at_b) / len(ids):.1%}；'
              f'随机位置偏好下至少观测值的最大概率：{tails}')
    # EXP-007 V3 fooled 6/13 and its 3 uncached cases hold ≤3; EXP-009's 5 cached cases hold 4.
    low, high = max(6 - len(e7 - cached), 4), min(6, len(cached))
    print(f'缓存 {len(cached)} 例 fool {low}–{high}；新生成 {len(e8 - cached)} 例 {27 - high}–{27 - low}')

    print('\n## 统计功效（α=0.05 双侧，80% 功效，Connor 1987）')
    for delta in (0.10, 0.15):
        cells = []
        for psi in (0.1, 0.2, 0.3):
            cells.append(f'ψ={psi}: ' + (f'{pairs_needed(delta, psi):.1f}' if delta <= psi else '不可达'))
        print(f'检出 +{delta * 100:.0f}pp 所需对数：' + '；'.join(cells))
    for n in (40, 117):
        cells = []
        for psi in (0.1, 0.2, 0.3):
            value = detectable(n, psi)
            cells.append(f'ψ={psi}: ' + (f'{value * 100:.1f}pp' if value else '不可达'))
        print(f'n={n} 可检出：' + '；'.join(cells))
    one_sided = next(n for n in range(1, 500) if 0.05 ** (1 / n) >= 0.95)
    two_sided = next(n for n in range(1, 500) if 1 - 0.025 ** (1 / n) <= 0.05)
    print(f'零编造时 95% 上界 ≤5% 所需断言：单侧 {one_sided}，Clopper-Pearson {two_sided}')
    # Attempts and transport failures per real replay segment (non-200 results in each card's ledger table).
    segments = (('EXP-007 旧 P2', 39, 2), ('EXP-007 配对恢复', 138, 5), ('EXP-008 首段', 149, 4),
                ('EXP-008 续跑', 390, 4), ('EXP-009', 26, 3))
    attempts, failures = [n for _, n, _ in segments], [f for _, _, f in segments]
    pooled = sum(failures) / sum(attempts)
    low, high = wilson(sum(failures), sum(attempts))
    observed, exact = exact_homogeneity(failures, attempts)
    asymptotic = math.exp(-observed / 2) * (1 + observed / 2)  # chi-square survival, df=4
    print('\n## 连接稳定性')
    print(f'合计 {sum(failures)}/{sum(attempts)} = {pooled:.2%}，固定样本量 Wilson 95% 参考 [{low:.2%}, {high:.2%}]')
    print(f'固定分母参考 χ²={observed:.2f}（df={len(segments) - 1}），渐近 p={asymptotic:.4f}，精确条件 p={exact:.4f}')
    print('以上区间/p 值未校正数据依赖停止与段落选择，不能作为拒绝稳定/IID过程的显著性证据。')
    for label, k in (('EXP-009', 26 / 5), ('EXP-007 配对', 138 / 13), ('EXP-008', 539 / 40)):
        print(f'{label}: 账本尝试/完成 ≈ {k:.1f}，一例中途中断概率 ≈ {1 - (1 - pooled) ** k:.1%}')

    print('\n## 停止规则（独立同分布失败，精确 DP）')
    for rate in (pooled, 0.04):
        for name, rule in (('现行', CURRENT), ('对照', ALTERNATIVE)):
            stops = first_stops(lambda t: rate, 600, **rule)
            cells = '/'.join(f'{sum(stops[:n + 1]):.2%}' for n in (150, 300, 600))
            print(f'p={rate:.2%} {name}：150/300/600 次内误停 {cells}')
    for name, rule in (('现行', CURRENT), ('对照', ALTERNATIVE)):
        stops = first_stops(lambda t: 0.02 if t <= 100 else 0.20, 1000, **rule)
        early, running, delay = sum(stops[:101]), 0.0, None
        for t in range(101, 1001):
            running += stops[t] / (1 - early)
            if delay is None and running >= 0.5:
                delay = t - 100
        print(f'{name}：失败率在第 100 次后由 2% 升到 20%，检出延迟中位数 {delay} 次（前 100 次已误停 {early:.2%}）')

    print('\n## 其他')
    print(f'EXP-006 V0 6/60 vs V3 28/60，两独立样本 Fisher 双侧 p={fisher_two_sided(6, 60, 28, 60):.2e}'
          '（同一 60 例的配对数据，有效分母未记录）')
    first, resumed = load(EXP8_FIRST)['results'], load(EXP8)['results']
    n1, n = first['triple_n'], resumed['triple_n']
    for condition in ('C12', 'C40', 'C12+R'):
        m1 = first['conditions'][condition]['metrics']['tokens']['mean']
        m = resumed['conditions'][condition]['metrics']['tokens']['mean']
        later = (m * n - m1 * n1) / (n - n1)
        print(f'EXP-008 {condition} 平均生成 tokens：首段 {n1} 例 {m1:.0f}，续跑 {n - n1} 例 {later:.0f}（{later / m1 - 1:+.1%}）')


if __name__ == '__main__':
    main()
