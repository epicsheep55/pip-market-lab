"""PIP-430. The sealed 72-hour ledger with nominations and execution keyed separately."""
from collections import defaultdict
import csv
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
P=ROOT/'ideas/round59'
AGREEMENT='8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb'
SCOPE='44ccae7c1501d08626319f5c7eabc15724b8a65917b4f2e517712a4748b43ff5'
PROGRAM='1269db19339562cfd86dca31f95efd4f1d3b1078bae8c519f620e64cb82442d8'
DELTA='b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171'
RECEIPT='0e8378113524acf8e7a701f64c1c6a2496a0e9e7ee5c85d838bc9f4a8e17278d'
FEEDS=('kucoin','binance')
FEES=('0','200')
START=dict(full=int(datetime(2025,8,1,tzinfo=UTC).timestamp()),restart=int(datetime(2026,8,1,tzinfo=UTC).timestamp()))
END=int(datetime(2026,12,1,tzinfo=UTC).timestamp())
H=3600
SALE='decision symbol entry exit reason units buy sell debit credit net gross settled cap'.split()
REVIEW='decision symbol status'.split()


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)


def plain(x):
    return format(x,'f') if isinstance(x,D) else str(x)


def inputs():
    assert digest(HERE/'Scope.md')==SCOPE and digest(P/'Agreement.json')==AGREEMENT
    receipt=json.loads((P/'Agreement.json').read_bytes())
    assert receipt['study']=='PIP-426' and not receipt['accepted_for_live_use']
    assert (receipt['hold_hours'],receipt['entry_delay_hours'])==(72,1)
    assert receipt['missing']==receipt['unresolved']==0
    assert receipt['verified']=={'Accounts':8,'Reviews':9744,'Sales':420}
    assert digest(P/'Freeze.json')==receipt['freeze']
    assert digest(P/'retest/primary.py')==PROGRAM
    assert PROGRAM in (P/'Freeze.json').read_text(encoding='utf-8')
    assert digest(P/'retest/Receipt.json')==receipt['primary']
    for name,pin in receipt['files'].items():
        assert digest(P/name)==pin
    choices=ROOT/'ideas/round47/breadth/Choices.csv'
    rules=ROOT.parent/'teams/quantity_hold/Rules.json'
    assert digest(choices)==receipt['schedule'] and digest(rules)==receipt['rules']
    assert digest(P/'recovery/Hours.csv')==receipt['hours']
    engine=run_path(str(P/'retest/primary.py'))
    assert (engine['ENTRY'],engine['HOLD'],engine['EXIT'])==(H,72*H,73*H)
    schedules={k:{} for k in FEEDS}
    for d,r in zip(range(START['full'],END,6*H),read(choices),strict=True):
        assert r['decision']==engine['stamp'](d)
        for feed in FEEDS:
            schedules[feed][d]=r[feed]
    return engine,schedules,json.loads(rules.read_bytes())


def load_hours(engine,hours,path):
    count=0
    for row in read(path):
        feed,s,t=row['feed'],row['symbol'],engine['epoch'](row['hour'])
        assert feed in FEEDS and t not in hours[feed,s]
        data={k:D(row[k]) for k in ('open','low','close')}
        assert all(x.is_finite() and x>0 for x in data.values())
        assert data['low']<=min(data['open'],data['close'])
        hours[feed,s][t]=data
        count+=1
    return count


def coverage(schedules,hours,pairs):
    needed=set()
    for signal,execution in pairs:
        for d,s in schedules[signal].items():
            if s and d+73*H<END:
                for offset in (-1,*range(1,74)):
                    t=d+offset*H
                    if t not in hours.get((execution,s),{}):
                        raise ValueError(('Withhold missing archived appointment',execution,s,t))
                    needed.add((execution,s,t))
    actual={(f,s,d) for (f,s),labels in hours.items() for d in labels}
    assert needed==actual
    return len(needed)


def reference():
    original={}
    for r in read(P/'Accounts.csv'):
        key=r['window'],r['feed'],r['feed'],r['micro']
        assert key not in original
        original[key]=dict(account=r,reviews=[],sales=[])
    for category in ('Sales','Reviews'):
        for r in read(P/(category+'.csv')):
            key=r['window'],r['feed'],r['feed'],r['micro']
            original[key][category.lower()].append(r)
    return original


def compare(control,row,reviews,sales):
    """Every diagonal review, account and lot term, including settled balances."""
    nums=set('units buy sell debit credit net gross settled cap'.split())
    for f,x in control['account'].items():
        if f in ('window','micro','feed','problem','top'):
            assert x==str(row[f]),(f,x,row[f])
        else:
            assert D(x)==D(row[f]),(f,x,row[f])
    for old,new in zip(control['sales'],sales,strict=True):
        for f,x in old.items():
            assert (D(x)==D(new[f]) if f in nums else x==str(new[f])),(f,x,new[f])
    for old,new in zip(control['reviews'],reviews,strict=True):
        assert all(x==str(new[f]) for f,x in old.items()),(old,new)


def price(engine,schedules,prices,keys,controls=None):
    out={}
    for w,signal,execution,m in keys:
        key=w,signal,execution,m
        base=('','')
        if controls is not None:
            frozen=controls[key]['account']
            base=(D(frozen['control']),D(frozen['passive']))
        account,sales,reviews,problem=engine['account'](
            START[w],END,(w,execution,int(m)),schedules[signal],base,prices)
        if problem or account['missing'] or account['unresolved'] or account['outstanding_debit']:
            raise ValueError(('Withhold incomplete path',key,problem))
        if controls is not None:
            compare(controls[key],account,reviews,sales)
        out[key]=dict(cash=plain(account['cash']),
            sales=[{f:plain(r[f]) for f in SALE} for r in sales],
            reviews=[{f:plain(r[f]) for f in REVIEW} for r in reviews])
    return out


def pure():
    engine,schedules,rules=inputs()
    hours=defaultdict(dict)
    count=load_hours(engine,hours,P/'recovery/Hours.csv')
    assert coverage(schedules,hours,[(f,f) for f in FEEDS])==count==42792
    controls=reference()
    prices=engine['Prices'](hours,rules)
    keys=[(w,f,f,m) for w,f,m in product(START,FEEDS,FEES)]
    matched=price(engine,schedules,prices,keys,controls)
    assert len(matched)==len(controls)==8
    assert sum(len(x['sales']) for x in matched.values())==420
    assert sum(len(x['reviews']) for x in matched.values())==9744
    return engine,schedules,prices,matched


def all_cases():
    # No extension data or crossed pricing until the entire control stage has reconciled.
    engine,schedules,prices,cases=pure()
    path=HERE/'extension/Delta.csv'
    assert digest(path)==DELTA and digest(HERE/'extension/Receipt.json')==RECEIPT
    delta=load_hours(engine,prices.book,path)
    assert delta==7832 and coverage(schedules,prices.book,product(FEEDS,repeat=2))==42792+delta
    before=len(prices.cache)
    keys=[(w,s,e,m) for w,s,e,m in product(START,FEEDS,FEEDS,FEES) if s!=e]
    cases.update(price(engine,schedules,prices,keys))
    assert len(cases)==16
    return cases,dict(original_unique_hours=42792,cross_additional_archived_hours=delta,
        prices_before_cross=before,prices_after_cross=len(prices.cache),
        appointments_including_reuse=len(prices.log),unsupported=0)

