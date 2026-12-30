"""PIP-411. Chronological reuse of sealed economic events. No prices or rule generation."""
from collections import defaultdict
from datetime import datetime,timedelta,UTC
from decimal import Decimal as D
import csv
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[1]/'ideas'
PINS={
    1:('round47','c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'),
    2:('round51','9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119')}
WINDOWS=('full','restart')
FEEDS=('kucoin','binance')
FEES=('0','200')
POLICIES=('one','two','odd','even')
KEYS=tuple(product(WINDOWS,FEEDS,FEES))
END=datetime(2026,12,1,tzinfo=UTC)
CAP=D('.62')
H=timedelta(hours=1)
CASH=D(8)


def digest(f):
    return sha256(f.read_bytes()).hexdigest()


def read(f):
    with f.open(encoding='utf-8-sig',newline='') as fh:
        return list(csv.DictReader(fh))


def dollars(v):
    return format(v,'f')


def key(r):
    return r['window'],r['feed'],r['micro']


def archive():
    assert digest(HERE/'Scope.md')=='36ee193139d9b232cbb989b99e27cf249ab752f6f0085d23ba179f8e10893d00'
    cases={k:{} for k in KEYS}
    for lag,(name,pin) in PINS.items():
        p=SOURCE/name
        assert digest(p/'Release.json')==pin
        release=json.loads((p/'Release.json').read_bytes())
        assert digest(p/'Agreement.json')==release['agreement']
        agreement=json.loads((p/'Agreement.json').read_bytes())
        assert release['verified']==agreement['verified']=={'Accounts':8,'Reviews':9744,'Sales':678}
        for receipt in (release,agreement):
            assert receipt['passed'] is False and receipt['accepted_for_live_use'] is False
        for f in ('Sales.csv','Accounts.csv','Reviews.csv','retest/Usage.csv'):
            assert digest(p/f)==release['files'][f]
            if '/' not in f:
                assert digest(p/f)==agreement['files'][f]
        for r in read(p/'Accounts.csv'):
            k=key(r)
            assert lag not in cases[k]
            assert not r['problem'] and all(D(r[x])==0 for x in ('missing','unresolved','outstanding_debit'))
            cases[k][lag]=dict(account=r,reviews=[],sales=[])
        for f in ('Reviews','Sales'):
            for r in read(p/(f+'.csv')):
                cases[key(r)][lag][f.lower()].append(r)
        used={}
        for r in read(p/'retest/Usage.csv'):
            t=key(r)+(r['decision'],r['symbol'])
            assert D(r['cap'])==CAP and t not in used
            used[t]='bought' if r['status']=='ok' else r['status']
        for k in KEYS:
            leg=cases[k][lag]
            for r in leg['reviews']:
                if r['status'] in ('close','open','bought'):
                    assert used.pop(k+(r['decision'],r['symbol']))==r['status']
            for sale in leg['sales']:
                assert D(sale['cap'])==CAP and 0<D(sale['debit'])<=CAP
                assert D(sale['credit'])-D(sale['debit'])==D(sale['net'])
                t,u,v=map(datetime.fromisoformat,(sale['decision'],sale['entry'],sale['exit']))
                assert t+lag*H==u<=v<END
                assert sale['reason'] in ('stop','time') and v<=u+24*H
                assert (v==u+24*H)==(sale['reason']=='time')
        assert not used
    for (window,feed,micro),legs in cases.items():
        start=datetime(2025 if window=='full' else 2026,8,1,tzinfo=UTC)
        n=(END-start)//(6*H)
        assert len(legs[1]['reviews'])==len(legs[2]['reviews'])==n
        for i,(first,second) in enumerate(zip(legs[1]['reviews'],legs[2]['reviews'])):
            assert first['decision']==second['decision']==(start+i*6*H).strftime('%Y-%m-%dT%H:00Z')
            assert first['symbol']==second['symbol']
    return cases


def select(policy,d):
    if policy in ('one','two'):
        return 1 if policy=='one' else 2
    assert policy in ('odd','even')
    return 2 if (d.day%2==1)==(policy=='odd') else 1


def book(cases):
    """Store only actually reached probes or recorded lots, independent of account balance."""
    probes={}
    for (_,feed,fee),legs in cases.items():
        for lag,leg in legs.items():
            indexed={(s['decision'],s['symbol']):s for s in leg['sales']}
            assert len(indexed)==len(leg['sales'])
            for r in leg['reviews']:
                status=r['status']
                if status not in ('close','open','bought'):
                    continue
                identity=r['decision'],r['symbol']
                idx=feed,fee,*identity,lag
                data=None
                if status=='bought':
                    sale=indexed.pop(identity)
                    data={k:v for k,v in sale.items() if k not in ('settled','window')}
                if idx in probes:
                    assert probes[idx]==(status,data)
                probes[idx]=status,data
            assert not indexed
    return probes


def run(k,policy,reviews,probes):
    window,feed,fee=k
    cash=CASH
    pending=None
    history=[]
    sales=[]
    halt=reason=''
    for r in reviews+[None]:
        d=datetime.fromisoformat(r['decision']) if r else END
        if pending is not None and datetime.fromisoformat(pending['exit'])<d:
            cash+=D(pending['credit'])
            sales.append(dict(pending,settled=dollars(cash)))
            pending=None
        if r is None:
            assert not pending
            break
        t,s=r['decision'],r['symbol']
        lag=select(policy,d)
        if not s:
            status='blank'
        elif pending is not None:
            status='busy'
        elif d+(lag+24)*H>=END:
            status='late'
        else:
            if min(CAP,cash/10)!=CAP:
                halt,reason=t,'unsupported cap'
                break
            idx=(feed,fee,t,s,lag)
            probe=probes.get(idx)
            if probe is None and probes.get((feed,fee,t,s,3-lag))==('close',None):
                probe=('close',None)
            if probe is None:
                halt,reason=t,'unrecorded terms'
                break
            status,sale=probe
            if status=='bought':
                assert D(sale['cap'])==CAP and D(sale['debit'])<=CAP<=cash
                assert sale['decision']==t and sale['symbol']==s
                pending=dict(sale,window=window,lag=str(lag))
                cash-=D(sale['debit'])
            else:
                assert status in ('open','close') and sale is None
        history.append(dict(window=window,feed=feed,micro=fee,decision=t,symbol=s,status=status,lag=str(lag)))
    return dict(reviews=history,sales=sales,cash=None if halt else dollars(cash),halt=halt,reason=reason)


def paths(cases):
    probes=book(cases)
    data={}
    for k,legs in cases.items():
        for policy in POLICIES:
            record=run(k,policy,legs[1]['reviews'],probes)
            if policy in ('one','two'):
                leg=legs[1 if policy=='one' else 2]
                assert not record['halt'] and D(record['cash'])==D(leg['account']['cash'])
                assert len(record['sales'])==int(leg['account']['sales'])
                for new,old in zip(record['sales'],leg['sales'],strict=True):
                    assert all(new[x]==old[x] for x in old if x!='settled')
                    assert D(new['settled'])==D(old['settled'])
                for new,old in zip(record['reviews'],leg['reviews'],strict=True):
                    assert all(new[x]==old[x] for x in old if x!='used')
            data[k+(policy,)]=record
    return data

