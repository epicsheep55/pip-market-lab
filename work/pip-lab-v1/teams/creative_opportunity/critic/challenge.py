"""Synthetic, offline falsification examples. No historical data or scoring imports."""
import hashlib
import json
import math
import pathlib
import sys
from datetime import date
from fractions import Fraction as F
from itertools import accumulate
from operator import mul
from statistics import median

HERE = pathlib.Path(__file__).resolve().parent
PLAN = '7708ee8265e076659346b2f76864ef7f72a3446876685dd3657c62bd1027470d'
STAKE = 620000
CASES = {'standard': (20, 3100), 'stress': (50, 6200)}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def net(ratio, case):
    bps, fee = CASES[case]
    return math.floor(STAKE * ratio * F(10000 - bps, 10000)**2) - STAKE - fee*2


def squared_positive(x, y):
    """Exact order equivalent to maximizing Pearson over strictly positive values."""
    n = len(x)
    assert n == len(y) == 28
    x0 = [n*t - sum(x) for t in x]
    y0 = [n*t - sum(y) for t in y]
    dot = sum(a*b for a, b in zip(x0, y0))
    if dot <= 0:
        return None
    return dot**2 / (sum(t*t for t in x0) * sum(t*t for t in y0))


def traces():
    # Each history spans 28 complete days before the divergence and one final day.
    # The C-D return pattern is the inverse of A-B. F is constant throughout.
    groups = {'A': (101, 103), 'B': (101, 103), 'C': (103, 101), 'D': (103, 101),
              'E': (100, 100), 'F': (100, 100), 'G': (101, 103)}
    today = {'A': 96, 'B': 101, 'C': 94, 'D': 94, 'E': 101, 'F': 101, 'G': 102}
    return {s: list(accumulate([F(x, 100) for x in (rates*14 + (today[s],))], mul,
                                 initial=F(100))) for s, rates in groups.items()}


def rank(table):
    assert all(len(v) == 30 for v in table.values())
    n = len(table)
    above = {s for s, v in table.items() if v[-1] > v[-8]}
    history = {s: [v[i] / v[i-1] - 1 for i in range(1, 29)] for s, v in table.items()}
    peers = {}
    for lhs in sorted(table):
        scores = []
        for rhs in sorted(table):
            if lhs != rhs and (score := squared_positive(history[lhs], history[rhs])):
                scores.append((-score, rhs))
        if scores:
            peers[lhs] = min(scores)[1]
    daily = {s: v[-1] / v[-2] for s, v in table.items()}
    possible = []
    if n >= 4 and 2 * len(above) > n:
        for s in above.intersection(peers):
            ratio = daily[peers[s]] / daily[s]
            if daily[s] < 1 and net(ratio, 'stress') > 0:
                possible.append((-ratio, s))
    old = min((r, s) for s, r in daily.items())
    mid = median(daily.values())
    return dict(peers=peers, selected=min(possible)[1] if possible else None,
                weekly_up=len(above), median_daily_pct=float(100*(mid-1)),
                old_choice=old[1] if mid > 1 and mid-old[0] >= F(3, 100) else None)


def restored(ending, entry=96):
    # Yesterday: 100 for both. At D: 96 and 100. Both finish at the same price.
    return {case: {'laggard': net(F(ending)/entry, case), 'peer': net(F(ending, 100), case)}
            for case in CASES}


def dates():
    def window(tag, start, stop):
        n = (date.fromisoformat(stop) - date.fromisoformat(start)).days
        hours = range(0, 24*n-97, 120)
        assert all(h+97 < 24*n for h in hours)
        assert len(hours) == n//5
        return dict(name=tag, days=n, maximum_sales=len(hours),
                    maximum_disjoint_spans_on_daily_grid=(n-5)//34+1)

    bounds = {'majors': ('2024-08-01', '2025-08-01', '2026-02-01', '2026-08-01'),
              'solana': ('2025-01-01', '2025-12-01', '2026-06-01', '2026-12-01')}
    return {group: [window('full', x[0], x[-1])] +
                   [window(t, a, b) for t, a, b in zip(['first', 'validation', 'later'], x, x[1:])]
            for group, x in bounds.items()}


def main():
    assert sys.version_info[:2] == (3, 12)
    assert sha(HERE.parent / 'Plan.md') == PLAN
    table = traces()
    choices = rank(table)
    assert choices['selected'] == 'A' and choices['old_choice'] == 'C'
    assert choices['peers']['A'] == 'B' and 'F' not in choices['peers']
    # Swapping the final day must have no effect on peer identification.
    altered = {s: x[:-1] + [x[-2]*F(10 if s == 'A' else 1, 2)] for s, x in table.items()}
    assert rank(altered)['peers'] == choices['peers']
    assert rank(altered)['selected'] is None
    lag = [F(x, 100) for x in (1, 3)*14]
    fast = [t + F(1, 100) for t in lag]
    assert squared_positive(lag, fast) == 1
    drift = math.prod((1+x)/(1+y) for x, y in zip(lag, fast))
    assert 0 < drift < 1
    hurdle = F(632401, STAKE) / F(995, 1000)**2
    assert net(hurdle, 'stress') == 1
    assert net(hurdle - F(1, 10**12), 'stress') == 0
    assert net(F(100, 96), 'stress') > 0
    assert net(F(100, 99), 'standard') < 0
    scenarios = {'only_peer_drops': restored(96), 'both_fall': restored(92),
                 'laggard_recovers': restored(100), 'late_entry_99': restored(100, 99)}
    assert all(scenarios['only_peer_drops'][c]['peer'] <
               scenarios['only_peer_drops'][c]['laggard'] < 0 for c in CASES)
    assert all(scenarios['both_fall'][c]['peer'] <
               scenarios['both_fall'][c]['laggard'] < 0 for c in CASES)
    assert all(scenarios['laggard_recovers'][c]['laggard'] > 0 for c in CASES)
    assert all(scenarios['late_entry_99'][c]['laggard'] < 0 for c in CASES)
    out = dict(plan_sha256=PLAN, script_sha256=sha(pathlib.Path(__file__)),
               units='microdollars unless labeled', type='synthetic only', ranking=choices,
               prior_correlation_one_28d_ratio_change_pct=float((drift-1)*100),
               latest_day_effect_on_peers=0, minimum_positive_stress_gain_pct=float((hurdle-1)*100),
               stress_floor_boundary_net=net(hurdle, 'stress'), ratios_restored=scenarios,
               first_100_slots_required_days=500, capacity=dates())
    data = json.dumps(out, indent=2, sort_keys=True)+'\n'
    dst = HERE / 'Synthetic.json'
    if dst.exists():
        assert dst.read_bytes() == data.encode()
    else:
        dst.write_bytes(data.encode())
    print(data)


if __name__ == '__main__':
    main()
