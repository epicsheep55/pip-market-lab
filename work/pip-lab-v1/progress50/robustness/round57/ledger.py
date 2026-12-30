"""PIP-418. Only full ledgers and fixed UTC intervals, no new marks."""
from collections import defaultdict
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import json

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PRIMARY=('daily','r25','r27','r29','r31','r35','r37','r41','r43','r47')
FOLLOW=('r49','r51','r55')
RULES=PRIMARY+FOLLOW
FEEDS=('kucoin','binance')
FEES=('0','200')
CELLS=tuple(product(RULES,FEEDS,FEES))
CUTS=tuple(t+'-01T00:00Z' for t in ('2025-08','2025-12','2026-04','2026-08','2026-12'))
BLOCKS=dict(zip('ABCD',zip(CUTS,CUTS[1:])))
CASH=D(8)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding='utf-8-sig',newline='') as src:
        yield from csv.DictReader(src)


def inputs():
    assert digest(HERE/'Scope.md')=='67c848a077b308686860d5085bfb42fe32fdf1b88a23c441f73a8a50adde8d39'
    assert digest(HERE/'Inputs.json')=='6e5f547e1777c6d4196f06a7ad08f1483fae1d60ed36351ebcbaeabbda93db86'
    for f,pin in json.loads((HERE/'Inputs.json').read_bytes()).items():
        assert digest(ROOT/f)==pin,f
    receipt=json.loads((ROOT/'evidence/round51/Receipt.json').read_bytes())
    assert not receipt['live_authority'] and receipt['primary']['cases_per_start']==40
    cases={k:[] for k in CELLS}
    accounts={}
    for rule in RULES:
        path=ROOT/('source' if rule=='daily' else 'ideas/round'+rule[1:])
        audit=json.loads((path/'Agreement.json').read_bytes())
        if rule=='daily':
            assert digest(path/'Receipt.json')==audit['primary']
            pins=json.loads((path/'Receipt.json').read_bytes())['files']
        else:
            assert not audit['accepted_for_live_use'] and not audit['passed']
            pins=audit['files']
        for f in ('Sales.csv','Accounts.csv','Reviews.csv'):
            assert digest(path/f)==pins[f],(rule,f)
            if f=='Reviews.csv':
                continue
            for r in read(path/f):
                if r['window']!='full':
                    continue
                if rule=='daily':
                    if r['signal']!=r['execution'] or r['mode']!='daily':
                        continue
                    feed=r['signal']
                else:
                    feed=r['feed']
                key=(rule,feed,r['micro'])
                if f=='Sales.csv':
                    cases[key].append(r)
                else:
                    assert key not in accounts
                    accounts[key]=r
    assert set(accounts)==set(cases)
    for key,sales in cases.items():
        a=accounts[key]
        if a.get('problem') or any(D(a.get(k,0)) for k in ('missing','unresolved','outstanding_debit')):
            raise ValueError(('Withhold unsupported full account',key))
        assert len(sales)==int(a['sales'])
        previous=''
        cash=CASH
        for r in sales:
            assert previous<r['decision']<r['entry']<=r['exit']<CUTS[-1]
            assert r['decision']>=CUTS[0] and all(r[k].endswith('Z') for k in ('decision','entry','exit'))
            previous=r['exit']
            assert D(r['debit'])<=cash and D(r['debit'])>0 and D(r['credit'])>0
            cash+=amount(r)
            assert D(r['net'])==amount(r) and D(r['settled'])==cash
        assert cash==D(a['cash'])==D(a.get('remaining_cash',a['cash']))
        assert sum(D(r['gross']) for r in sales)==D(a['gross'])
        assert D(a['gross'])-D(a['cost'])==cash-CASH
    return cases,accounts


def amount(row):
    return D(row['credit'])-D(row['debit'])


def leader(rows):
    totals=defaultdict(D)
    for r in rows:
        totals[r['symbol']]+=amount(r)
    chosen=min((c for c,v in totals.items() if v>0),key=lambda c:(-totals[c],c),default='')
    return chosen,totals.get(chosen,D()),dict(totals)


def blocks(rows):
    settled=res_balance=free=CASH
    outgoing=D()
    for b,(start,end) in BLOCKS.items():
        sales=[r for r in rows if start<=r['exit']<end]
        buys=[r for r in rows if start<=r['entry']<end]
        inherited=[r for r in rows if r['entry']<start<=r['exit']]
        open_at_end=[r for r in rows if r['entry']<end<=r['exit']]
        assert len(inherited)<=1 and len(open_at_end)<=1
        opening=sum((D(r['debit']) for r in inherited),D())
        assert outgoing==opening
        outgoing=sum((D(r['debit']) for r in open_at_end),D())
        buys_cost=sum((D(r['debit']) for r in buys),D())
        credits=sum((D(r['credit']) for r in sales),D())
        coin,gain,totals=leader(sales)
        net=sum(totals.values(),D())
        kept=[r for r in sales if r['symbol']!=coin]
        remainder=sum((amount(r) for r in kept),D())
        assert net-gain==remainder<=net
        movement=credits-buys_cost
        assert movement==net+opening-outgoing
        assert free==settled-opening
        yield b,dict(sales=len(sales),buys=len(buys),net=net,coin=coin,coin_net=gain,residual=remainder,
            retained_sales=len(kept),gross=sum((D(r['gross']) for r in sales),D()),
            retained_gross=sum((D(r['gross']) for r in kept),D()),
            inherited_net=sum((amount(r) for r in inherited),D()),
            carry_in=len(inherited),carry_out=len(open_at_end),outstanding_in=opening,outstanding_out=outgoing,
            unpaid_in=sum(r['decision']<start<=r['entry'] for r in rows),
            unpaid_out=sum(r['decision']<end<=r['entry'] for r in rows),
            debits=buys_cost,credits=credits,turnover=buys_cost+credits,free_change=movement,
            free_open=free,free_close=free+movement,settled_open=settled,settled_close=settled+net,
            residual_open=res_balance,residual_close=res_balance+remainder,
            inherited_symbol=inherited[0]['symbol'] if inherited else '',
            ending_symbol=open_at_end[0]['symbol'] if open_at_end else '')
        free+=movement
        settled+=net
        res_balance+=remainder
    assert not outgoing and settled==free

