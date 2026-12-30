"""Independent PIP-298. Supply percentages via stdin. No source series is saved."""
import hashlib
import json
import sys
from decimal import Decimal as D, getcontext
from math import prod
from pathlib import Path

getcontext().prec = 50
INITIAL = D(40000)
PAY = D(4000)
FUNDS = ['SPMO', 'MTUM', 'IVV']
CHARGES = {'zero': (D(0), D(0)), 'base': (D(1), D('0.0005')),
           'stress': (D(1), D('0.002'))}
HERE = Path(__file__).resolve().parent
ZERO = D(0)


def amount(x):
    return float(round(x, 2))


def after_trade(cash, charge):
    """Net liquidation wealth immediately after committing all dollars."""
    ticket, rate = charge
    assert cash > ticket
    return cash - 2 * (ticket + rate * cash) / (1 + rate)


def compound(value, factor, charge):
    # The variable sale charge is already reserved as part of value.
    return value + (value + charge[0]) * (factor - 1)


def reserve(value, ticket):
    for count in range(12, 0, -1):
        left = value - PAY * count - ticket
        if left >= INITIAL:
            return count, left
    return 0, value


def budget(factors, charge):
    assert len(factors) == 10
    value = after_trade(INITIAL, charge)
    funded, observed = [], []
    misses = []
    for year, factor in enumerate(factors, 2016):
        value = compound(value, factor, charge)
        if year == 2020:
            savings = value
        if 2020 <= year <= 2024:
            count, value = reserve(value, charge[0])
            funded.append(count)
            misses.extend(f'{year + 1}-{month:02d}' for month in range(count + 1, 13))
        if year >= 2020:
            observed.append(value)
    withdrawals = sum(funded) * PAY
    assert len(misses) + sum(funded) == 60 and value == observed[-1]
    return dict(installments=funded, paid=sum(funded), first_miss=next(iter(misses), None),
                savings=amount(savings), ending=amount(value), withdrawn=amount(withdrawals),
                change_from_savings=amount(value - savings),
                spending_period_gain=amount(value + withdrawals - savings),
                investment_gain=amount(value + withdrawals - INITIAL),
                minimum_remaining=amount(min(observed)),
                under_principal=[2020 + k for k, v in enumerate(observed) if v < INITIAL])


def factors_for(table, lag, n):
    selected, factors, changes = [], [], []
    incumbent = 'SPMO'
    for i in range(n):
        if lag and i >= lag:
            other = 'MTUM' if incumbent == 'SPMO' else 'SPMO'
            observed = [table[k][i - lag] for k in (other, incumbent)]
            if None in observed:
                raise ValueError('unpriced signal')
            if observed[0] > observed[1]:
                incumbent = other
                changes.append(i)
        if table[incumbent][i] is None:
            raise ValueError('unpriced holding')
        factors.append(table[incumbent][i])
        selected.append(incumbent)
    return factors, changes, selected


def net_path(factors, charge, switches=()):
    values = [INITIAL]
    current = after_trade(INITIAL, charge)
    for i, growth in enumerate(factors):
        if i in switches:
            current = after_trade(current, charge)
        current = compound(current, growth, charge)
        values.append(current)
    return values


def account(factors, charge, switches=()):
    path = net_path(factors, charge, switches)
    fresh = [net_path([f], charge)[-1] for f in factors[:10]]
    omit = factors.copy()
    top = factors[:10].index(max(factors[:10]))
    omit[top] = D(1)
    muted = net_path(omit, charge, switches)
    worst_drawdown = min(x / max(path[:i + 1]) - 1 for i, x in enumerate(path[:11]))
    return dict(first=amount(path[1]), subsequent_gain=amount(path[10] - path[1]),
                first_half=amount(path[5]),
                second_half=amount(net_path(factors[5:10], charge, [i - 5 for i in switches if i > 5])[-1]),
                worst_fresh=amount(min(fresh)), best_fresh=amount(max(fresh)),
                fresh_losses=[2016 + i for i, v in enumerate(fresh) if v < INITIAL],
                fresh_hits=sum(v >= 88000 for v in fresh),
                annual_drawdown_pct=float(round(worst_drawdown * 100, 6)),
                largest_year=2016 + top, no_best_120=amount(muted[10]), no_best_126=amount(muted[11]),
                at_120=amount(path[10]), at_126=amount(path[11]),
                gain_2026=amount(path[11] - path[10]))


def switches(table, charge, lag):
    fac, changes, names = factors_for(table, lag, 11)
    actual = net_path(fac, charge, changes)
    first_last = net_path(fac, charge)
    results = dict(switch_years=[2016 + i for i in changes], holdings=names,
                   outcomes=account(fac, charge, changes))
    for n in (10, 11):
        deltas = {name: amount(actual[n] - net_path(table[name], charge)[n]) for name in FUNDS[:2]}
        results[str(n)] = dict(loss_from_switch_costs=amount(first_last[n] - actual[n]),
                               difference_vs_static=deltas,
                               switches=sum(i < n for i in changes))
    return results


