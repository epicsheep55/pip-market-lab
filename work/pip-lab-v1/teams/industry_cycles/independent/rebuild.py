"""PIP-274. Standalone decimal replay with positions kept at gross marked value.

Use Python 3.12 -B. Read only the source archive and the independent source_check.
Store only aggregate statistics, never a copy of published observations.
"""
from decimal import Decimal as D, getcontext
from hashlib import sha256
from itertools import groupby, takewhile
from math import prod
from statistics import median
import json
from pathlib import Path
import sys
from source_check import HERE, library, fixtures as reader_fixtures

getcontext().prec = 36
ZERO = D(0)
INITIAL = D(40000)
PAY = D(4000)
EMPTY = (ZERO,) * 12
ALL = tuple(range(12))
DECIMALS = D('.01')
INFLATION = tuple(D("1.03") ** (D(m)/12) for m in range(361))


def mandate(rows):
    """Rank by the growth of one dollar discounted by downside risk."""
    assert len(rows) == 12
    choices = []
    for index, path in enumerate(zip(*rows, strict=True)):
        growth = prod(path) - 1
        if growth > 0:
            risk = sum(((1-x)**2 for x in path if x < 1), D('.0001'))
            # Square the positive score. This preserves order without rounding a root.
            choices.append((-(growth**2 / risk), index))
    choices.sort()
    return tuple(i for score, i in choices[:3]), D(len(choices))/36


def history(data, t):
    assert t >= 13
    return mandate(data[t-13:t-1])


def advance(cash, positions, due, plan, returns, fee):
    """Settle redemptions, purchases and one payment in a single cash ledger.

    For n current buyers the target mark p satisfies
    p*(1-fee)/weight = cash + (1-fee)*sum(old) - due - 2*fee*sum(p-old)_buyers.
    Check each existing mark from smallest to largest to solve for n.
    """
    selected, weight = plan
    budget = cash + (1-fee)*sum(positions) - due
    assert budget >= 0
    if not selected:
        return budget, EMPTY
    divisor = (1-fee) / weight
    numerator = budget
    for previous in sorted(positions[i] for i in selected):
        if previous * divisor >= numerator:
            break
        divisor += 2*fee
        numerator += 2*fee*previous
    target = numerator / divisor
    post = [ZERO] * 12
    for i in selected:
        post[i] = target
    deltas = [new-old for new, old in zip(post, positions)]
    buys = sum(x for x in deltas if x > 0)
    sells = -sum(x for x in deltas if x < 0)
    uninvested = cash + sells*(1-fee) - due - buys*(1+fee)
    nav = uninvested + (1-fee)*sum(post)
    tol = D('1e-30') * max(INITIAL, nav)
    assert uninvested >= -tol and abs(target*(1-fee) - nav*weight) <= tol
    assert abs(nav + 2*fee*buys - budget) <= tol
    return max(uninvested, ZERO), tuple(m*r for m, r in zip(post, returns))


def simulate(months, fee, wait, index=False):
    cash, positions = INITIAL, EMPTY
    liquid = [INITIAL]
    checks = []
    for k, (plan, factors) in enumerate(months, start=1):
        due = ZERO
        if wait is not None and k > wait:
            scalar = INFLATION[k-1] if index else 1
            checks.append(liquid[-1] >= (INITIAL+PAY)*scalar)
            if checks[-1]:
                due = PAY*scalar
        if plan is None:
            if k == 1:
                positions = (INITIAL/(12*(1+fee)),)*12
                cash = ZERO
            if due:
                fraction_kept = 1 - due/liquid[-1]
                positions = tuple(x*fraction_kept for x in positions)
            positions = tuple(p*r for p,r in zip(positions, factors))
        else:
            cash, positions = advance(cash, positions, due, plan, factors, fee)
        liquid.append(cash + (1-fee)*sum(positions))
    return liquid, checks


def metric_path(path):
    peak = INITIAL
    worst = ZERO
    for m in path:
        peak = max(m, peak)
        worst = max(worst, 1-m/peak)
    hit = next((i for i in range(12, len(path)) if path[i] - path[i-12] >= 12*PAY), None)
    return worst, hit


