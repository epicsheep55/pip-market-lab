"""PIP-178 independent interval reconstruction using an event queue."""
from collections import Counter
from heapq import heapify,heappop,heappush
from datetime import date, timedelta
from calendar import monthrange
from pathlib import Path
from fractions import Fraction as F
import csv
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixtures import HERE, OLD, ROOT, NAMES, START, STAKE, COSTS, EPOCH, days, price, tests, hashfile, save

ALL='ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
PERIODS={'early':days('2020-01-01','2023-12-31'),'later':days('2024-01-01','2026-11-30')}
DATEKEY=date.fromisoformat
MINIMUM={k:5000000 for k in NAMES}


def text(path):
    return json.loads(path.read_text(encoding='utf-8'))


def table(path):
    with path.open(encoding='utf-8',newline='') as f:
        return list(csv.DictReader(f))


def checksources():
    for root,file,section in [(HERE,'FixtureReceipt.json','sha256'),(ROOT,'Freeze.json','sha256'),
                              (OLD,'Source.json','sources')]:
        for rel,h in text(root/file)[section].items():
            assert hashfile(root/rel)==h,rel
    ref=text(OLD/'Reference.json')['market']
    minimum={r['symbol'].removesuffix('USDT'):int(F(r['notional'][0]['minNotional'])*1000000) for r in ref}
    assert set(ALL)==set(minimum)
    assert {k:minimum[k] for k in NAMES}==MINIMUM
    assert all(m>STAKE for m in minimum.values())
    sources=text(OLD/'Source.json')
    assert all(F(sources['minimum'][k+'USDT'])*1000000==minimum[k] for k in minimum)
    panel={}
    timeline=days('2019-11-01','2026-11-30')
    assert len(timeline)==sources['calendar_days']==2587
    for n in ALL:
        prices=table(OLD/f'prices/{n}.csv')
        activity=table(OLD/f'support/{n}.csv')
        data={}
        for t,r,a in zip(timeline,prices,activity,strict=True):
            assert str(t)==r['date']
            ms=(t-EPOCH).days*86400000
            assert int(a['open_ms'])==ms and int(a['close_ms'])==ms+86399999
            assert F(a['volume'])>0 and int(a['trades'])>0
            p=[F(r[key])*100000000 for key in ('open','high','low','close')]
            assert all(x.denominator==1 for x in p)
            o,h,l,c=map(int,p)
            assert 0<l<=min(o,c)<=max(o,c)<=h
            data[t]=(o,h,l,c)
        panel[n]=data
    assert sum(map(len,panel.values()))==sources['price_rows']==31044
    return panel


def make(s):
    dates=days(s['first'],s['last'])
    panel={n:{t:(10000,10000,10000,10000) for t in dates} for n in NAMES}
    for n,d,o,l,c in s['edits']:
        assert DATEKEY(d) in dates and 0<l<=min(o,c)
        panel[n][DATEKEY(d)]=(o,max(o,c),l,c)
    return dates,panel


def next_first(t):
    return t+timedelta(days=monthrange(t.year,t.month)[1]-t.day+1)


def earliest(series,t,last,mode):
    entry=series[t][0]
    level=F(17*entry,20)
    if mode!='Hold':
        v=t
        while v<=last:
            o,_,l,_=series[v]
            if o<=level:
                return v,0,o
            if l<=level:
                return v,2,level
            v+=timedelta(days=1)
    return last,3,series[last][3]