def month_check(years, months, charge):
    v = net_path(years, charge)[-1]
    deltas = []
    for f in months:
        new = compound(v, f, charge)
        deltas.append(new - v)
        v = new
    return dict(endpoint=amount(v), monthly_gains_at_least_4000=sum(x >= PAY for x in deltas),
                monthly_losses=sum(x < 0 for x in deltas), worst=amount(min(deltas)),
                worst_month=deltas.index(min(deltas)) + 1)


def robust(table, name, charge, partial_band):
    # Monotone within fixed decisions. If reserve counts coincide at both
    # endpoints, induction shows that all intermediate scenarios agree.
    paths, schedules = [], []
    for sign in (-1, 1):
        series = [f + sign * D('0.00005') for f in table[name][:10]]
        series.append(partial_band[sign == 1])
        paths.append(net_path(series, charge))
        schedules.append(budget(series[:10], charge)['installments'])
    return dict(range_120=[amount(path[10]) for path in paths],
                range_126=[amount(path[11]) for path in paths],
                reserve_counts_stable=schedules[0] == schedules[1],
                always_below_all_targets=all(paths[1][i] < INITIAL + PAY * m
                                             for i, m in [(1, 12), (10, 120), (11, 126)]))


def factors(values):
    return [1 + D(x) / 100 for x in values]


def audit(src):
    table, monthly, bands = {}, {}, {}
    ans = {}
    for name in FUNDS:
        row = src[name]
        annual, monthly[name] = factors(row['annual']), factors(row['monthly'])
        assert len(annual) == 10 and len(monthly[name]) == 6
        half = factors([row['direct']])[0] if 'direct' in row else prod(monthly[name])
        table[name] = annual + [half]
        assert all(f > 0 and f.is_finite() for f in table[name] + monthly[name])
        cagr = [(prod(annual[-h:]) ** (D(1) / h) - 1) * 100 for h in (1, 5, 10)]
        assert all(abs(observed - D(filed)) < D('0.0101')
                   for observed, filed in zip(cagr, row['check'], strict=True))
        eps = D(row['monthly_unit']) / 200
        mrange = [prod(f + sign * eps for f in monthly[name]) for sign in (-1, 1)]
        bands[name] = ([half - D('0.00005'), half + D('0.00005')] if 'direct' in row else mrange)
        assert max(bands[name][0], mrange[0]) <= min(bands[name][1], mrange[1])
        ans[name] = dict(rebuilt_annualized_pct=[float(round(v, 6)) for v in cagr],
                         nport_h1_pct=float(round((prod(monthly[name]) - 1) * 100, 8)),
                         nport_range_pct=[float(round((v - 1) * 100, 8)) for v in mrange])
    ans['ranking_stable'] = all(abs(x - y) > D('0.0001')
                               for x, y in zip(table['SPMO'][:10], table['MTUM'][:10]))
    for label, fee in CHARGES.items():
        ans[label] = {
            'retained': {k: account(v, fee) for k, v in table.items()},
            'delayed': switches(table, fee, 2),
            'same_close': switches(table, fee, 1),
            'reserves': {k: budget(v[:10], fee) for k, v in table.items()},
            'h1_months': {k: month_check(v[:10], monthly[k], fee) for k, v in table.items()},
            'rounding': {k: robust(table, k, fee, bands[k]) for k in FUNDS},
            'eight_dollar_immediate_liquidation': amount(after_trade(D(8), fee))}
    return ans


def examples():
    assert reserve(D(44000), 1) == (0, D(44000))
    assert reserve(D(44001), 1) == (1, INITIAL)
    assert reserve(D(88000), 0) == (12, INITIAL)
    assert reserve(D(150000), 1) == (12, D(101999))
    assert budget([D(1)] * 10, CHARGES['zero'])['paid'] == 0
    trial = {'SPMO': [1, 1, 1, 1], 'MTUM': [2, 1, 1, 1]}
    assert factors_for(trial, 2, 4)[2] == ['SPMO', 'SPMO', 'MTUM', 'MTUM']
    trial['MTUM'][0] = None
    try:
        factors_for(trial, 2, 4)
    except ValueError as err:
        assert str(err) == 'unpriced signal'
    else:
        raise AssertionError('used a missing signal')


if __name__ == '__main__':
    examples()
    if '--test' in sys.argv:
        print('7 synthetic cases passed')
    else:
        inputs = json.load(sys.stdin, parse_float=D, parse_int=D)
        results = audit(inputs)
        for name, p in [('program', HERE / 'check.py'), ('plan', HERE.parent / 'Plan.md'),
                        ('scope', HERE / 'Scope.md')]:
            results[name + '_sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
        results['input_sha256'] = hashlib.sha256(json.dumps(
            inputs, default=str, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        print(json.dumps(results, indent=2))
