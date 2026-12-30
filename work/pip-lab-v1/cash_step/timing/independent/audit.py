"""PIP-130. Replay from original entries and allocate interactions independently."""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D, getcontext
from pathlib import Path

assert __debug__ and sys.version_info[:2] == (3, 12)
getcontext().prec = 48
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
M = LAB / 'teams/monthly_test'
C = LAB / 'cash_step'
YEARS = tuple(range(2016, 2026))
FULL, GOAL = 1023, 520000
FILES = [HERE/'Protocol.md', HERE/'audit.py', HERE.parent/'Plan.md', C/'Plan.md',
         C/'Months.csv', LAB/'multi_asset/Adjusted.csv', LAB/'teams/december_three/Register.csv',
         *(M/p for p in ('Plan.md', 'Months.csv', 'Factors.csv', 'Yields.csv', 'Settlement.csv',
                         'Reconcile.csv', 'cash_dates/Action.csv', 'independent/Source.json'))]


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def money(n):
    return f'{n:.2f}'


def dates_and_inputs():
    sessions = [r['Date'] for r in rows(LAB/'multi_asset/Adjusted.csv')]
    assert sessions == sorted(set(sessions))
    last = {s[:7]: s for s in sessions}
    days = {y: [last[f'{y-1}-12']] + [last[f'{y}-{m:02}'] for m in range(1, 13)] for y in YEARS}
    settle = {}
    for y, ds in days.items():
        lag = 3 if y == 2016 else 2 if y < 2024 else 1
        settle[y] = sessions[sessions.index(ds[-1]) + lag]
        assert ds[-1] < settle[y] < last[f'{y+1}-01']
    ref = [(r['sale'],r['settlement']) for r in rows(M/'Settlement.csv') if r['policy']=='keep']
    assert Counter(ref) == Counter({(days[y][-1], settle[y]):4 for y in YEARS})
    picks = defaultdict(dict)
    for r in rows(LAB/'teams/december_three/Register.csv'):
        if int(r['rank']) in (1,2,3):
            y, k = int(r['year']), int(r['rank'])
            assert r['published'] < r['start'] == days[y][0] and r['end'] == days[y][-1]
            assert k not in picks[y]
            picks[y][k] = r['ticker']
    assert set(picks) == set(YEARS) and all(set(v) == {1,2,3} for v in picks.values())
    roster = {(y,t) for y,v in picks.items() for t in v.values()}
    assert len(roster)==30 and [y for y in YEARS if (y,'AMD') in roster] == [2019,2020]
    factors = defaultdict(dict)
    raw = rows(M/'Factors.csv')
    assert Counter(r['source'] for r in raw) == {'dated archive':91,'month labels':299}
    for r in raw:
        y, t, m = int(r['year']), r['ticker'], int(r['month'])
        assert (y,t) in roster and days[y][m]==r['day'] and D(r['price_factor'])>0
        factors[y,t][m] = D(r['price_factor'])
    assert all(set(factors[k])==set(range(13)) and factors[k][0]==1 for k in roster)
    acts = rows(M/'cash_dates/Action.csv')
    amounts = {(int(r['year']), r['ticker'], r['ex_date'], r['pay_date'])
               for r in acts if D(r['cash_per_share'])>0}
    dividends = defaultdict(list)
    for r in rows(M/'Yields.csv'):
        y,t,ex,pay = int(r['year']),r['ticker'],r['ex_date'],r['pay_date']
        amounts.remove((y,t,ex,pay))
        assert (y,t) in roster and days[y][0]<ex<=days[y][-1] and ex<=pay
        assert D(r['yield_on_entry'])>0 and ex in sessions
        dividends[y,t].append((ex,pay,D(r['yield_on_entry'])))
    assert not amounts and len(acts)==65 and sum(map(len,dividends.values()))==62
    assert {(y,t) for (y,t),v in dividends.items() for ex,_,_ in v if ex<=days[y][1]} == {(2017,'OKE'),(2018,'NRG')}
    assert sum(p>=days[y][-1] for (y,_),v in dividends.items() for _,p,_ in v)==6
    coverage = json.loads((M/'independent/Source.json').read_text())['calendar']
    dated = {(int(y),t) for y,v in coverage.items() for t in v['available']}
    assert len(dated)==12 and dated<=roster and [y for y in YEARS if all((y,t) in dated for t in picks[y].values())]==[2024]
    assert {(r['year'],r['ticker']) for r in rows(M/'Reconcile.csv') if int(r['outside_after_rounding'])} == {('2022','DVN'),('2022','MRO')}
    return days, settle, picks, factors, dividends