def independent(panel,dates,mode,cost,enforce=False):
    first=next(t for t in dates if t.weekday()==0)
    last=dates[-1]
    # A sale event's price remains inaccessible to the cash ledger until its date.
    q=[(first,1,n,None) for n in NAMES]
    heapify(q)
    per_leg_fixed=COSTS[cost][1]//2
    debit=STAKE+2*per_leg_fixed
    active={}
    sales,buys,rejected=[],[],[]
    settled=free=START
    occurrences=Counter()
    while q:
        t,phase,n,px=heappop(q)
        assert settled-free==len(active)*debit
        if phase==1:
            assert n not in active and len(active)<3
            fund=debit<=free and debit<=820000 and 10*debit<=settled
            if not fund or enforce and STAKE<MINIMUM[n]:
                rejected.append(dict(ticker=n,date=str(t),free=free,settled=settled))
                if mode=='Wait' and next_first(t)<=last:
                    heappush(q,(next_first(t),1,n,None))
                continue
            free-=debit
            active[n]=t
            buys.append(dict(ticker=n,date=str(t),cash=free,settled=settled))
            occurrences[n]+=1
            when,rank,px=earliest(panel[n],t,last,mode)
            heappush(q,(when,rank,n,px))
            continue
        entered=active.pop(n)
        entryprice=panel[n][entered][0]
        result=price(entryprice,px,cost)
        settled+=result['net']
        free+=result['credit']
        sales.append(dict(ticker=n,entry=str(entered),exit=str(t),
                          sequence=len(sales)+1,elapsed=(t-entered).days,
                          reason={0:'gap',2:'stop',3:'end'}[phase],realized=settled,
                          cash=free,occurrence=occurrences[n],worse=int(phase==0 and 20*px<17*entryprice),
                          **result))
        if mode=='Wait' and phase!=3:
            later=next_first(next_first(t))
            if later<=last:
                heappush(q,(later,1,n,None))
    assert settled==free and not active and len(buys)==len(sales)
    # Rebuild each day directly from the set of closed intervals.
    daily=[]
    high=START
    draw=F(0)
    booked=START
    for t in dates:
        d=str(t)
        booked+=sum(s['net'] for s in sales if s['exit']==d)
        evening=[s for s in sales if s['entry']<=d<s['exit']]
        positions=len(evening)+sum(s['exit']==d and s['reason']!='gap' for s in sales)
        cash=booked-len(evening)*debit
        liquidation=cash+sum(price(panel[s['ticker']][DATEKEY(s['entry'])][0],
                                   panel[s['ticker']][t][3],cost)['credit'] for s in evening)
        high=max(high,liquidation)
        draw=max(draw,F(high-liquidation,high))
        daily.append(dict(date=d,positions=positions,held=len(evening),cash=cash,settled=booked,
                          equity=liquidation,high=high,draw=high-liquidation))
    assert daily[-1]['equity']==daily[-1]['settled']==daily[-1]['cash']==free
    years=sorted({d.year for d in dates})
    by_year={str(y):sum(s['net'] for s in sales if s['exit'][:4]==str(y)) for y in years}
    by_coin={n:sum(s['net'] for s in sales if s['ticker']==n) for n in NAMES}
    prev=START
    value={}
    for y in by_year:
        end=next(d for d in reversed(daily) if d['date'][:4]==y)
        value[y]=end['equity']-prev
        prev=end['equity']
    net=free-START
    assert net==sum(by_year.values())==sum(value.values())==sum(by_coin.values())
    account=dict(final=free,net=net,sales=len(sales),rejected=len(rejected),
                 costs=sum(s['costs'] for s in sales),credit=sum(s['credit'] for s in sales),
                 without_best=net-max([0]+[s['net'] for s in sales]),
                 without_year=net-max(by_year.values()),
                 stops=sum(s['reason']!='end' for s in sales),
                 gap=sum(s['reason']=='gap' for s in sales),worse=sum(s['worse'] for s in sales),
                 lot_days=sum(d['positions'] for d in daily),held_days=sum(d['positions']>0 for d in daily),
                 at_close=sum(d['held'] for d in daily),drawdown_pct=round(float(100*draw),9),
                 first_net=sum(s['net'] for s in sales if s['occurrence']==1),
                 repeat_net=sum(s['net'] for s in sales if s['occurrence']>1),
                 sale_year=by_year,change_year=value,by_asset=by_coin,without_asset={k:net-v for k,v in by_coin.items()})
    return account,sales,rejected,daily,buys


def fixture_check():
    rows=text(HERE/'Fixtures.json')
    assert json.loads(json.dumps(tests()))==rows
    for s in rows:
        dates,panel=make(s)
        a,sales,rejected,_,_=independent(panel,dates,s['mode'],s['cost'],s['enforce'])
        assert [[t[f] for f in ('ticker','entry','exit','reason')] for t in sales]==s['sales'],(s,sales)
        assert len(rejected)==s['denied'],(s,rejected)
    return rows


def history(prices):
    prior=text(OLD/'Accounts.json')
    checks=[]
    for window,dates in PERIODS.items():
        for cost in COSTS:
            controls={x['mode']:x['final'] for x in prior if x['window']==window and
                      x['cost']==cost and not x['excluded']}
            for mode in ('Hold','Once','Wait'):
                account,*_=independent(prices,dates,mode,cost)
                if mode=='Hold':
                    assert account['final']==controls['Hold']
                checks.append(dict(window=window,cost=cost,mode=mode,**account))
                controls[mode]=account['final']
            check=checks[-1]
            check['delta']={n:check['final']-controls[n] for n in ['Hold','Once','Keep','Cash','Replace']}
            check['notional_compliant_buys']=0
            check['gates']=dict(above_required=all(check['delta'][n]>0 for n in ['Hold','Once','Keep','Cash']),
                                positive_excluding_best=check['without_best']>0,
                                sales_minimum=check['sales']>=100,affordable_venue=False,fresh_sample=False)
    return checks


if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and __debug__
    print('Synthetic schedules',len(fixture_check()))
    result=history(checksources())
    save('Independent.json',result)
    for row in result:
        print(row['window'],row['cost'],row['mode'],row['final'],row['sales'],row.get('gates',''))
