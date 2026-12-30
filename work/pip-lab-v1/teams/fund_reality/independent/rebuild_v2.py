"""PIP-306 independent reverse ledger. Manual fund inputs enter through stdin only.
Use Python 3.12 -B -I -S. This file has no network or account access.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import json
from math import prod, floor, sqrt, isclose
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PRE = HERE.parent.parent / 'fx_translation'
B = 40000
P = 4000
HALF = 0.00005

@dataclass(frozen=True)
class Costs:
    side: float
    fee: float
    drag: float
    fxfix: float = 0.0
    fxratio: float = 1.0

    def remit(self, payment):
        return self.fxfix + payment / self.fxratio

    def net(self, gross):
        return self.fxratio * (gross - self.fxfix)

    def entry(self, cash=B):
        # z is dollars available before the one fixed terminal sale charge.
        return (cash - self.fee) * (1-self.side) / (1+self.side)


COSTS = {
    'base': Costs(.0005, 1, 0),
    'adverse': Costs(.002, 1, .005),
    'zero': Costs(0, 0, 0),
    'basefx': Costs(.0005, 1, 0, 5, .995),
    'adversefx': Costs(.002, 1, .005, 15, .99),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cross_rates():
    release = json.loads((PRE/'Release.json').read_text(encoding='utf-8-sig'))
    for name in ('Derived.csv', 'Marks.csv'):
        assert digest(PRE/name) == release['sha256'][name]
    with (PRE/'Marks.csv').open(encoding='utf-8-sig') as f:
        grid = {r['date'] for r in csv.DictReader(f) if '2016' <= r['month'] < '2026'}
    with (PRE/'Derived.csv').open(encoding='utf-8-sig') as f:
        cross = {r['date']: float(r['ils_per_usd']) for r in csv.DictReader(f)}
    dates = sorted(grid)
    assert len(grid) == 120 and grid <= set(cross)
    # Independently check month-end day against last weekday except three verified NYSE holidays.
    for t, s in enumerate(dates):
        yr, mo = 2016 + t//12, 1 + t%12
        d = date(yr + int(mo == 12), mo%12 + 1, 1) - timedelta(days=1)
        while d.weekday() >= 5 or d in (date(2018,3,30), date(2021,5,31), date(2024,3,29)):
            d -= timedelta(days=1)
        assert d.isoformat() == s, (s, d)
    return cross['2015-12-31'], [(s, cross[s]) for s in dates]


def ratio_tests(data, listed):
    rows = []
    for year, controls in listed.items():
        for n, bps in zip((1,5,10), controls):
            window = data[year - n - 2000:year - 2000]
            assert len(window) == n
            goal = 1 + bps/10000
            raw = prod(window)**(1/n)
            low = prod(g-HALF for g in window)**(1/n)
            high = prod(g+HALF for g in window)**(1/n)
            assert low <= goal + HALF and high >= goal - HALF, (year, raw, goal, n)
            rows.append([year,n,10000*(raw-goal)])
    return rows


def endpoints(data, controls, c):
    # A direct reconstruction from the disjoint 2001–10 and 2011–15 annualized pair.
    def from_ann(shift):
        return (c.entry() * (1-c.drag)**15 * (1 + controls[2010][2]/10000 + shift)**10
                * (1 + controls[2015][1]/10000 + shift)**5 - c.fee)
    def from_years(shift):
        return c.entry() * (1-c.drag)**15 * prod(g+shift for g in data[:15]) - c.fee
    low = max(from_ann(-HALF), from_years(-HALF))
    high = min(from_ann(HALF), from_years(HALF))
    assert low <= high
    return {'annualized': from_ann(0), 'yearly': from_years(0), 'overlap': [low,high],
            'annualizedRange': [from_ann(-HALF),from_ann(HALF)]}


def replay(z0, seq, c, fx=None):
    # Do not apply proportional exit costs twice. An earmark of h reduces z by h+f.
    z = z0
    path, paid, misses, reserves = [], [], [], []
    gross = c.remit(P)
    for t,g in enumerate(seq):
        n = max(0, min(12, floor((z-B-2*c.fee)/gross)))
        reserve = n * gross
        if n:
            z -= reserve + c.fee
            assert z - c.fee >= B-1e-7
        post = z - c.fee
        for mo in range(12):
            m = t*12+mo
            if mo < n:
                reserve -= gross
                paid.append(m)
            else:
                misses.append(m)
            assert reserve >= -1e-7 and isclose(reserve, max(n-mo-1,0)*gross, abs_tol=1e-7)
            reserves.append(round(reserve, 6))
        z *= g
        path.append([n,post,z-c.fee])
    assert len(misses) + len(paid) == 120
    a = {'start':z0-c.fee, 'count':len(paid), 'yearly':[p[0] for p in path],
         'firstMiss':None if not misses else f'{2016+misses[0]//12}-{1+misses[0]%12:02d}',
         'last':z-c.fee, 'investGain':z-z0+len(paid)*gross,
         'spending':len(paid)*P, 'removed':len(paid)*gross, 'savingsUsed':max(0,z0-z),
         'lowAfterSaleOrYearEnd':min(min(p[1:]) for p in path), 'lowYearEnd':min(p[-1] for p in path),
         'spendingMonths':120, 'sales':sum(bool(p[0]) for p in path),
         'reservesSHA':hashlib.sha256(json.dumps(reserves).encode()).hexdigest()}
    if fx is not None:
        benchmark, dates = fx
        a['shekels'] = {'paid': sum(P*dates[i][1] for i in paid),
                        'atLeastLaunch':sum(dates[i][1]>=benchmark for i in paid),
                        'signedGapPaid':sum(P*(benchmark-dates[i][1]) for i in paid),
                        'shortfallsPaid':sum(P*max(0,benchmark-dates[i][1]) for i in paid),
                        'allMonthsSignedGap':120*P*benchmark-sum(P*dates[i][1] for i in paid)}
    return a


def limits(z0, seq, c):
    # Reverse induction, all payments fully prefunded on their annual dates.
    fc = B + c.fee
    d = 12*c.remit(P)+c.fee
    need = fc
    for g in reversed(seq):
        need = max(fc, need/g) + d
    # Required present dollars for each constant annual expense, including the first.
    annuity = 0
    mult = 1
    dmax = float('inf')
    for g in seq:
        annuity += 1/mult
        dmax = min(dmax, (z0-fc/mult)/annuity)
        mult *= g
        dmax = min(dmax, (z0-fc/mult)/annuity)
    assert mult > 1
    recurring = d*annuity/(1-1/mult)
    need_restore = max(need, recurring)
    dmax = min(dmax, z0*(1-1/mult)/annuity)
    cap = c.net((dmax-c.fee)/12)
    assert cap > 0
    # Verify exact boundaries and fail on the wrong side by one cent.
    def feasible(z, payment, restore):
        finish = z if restore else fc
        for g in seq:
            z -= 12*c.remit(payment) + c.fee
            if z < fc-1e-7:
                return False
            z *= g
            if z < fc-1e-7:
                return False
        return z >= finish-1e-7
    assert feasible(need, P, False) and not feasible(need-.01,P,False)
    assert feasible(need_restore,P,True) and not feasible(need_restore-.01,P,True)
    assert feasible(z0,cap,True) and not feasible(z0,cap+.01,True)
    # No floor at all beyond 0 in z and no required terminal wealth, simple benchmark.
    return {'minFloor':need-c.fee,'minRestore':need_restore-c.fee,'maxMonth':cap,
            'discountedBills':d*annuity, 'annuity':annuity,'assetProduct':mult}


def branches(zl, zh, seq, c):
    # Conservative closed rectangles at boundaries. An exact equality is assigned
    # to both adjacent branches, so an outer ambiguity can be wider than realizable.
    gross = c.remit(P)
    spans = [((),zl,zh)]
    for gl,gh in seq:
        out=[]
        for path,lo,hi in spans:
            for k in range(13):
                lower = B+2*c.fee+k*gross if k else -float('inf')
                upper = B+2*c.fee+(k+1)*gross if k<12 else float('inf')
                left, right = max(lo,lower), min(hi,upper)
                if left>right:
                    continue
                take = k*gross+c.fee if k else 0
                out.append((path+(k,), (left-take)*gl, (right-take)*gh))
        spans=out
        assert spans
    return {'counts':sorted(set(sum(p[0]) for p in spans)), 'paths':len(spans),
            'finalRange':[min(v[1] for v in spans)-c.fee,max(v[2] for v in spans)-c.fee],
            'years': [list(v[0]) for v in spans]}


def holdings(data, c, h1):
    def wealth(seq):
        return c.entry()*prod(g*(1-c.drag) for g in seq) - c.fee
    peak = B
    worst = 0
    for n in range(1, len(data)+1):
        v = wealth(data[:n])
        peak = max(peak,v)
        worst = max(worst,1-v/peak)
    return {'saving':wealth(data[:15]),'full':wealth(data),'fresh2016':wealth(data[15:]),
            'throughJune26':(wealth(data[15:])+c.fee)*h1*sqrt(1-c.drag)-c.fee,
            'first':wealth(data[0:1]),'bestFresh':wealth([max(data)]),
            'lossYears':sum(wealth([g])<B for g in data), 'worstAnnualDrawdown':worst,
            'fresh5':[wealth(data[t:t+5]) for t in range(0,25,5)],
            'rolling':[wealth(data[t:t+15]) for t in range(11)]}


def process(item, fx):
    data = [1+x/10000 for x in item['bp']]
    control = {int(k):v for k,v in item['check'].items()}
    assert len(data)==25
    out = {'checkBPS':ratio_tests(data,control), 'endpoints':{}, 'holding':{}, 'payment':{}}
    for version,c in COSTS.items():
        if c.fxfix == 0:
            out['endpoints'][version] = endpoints(data,control,c)
            out['holding'][version] = holdings(data,c,1+item['h1']/10000)
        for scenario in ('history','bad','bestZero'):
            save = list(data[:15])
            spend = list(data[15:])
            if scenario == 'bad':
                spend.insert(0,spend.pop(spend.index(min(spend))))
            if scenario == 'bestZero':
                save[save.index(max(save))] = None
            def saved(delta):
                return c.entry()*(1-c.drag)**15*prod((r+delta) if r else 1 for r in save)
            z0 = saved(0)
            def path(delta):
                return [(r+delta)*(1-c.drag) for r in spend]
            if scenario == 'history':
                assert isclose(z0-c.fee, endpoints(data,control,c)['yearly'],abs_tol=1e-7)
            stats = replay(z0,path(0),c,fx if c.fxfix>0 and scenario!='bad' else None)
            stats.update(limits(z0,path(0),c))
            weak = limits(saved(-HALF),path(-HALF),c)
            good = limits(saved(HALF),path(HALF),c)
            stats['rounding'] = branches(saved(-HALF),saved(HALF),zip(path(-HALF),path(HALF)),c)
            stats['rounding'].update({'minRestore':[good['minRestore'],weak['minRestore']],
                                      'minFloor':[good['minFloor'],weak['minFloor']],
                                      'ceiling':[weak['maxMonth'],good['maxMonth']]})
            assert stats['count'] in stats['rounding']['counts']
            assert good['maxMonth'] < P
            out['payment'][version+'/'+scenario] = stats
    return out


def run(raw):
    assert sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and __debug__
    lock = json.loads((HERE/'Lock.json').read_text(encoding='utf-8-sig'))
    assert digest(HERE/'Challenge.md').upper() == lock['sha256']
    assert digest(HERE.parent/'Plan.md').upper() == lock['protocol']
    inputs = json.loads(raw)
    fx = cross_rates()
    report = {symbol:process(inputs[symbol],fx) for symbol in ['IJS','IJR']}
    report['broadWins'] = {k:sum(a<b for a,b in zip(report['IJS']['holding'][k]['rolling'],
                           report['IJR']['holding'][k]['rolling'])) for k in ('zero','base','adverse')}
    report['eight'] = {v:{'roundTrip':c.entry(8)-c.fee,'breakEven':(8+c.fee)/c.entry(8)-1}
                       for v,c in COSTS.items() if c.fxfix==0}
    report['sources'] = {f:digest(PRE/f) for f in ('Derived.csv','Marks.csv')}
    report['sources']['manualSHA'] = hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest()
    report['sources']['tested_US_month_ends'] = len(fx[1])
    report['sources']['budget_ILS'] = P*fx[0]
    report['sources']['code'] = digest(Path(__file__))
    (HERE/'Rebuilt.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n',encoding='utf-8')
    for key in ('IJS','IJR'):
        a = report[key]
        print(key,'endpoint',a['endpoints']['base'],'check max bps',max(abs(row[-1]) for row in a['checkBPS']))
        print(a['holding']['base'])
        for tag,p in a['payment'].items():
            print(key,tag, *(round(p[j],2) for j in ('start','count','last','minRestore','minFloor','maxMonth')),p['rounding']['counts'],p['yearly'])
        print(a['payment']['basefx/history']['shekels'])
    print(report['broadWins'],report['eight'])


if __name__=='__main__':
    run(sys.stdin.read())