def payment_run(checks):
    immediate = sum(1 for _ in takewhile(bool, checks))
    longest = max((len(list(g)) for k, g in groupby(checks) if k), default=0)
    return len(checks), sum(checks), immediate, longest


def cash_round(n):
    return float(n.quantize(DECIMALS))


def stats(which, fee, dates, factors, monthly):
    years = range(1928, 2026)
    schedules = list(zip(monthly, factors, strict=True))
    fresh, dd, ending, first, payouts, fixed = {}, {}, {}, {}, {}, {}
    at_trigger, at_wait, indexed, indexed_retained = {}, {}, {}, {}
    for y in years:
        lo = dates.index(y*100 + 1)
        duration = 360 if y <= 1996 else 12
        timeline = schedules[lo:lo+duration]
        assert len(timeline) == duration
        capital, _ = simulate(timeline, fee, None)
        fresh[y] = capital[12] - INITIAL
        if duration == 12:
            continue
        draw, hit = metric_path(capital)
        dd[y], ending[y] = draw, capital[-1]
        if hit is not None:
            first[y] = hit
            spend, paid = simulate(timeline, fee, hit)
            assert spend[:hit+1] == capital[:hit+1]
            payouts[y] = (*payment_run(paid), spend[-1])
            at_trigger[y] = capital[hit]
        delayed, paid = simulate(timeline, fee, 240)
        assert delayed[:241] == capital[:241]
        fixed[y] = (*payment_run(paid), delayed[-1])
        at_wait[y] = capital[240]
        adjusted, payments = simulate(timeline, fee, 240, True)
        indexed[y] = all(payments)
        indexed_retained[y] = all(payments) and adjusted[-1] >= at_wait[y]*INFLATION[120]
    largest_draw = max(dd, key=dd.get)
    return {
        'rule':which, 'fee_basis_points':int(fee*10000),
        'one_year': {'starts':len(fresh), 'hits':sum(g>=12*PAY for g in fresh.values()),
                     'losses':sum(g<0 for g in fresh.values()), 'median_gain':cash_round(median(fresh.values())),
                     'minimum_gain':cash_round(min(fresh.values())), 'maximum_gain':cash_round(max(fresh.values())),
                     'best_start':max(fresh, key=fresh.get)},
        'compound': {'starts':len(ending), 'terminal_median':cash_round(median(ending.values())),
                     'terminal_minimum':cash_round(min(ending.values())),
                     'terminal_maximum':cash_round(max(ending.values())),
                     'worst_drawdown_fraction':round(float(dd[largest_draw]), 10), 'worst_drawdown_start':largest_draw,
                     'median_drawdown_fraction':round(float(median(dd.values())), 10),
                     'triggered':len(first), 'trigger_by_300':sum(h<=300 for h in first.values()),
                     'median_month_among_triggers':float(median(first.values())) if first else None,
                     'by_start':{str(y):[cash_round(ending[y]), first.get(y)] for y in (1928, 1958, 1988, 1996)}},
        'triggered_pay': {'starts':len(payouts), 'median_payments':float(median(t[1] for t in payouts.values())),
                          **{f'immediate_{k}':sum(t[2]>=k for t in payouts.values()) for k in (12,60,120)},
                          **{f'ever_{k}':sum(t[3]>=k for t in payouts.values()) for k in (12,60,120)},
                          'retained_trigger_balance':sum(t[-1]>=at_trigger[y] for y,t in payouts.items()),
                          'paid_every_month_with_60_observable_and_kept_trigger':sum(n>=60 and count==n and val>=at_trigger[y] for y,(n,count,_,_,val) in payouts.items()),
                          'met_all_with_60_observable_and_principal':sum(n>=60 and count==n and val>=INITIAL for n,count,_,_,val in payouts.values())},
        'wait_240': {'starts':len(fixed), 'median_payments':float(median(t[1] for t in fixed.values())),
                     'full_120':sum(t[1]==120 for t in fixed.values()),
                     'full_120_and_principal':sum(t[1]==120 and t[-1]>=INITIAL for t in fixed.values()),
                     'full_120_and_retained':sum(t[1]==120 and t[-1]>=at_wait[y] for y,t in fixed.items()),
                     'indexed_full_120':sum(indexed.values()),
                     'indexed_full_120_and_retained':sum(indexed_retained.values()),
                     'median_terminal':cash_round(median(t[-1] for t in fixed.values()))}
    }, ending, dd