def portfolio(mask, fee, omit, data, trace=None, early_cutoff=False):
    days, settle, picks, factors, divs = data
    available, claims = D(40000), []
    for i,y in enumerate(YEARS):
        step = (mask >> i) & 1
        buy = days[y][step]
        cutoff = settle[y-1] if step and i and not early_cutoff else days[y][0]
        available += sum(v for _,p,v in claims if p<cutoff)
        claims = [(e,p,v) for e,p,v in claims if p>=cutoff]
        gross = (available/3 - 1)/(1+fee)
        assert gross >= 25 and cutoff<=buy
        basis = {t:gross/factors[y,t][step] for t in picks[y].values() if t!=omit}
        idle = available*(3-len(basis))/3
        for t,units in basis.items():
            claims.extend((e,p,v*units) for e,p,v in divs[y,t] if e>buy)
        for m in (range(1,13) if trace is not None else [12]):
            day = days[y][m]
            sold = sum(factors[y,t][m]*u*(1-fee)-1 for t,u in basis.items())
            if trace is not None:
                cash = idle + sum(v for _,p,v in claims if p<day)
                pending = sum(v for e,p,v in claims if e<=day<=p)
                trace[day] = (cash+pending+sold,cash,pending,sold if m==12 else D(0))
        available = idle + sold
    return available + sum(v for _,_,v in claims)


def allocate(values):
    # Invert the sum over subsets to recover each pure interaction, then split it.
    effect = [values[0]-v for v in values]
    for i in range(10):
        for s in range(1024):
            if s & (1<<i):
                effect[s] -= effect[s ^ (1<<i)]
    out = [sum(effect[s]/s.bit_count() for s in range(1,1024) if s & (1<<i)) for i in range(10)]
    assert abs(sum(out)-(values[0]-values[-1])) < D('1e-30')
    return out


def calculate():
    data = dates_and_inputs()
    summaries, tables = {}, {}
    for cost,fee in [('standard',D('0.0005')),('high',D('0.002'))]:
        for omit in ['none','AMD']:
            key = cost+'/'+omit
            values = [portfolio(s,fee,omit,data) for s in range(1024)]
            tables[key] = values
            for mask,source,label,fields in [
                (0,M,'keep',('day','net','cash','claims','receivable')),
                (FULL,C,'reinvest',('date','net','growth_cash','awaiting_dividend','awaiting_sale'))]:
                trace = {}
                assert portfolio(mask,fee,omit,data,trace)==values[mask]
                for r in rows(source/'Months.csv'):
                    if (r['cost'],r['omit'],r.get('policy',r.get('mode')))==(cost,omit,label):
                        expected = trace.pop(r[fields[0]])
                        assert all(money(x)==money(D(r[f])) for x,f in zip(expected,fields[1:],strict=True)), (key,mask,r,expected)
                assert not trace
            shares = allocate(values)
            summaries[key] = dict(early=money(values[0]), late=money(values[-1]),
                gap=money(values[0]-values[-1]), funded_2016=money(values[FULL-1]),
                cutoff_effect=money(values[-1]-portfolio(FULL,fee,omit,data,early_cutoff=True)),
                passes=[sum(v>=GOAL for s,v in enumerate(values) if s.bit_count()==n) for n in range(11)],
                years={y: dict(dec=data[0][y][0],jan=data[0][y][1],settlement=data[1][y],
                              alone_late=money(values[1<<i]), alone_early=money(values[FULL^(1<<i)]),
                              share=money(shares[i])) for i,y in enumerate(YEARS)})
    return summaries, tables


def lock():
    stamps = {p.relative_to(LAB).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in FILES}
    path = HERE/'Lock.json'
    if not path.exists():
        with path.open('x',encoding='utf-8') as f:
            json.dump(dict(utc=datetime.now(timezone.utc).isoformat(),files=stamps), f, indent=2)
    assert json.loads(path.read_text())['files']==stamps


if __name__=='__main__':
    lock()
    if '--freeze' not in sys.argv:
        summary, tables = calculate()
        result = dict(summary=summary, cents_sha256=hashlib.sha256(
            ','.join(money(v) for values in tables.values() for v in values).encode()).hexdigest())
        path = HERE/'Calculation.json'
        if not path.exists():
            with path.open('x',encoding='utf-8') as f:
                json.dump(result,f,indent=2)
        assert json.loads(path.read_text())==json.loads(json.dumps(result))
        print('Checked 4,096 schedules and 960 endpoint months.', result['cents_sha256'])
