"""PIP-424. Omit prior leaders on original decision clocks, with no substitutions."""
from collections import defaultdict
import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
PRIOR=HERE.parent/'round57'
SCOPE='ca893bcf6baa1b447dd7f52d85d6043883ea71a2c7cc0f3bd15b01fc2fc4149c'
SEAL='9afc6d36e7d1e3012ab175e609eb12aa3274c2aa9fa40e4123980bc93c3c26cd'
CUTS=tuple(d+'-01T00:00Z' for d in ('2025-08','2025-12','2026-04','2026-08','2026-12'))
SPANS={b:(CUTS[i],CUTS[i+1]) for i,b in enumerate('ABCD')}
SPANS['T']=(CUTS[1],CUTS[4])
TRAIN=dict(zip('BCD','ABC'))
PRIMARY=('daily','r25','r27','r29','r31','r35','r37','r41','r43','r47')
FOLLOW=('r49','r51','r55')
CASH=D(8)
CAP=D('0.62')
POLICIES=('control','skip')


def digest(f):
    return sha256(f.read_bytes()).hexdigest()


def archive():
    assert digest(HERE/'Scope.md')==SCOPE and digest(PRIOR/'Seal.json')==SEAL
    pins=json.loads((PRIOR/'Seal.json').read_bytes())
    for f in ('Scope.md','Inputs.json','ledger.py','Blocks.csv','Histories.csv'):
        assert digest(PRIOR/f)==pins[f],f
    prior=run_path(str(PRIOR/'ledger.py'))
    assert prior['CUTS']==CUTS and prior['PRIMARY']==PRIMARY and prior['FOLLOW']==FOLLOW
    cases,accounts=prior['inputs']()
    assert len(cases)==52 and sum(map(len,cases.values()))==7678
    original={(r['rule'],r['feed'],r['micro'],r['block']):r for r in prior['read'](PRIOR/'Blocks.csv')}
    assert len(original)==208
    return cases,original


def amount(r):
    return D(r['credit'])-D(r['debit'])


def net(rows):
    return sum(map(amount,rows),D())


def exits(rows,period):
    a,b=SPANS[period]
    return [r for r in rows if a<=r['exit']<b]


def top(rows):
    totals=defaultdict(D)
    for r in rows:
        totals[r['symbol']]+=amount(r)
    chosen=min((k for k,v in totals.items() if v>0),key=lambda k:(-totals[k],k),default='')
    return chosen,totals.get(chosen,D())


def exclusion(original):
    """Reference stream exists alongside the filtered ledger, including its earlier omissions."""
    kept=[r for r in original if r['decision']<CUTS[1]]
    leaders={}
    for b,earlier in TRAIN.items():
        start,end=SPANS[b]
        prior=exits(original,earlier)
        assert all(r['exit']<start for r in prior)
        candidate=leaders[b]=top(prior)[0]
        for r in original:
            if start<=r['decision']<end and r['symbol']!=candidate:
                kept.append(r)
    return {'control':original,'skip':kept,'blocked':leaders}


def verify_feasible(rows):
    free=CASH
    previous=''
    for r in rows:
        assert previous<r['decision']<r['entry']<=r['exit']<CUTS[4]
        effective=min(CAP,free/10)
        if effective!=D(r['cap']) or not 0<D(r['debit'])<=effective:
            raise ValueError(('Withheld: original size unsupported',r['decision']))
        free-=D(r['debit'])
        assert free>=0
        # The next funded decision must occur strictly after this exit hour.
        free+=D(r['credit'])
        previous=r['exit']
    return free


def prepare(cases,original):
    paths={}
    for key,rows in cases.items():
        panel=paths[key]=exclusion(rows)
        for b,p in TRAIN.items():
            source=original[key+(p,)]
            assert source['coin']==panel['blocked'][b] and int(source['missing'])==0
            assert D(source['net'])==net(exits(rows,p))
        assert all(any(a<=r['decision']<=r['entry']<b for a,b in list(SPANS.values())[:4]) for r in rows)
        for policy in POLICIES:
            history=panel[policy]
            assert verify_feasible(history)==CASH+net(history)
    return paths


def biggest(rows):
    positive=[r for r in rows if amount(r)>0]
    if not positive:
        return D(),'',''
    r=min(positive,key=lambda r:(-amount(r),r['exit'],r['entry'],r['symbol']))
    return amount(r),r['symbol'],r['exit']


def record(rows,period):
    a,b=SPANS[period]
    closed=exits(rows,period)
    eligible=[r for r in closed if r['decision']>=CUTS[1]]
    before=[r for r in rows if r['exit']<a]
    carried=[r for r in closed if r['entry']<a]
    start=CASH+net(before)
    finish=start+net(closed)
    opening=sum((D(r['debit']) for r in rows if r['entry']<a<=r['exit']),D())
    closing=sum((D(r['debit']) for r in rows if r['entry']<b<=r['exit']),D())
    buys=[r for r in rows if a<=r['entry']<b]
    debit=sum((D(r['debit']) for r in buys),D())
    credits=sum((D(r['credit']) for r in closed),D())
    best,symbol,stamp=biggest(closed)
    alt,_,_=biggest(eligible)
    assert credits-debit==net(closed)+opening-closing
    return dict(sales=len(closed),buys=len(buys),net=net(closed),settled_open=start,end_cash=finish,
        free_open=start-opening,free_close=finish-closing,opening_debit=opening,closing_debit=closing,
        debits=debit,credits=credits,carry_in=len(carried),inherited_net=net(carried),
        best_net=best,best_symbol=symbol,best_exit=stamp,less_sale=net(closed)-best,
        cash_less_sale=finish-best,eligible_sales=len(eligible),eligible_net=net(eligible),
        eligible_best=alt,eligible_less=net(eligible)-alt,training_carry_net=net(closed)-net(eligible))