def fixtures():
    # Unused current and prior returns must not leak into rankings.
    up = (D('1.02'),)*12
    flat = (D(1),)*12
    assert history([up]*12 + [flat]*2, 13) == ((0,1,2),D(1)/3)
    assert history([flat]*12 + [up]*2, 13) == ((), ZERO)
    assert payment_run([True, True, False, True, True, True]) == (6,5,2,3)
    eq = (ALL, D(1)/12)
    f = D('.005')
    # Equal weights and flat prices should charge a single purchase and a final sale.
    path, _ = simulate([(eq, flat)]*4, f, None)
    assert abs(path[-1] - INITIAL*(1-f)/(1+f)) < D('1e-20')
    loss = (D('.50'),)*12
    # A double-up exceeding the trigger followed by a loss. Payment starts next month.
    path, paid = simulate([(eq, flat)]*11 + [(eq,(D('2.25'),)*12), (eq,loss), (eq,loss), (eq,flat)], ZERO, 12)
    assert metric_path(path)[1] == 12 and paid == [True, False, False]
    assert abs(path[13] - D(43000)) < D('1e-20')
    # Partial turnover, funds from a full sale, and a cash reserve.
    positions = (D(25000), D(10000), D(5000)) + (ZERO,)*9
    c, pos = advance(D(10000), positions, PAY, ((0,1,3), D('.25')), flat, f)
    assert c>0 and pos[0]==pos[1]==pos[3] and pos[2]==ZERO
    assert abs(c - pos[0]*(1-f)) < D('1e-20')
    return 6


if __name__ == '__main__':
    assert sys.version_info[:2] == (3,12)
    checks = dict(source_fixtures=reader_fixtures(), model_fixtures=fixtures())
    if sys.argv[1:] == ['test']:
        print(checks)
        sys.exit()
    archive = Path(sys.argv[1]) if len(sys.argv)>1 else HERE.parent / '.private' / '12_Industry_Portfolios_CSV.zip'
    _, dates, factors, receipt = library(archive)
    assert receipt['sha256'] == '3b8d703f4835e549c044dc94e404d1270fcfb712a6cbffef95bd5ae3ca2e2e7c'
    assert dates[-1] <= 202610
    choices = [history(factors,t) if t>=13 else ((), ZERO) for t in range(len(dates))]
    equal = [(ALL,D(1)/12)]*len(dates)
    out = {'archive':receipt, 'self_checks':checks, 'readers':{p.name:sha256(p.read_bytes()).hexdigest() for p in
           (HERE/'source_check.py', HERE/'rebuild.py')}, 'cases':[], 'joint':[]}
    for rate in ['.002', '.005', '0']:
        a, cap_a, dd_a = stats('adaptive',D(rate),dates,factors,choices)
        b, cap_b, dd_b = stats('equal',D(rate),dates,factors,equal)
        c, cap_c, dd_c = stats('hold',D(rate),dates,factors,[None]*len(dates))
        out['cases'].extend((a,b,c))
        out['joint'].append(dict(fee_basis_points=a['fee_basis_points'],
                                 adaptive_higher=sum(cap_a[i]>cap_b[i] for i in cap_a),
                                 adaptive_shallower=sum(dd_a[i]<dd_b[i] for i in cap_a)))
    result = json.dumps(out, indent=2, sort_keys=True) + '\n'
    saved = HERE/'Rebuilt.json'
    if saved.exists():
        assert saved.read_text(encoding='utf-8') == result, "Disagreement with immutable first replay"
    else:
        saved.write_text(result,encoding='utf-8',newline='\n')
    print(result)
