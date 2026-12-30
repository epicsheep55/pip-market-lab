"""Descriptive reconciliation, after the main PIP-257 run. Does not change candidates."""
from collections import defaultdict
import csv
import io
import json
from math import fsum
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import study as s


def rows(path):
    return list(csv.DictReader(io.StringIO(s.read(path).decode('ascii'))))


def ledger(key, cost, path, clocks, months, engine):
    """At each close, the movement precedes sales and purchases at that close."""
    account = engine.Balance(cost, 'retain')
    last = None
    annual = []
    for i, block in enumerate(clocks):
        label = block[0][0][:7]
        month = months[key,cost,label]
        if i % 12 == 0:
            previous = account.last
            reserve = 0. if last is None else (account.cash + account.mark(last) - account.last)
            effects, fees = defaultdict(float), 0.

        class Observe(list):
            def __iter__(self):
                nonlocal last
                for date, panel in super().__iter__():
                    for name, units in account.positions.items():
                        effects[name] += units * (panel[name] - last[name])
                    yield date, panel
                    last = panel

        stats = account.run_month(Observe(block), path[i], i == len(clocks)-1)
        assert all(str(v) == month[k] for k, v in stats.items())
        fees += stats['fees']
        if i % 12 == 11 or i == len(clocks)-1:
            close_reserve = account.cash + account.mark(last) - account.last
            change = fsum(effects.values()) - fees + reserve - close_reserve
            assert abs(change - account.last + previous) < .00001
            annual.append(dict(strategy=key, cost=cost, year=label[:4], end=label, opening=previous,
                               closing=account.last, gross_effects=dict(effects), fees=fees, net=change,
                               released_exit_reserve=reserve-close_reserve))
    assert not account.positions and len(annual) == 11
    return annual


def challenges(view, pool, wide, engine):
    prior = view[:13]
    a, _ = s.rank(prior, pool)
    assert a[:2] == ['NFLX','AMZN']
    changed = [m.copy() for m in prior]
    day, original = changed[6][6]
    changed[6][6] = day, {name:p for name,p in original.items() if name!='NFLX'}
    assert 'NFLX' not in s.rank(changed,pool)[0]
    future = [m.copy() for m in view]
    day2, current = future[13][6]
    future[13][6] = day2, {name:p for name,p in current.items() if name!='NFLX'}
    assert s.selected(future,pool,'future_gap')[0][0] == wide[0]
    try:
        s.validate_prices(future[13:], wide)
    except ValueError as exc:
        assert 'unpriced choice' in str(exc) and day2 in str(exc)
    else:
        raise AssertionError('missing price overlooked')
    tiny = engine.Balance('standard','retain')
    tiny.cash = tiny.last = tiny.peak = 8.
    for i, block in enumerate(view[13:]):
        m = tiny.run_month(block,wide[i],i==125)
        assert m['buys']==m['sales']==m['fees']==0 and m['closing']==8.
    return dict(removed_interior_date=day, excluded_from_history=True, removed_future_date=day2,
                decision_unchanged=True, held_price_gap_rejected=True, small_cash=tiny.cash, small_purchases=0)


def main():
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2] == (3,12)
    freeze = json.loads(s.read(s.HERE / 'BreakdownFreeze.json'))
    assert freeze['plan_sha256'] == s.sha(s.read(s.HERE / 'Breakdown.md'))
    assert freeze['receipt'] == s.sha(s.read(s.OUT / 'Evidence.json'))
    evidence = json.loads(s.read(s.OUT / 'Evidence.json'))
    assert s.check()==json.loads(s.read(s.SEAL))['files']
    for key, value in evidence['csv_sha256'].items():
        assert s.sha(s.read(s.OUT / (key+'.csv'))) == value
    prior = s.module('prior', s.REF / 'study.py')
    engine = prior.load_engine()
    pool, spans, _ = s.read_history(engine)
    paths = {k:s.selected(spans,members,k)[0] for k,members in [('wide',pool),('eight',prior.NAMES)]}
    test = challenges(spans,pool,paths['wide'],engine)
    records = rows(s.OUT / 'Months.csv')
    months = {(m['strategy'],m['cost'],m['month']):m for m in records if m['mode']=='retain'}
    annual = []
    gaps = {}
    for cost in engine.COST:
        for k,t in paths.items():
            annual.extend(ledger(k,cost,t,spans[13:],months,engine))
        delta = {block[0][0][:7]:float(months['wide',cost,block[0][0][:7]]['closing']) -
                 float(months['eight',cost,block[0][0][:7]]['closing']) for block in spans[13:]}
        gaps[cost] = dict(dec_2025=delta['2025-12'],jun_2026=delta['2026-06'],
                          last_six=delta['2026-06'] - delta['2025-12'],
                          wide_led_at_month_end=[month for month,lead in delta.items() if lead > 0])
    pay = [m for m in records if (m['strategy'],m['cost'],m['mode'])==('wide','standard','pay')]
    short = [dict(month=m['month'],opening=float(m['opening']),net=float(m['net']),paid=float(m['paid']))
             for m in pay if float(m['net'])>=4000 and float(m['paid'])<4000]
    old = rows(s.REF / 'results/Accounts.csv')
    ex = [m for m in old if m['strategy']=='prior_no_nvda' and m['cost']=='standard' and m['mode']=='retain']
    rerank = s.selected(spans,sorted(set(prior.NAMES)-{'NVDA'}),'prior_no_nvda')[0]
    for m in ex:
        start = (int(m['start'][:4])-2016)*12 + int(m['start'][5:7])-1
        actual = engine.run(spans[13:], {'prior_no_nvda':rerank}, 'prior_no_nvda','standard','retain',
                            start,int(m['months']))[0]
        assert all(str(value)==m[k] for k,value in actual.items())
    assert len(ex)==118
    no_nvda = {r['months']:float(r['cash']) for r in ex if r['months']!='12'}
    draws = rows(s.OUT / 'Draws.csv')
    cb = [r for r in draws if 'CB' in r['y2016'].split('+')]
    wide_cash = next(r['closing'] for r in annual if r['strategy']=='wide' and r['cost']=='standard'
                     and r['end']=='2026-06')
    result = dict(annual=annual,gaps=gaps,checks=test,eight_ex_nvda=no_nvda,
                  matched_prior_without_nvda=len(ex),cb_first_year_draws=len(cb),
                  cb_first_year_above_wide=sum(float(r['cash'])>wide_cash for r in cb),
                  payout_under_goal_despite_gain=short, positive_payouts=sum(float(r['paid'])>0 for r in pay),
                  max_paid=max((float(r['paid']),r['month']) for r in pay),
                  source=freeze,code=s.sha(s.read(s.HERE / 'breakdown.py')))
    print(s.save(s.OUT / 'Breakdown.json', s.pack(result)))
    print('Gaps',gaps)
    print([r for r in annual if r['cost']=='standard' and r['end']=='2026-06'])


if __name__=='__main__':
    main()
