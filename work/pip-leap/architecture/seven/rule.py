"""Seven conditions observable on closed candles. No live state, private data or web calls."""
from fractions import Fraction as F
from statistics import median
from datetime import datetime,timezone
from collections import Counter
from math import isfinite
from typing import NamedTuple
COINS=('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
RULES={'majors':(25000000,50000,-400,1400,600),'ai':(5000000,22000,-300,2500,1100),'payments':(7500000,20000,-375,1500,650)}
TEAM={s:'ai'if s=='TAO' else 'payments' if s=='ZEC'else 'majors' for s in COINS}
FIRST=1722535200
CUT=1754071200
LAST=1785434400
DAY=86400
H=3600
def need(x,why='study mismatch'):
    if not x:raise ValueError(why)
def calendar():return range(FIRST,LAST+DAY,DAY)
def quarter(t):
    x=datetime.fromtimestamp(t,timezone.utc)
    return f'{x.year} Q{(x.month-1)//3+1}'
def avg(v):return sum(v,F(0))/len(v)if v else None
def num(x):
    if x is None:return None
    # Preserve the sign around a decision boundary even if a rounded display reads zero.
    if not x:return 0.
    v=round(float(x),10)
    need(isfinite(v) and float(x)!=0)
    return v or float(x)
class Bar(NamedTuple):
    at:int
    open:int
    high:int
    low:int
    close:int
    volume:int
    quote:int
    count:int
def history(bars,t):
    rows=[bars[k] for k in range(t-DAY,t,H)]
    need(len(rows)==24 and all(x.at==t-DAY+i*H and x.count>0 and x.volume>0 and x.quote>0 for i,x in enumerate(rows)),'lookback')
    return [rows[0].open,max(x.high for x in rows),min(x.low for x in rows),rows[-1].close,
            sum(x.volume for x in rows),sum(x.quote for x in rows),sum(x.count for x in rows)]
def future(bars,t):
    left=t+H
    p=bars[left].open
    end=bars[left+DAY].open
    for i in range(24):
        x=bars[left+i*H]
        need(x.at==left+i*H and 0<x.low<=x.open<=x.high)
        if x.low*20<=17*p:
            return [p,end,x.low,i]
    return [p,end,end,None]
def movement(h):
    need(len(h)==7 and all(type(x)is int and x>0 for x in h))
    o,hi,lo,c,vol,q,count=h
    need(lo<=min(o,c)<=max(o,c)<=hi and 999*lo*vol<=1000*q*10**8<=1001*hi*vol)
    return F(c-o,o)
def check(name,h,btc):
    o,hi,lo,c,vol,q,count=h
    v=movement(h)
    turnover,orders,floor,width,rise=RULES[TEAM[name]]
    span=F((hi-lo)*vol,10**8*q)
    a=btc*10000>=floor and span*10000<=width
    bits=(a,q>=turnover*10**8,count>=orders,v>0,
          hi>lo and 100*(c-lo)>=55*(hi-lo),c*vol>q*10**8,10000*(c-lo)<=rise*lo)
    return v,bits
def choose(past):
    need(set(past)==set(COINS))
    btc=movement(past['BTC'])
    moves={};checks={}
    for k in COINS:
        moves[k],checks[k]=check(k,past[k],btc)
    order=sorted(COINS,key=lambda k:(-moves[k],k))
    selected=next((k for k in order if all(checks[k])),None)
    return selected,order[0],checks
def pack(tape,t):
    hist={s:history(tape[s],t)for s in COINS}
    chosen,strong,_=choose(hist)
    later={s:future(tape[s],t)for s in COINS}
    return dict(t=t,h=hist,f=later,selection=chosen,unfiltered=strong)
def change(f,bps,stop):
    need(type(bps)is int and bps in (0,20,50) and type(stop)is bool)
    entry,end,early,index=f
    need(all(type(x)is int and x>0 for x in f[:3]))
    if index is None:need(early==end)
    else:need(type(index)is int and 0<=index<=23 and 20*early<=17*entry)
    return F((early if stop else end)*(10000-bps),entry*100)-100
def outcome(row,bps,stop):
    s=row['selection'];u=row['unfiltered'];prices=row['f']
    y={k:change(prices[k],bps,stop)for k in COINS}
    need(set(prices)==set(COINS))
    marked=s is not None
    peers=avg([y[k]for k in COINS if k!=s])if marked else None
    return dict(time=row['t'],who=s,quarter=quarter(row['t']),stop=marked and stop and prices[s][3]is not None,
                selected=y.get(s),peers=peers,without_filter=y[u],same=s==u)
def figures(obs):
    z=[r for r in obs if r['who']is not None]
    v=[r['selected']for r in z]
    edge=[r['selected']-r['peers']for r in z]
    diff=[r['selected']-r['without_filter'] for r in z]
    ordered=sorted(v)
    sel=avg(v)
    return dict(scheduled=len(obs),picked=len(v),positive=sum(y>0 for y in v),stopped=sum(r['stop'] for r in z),
        mean=num(sel),median=num(median(v) if v else None),peers=num(avg([r['peers']for r in z])),
        strongest=num(avg([r['without_filter']for r in z])),gap=num(avg(edge)),change=num(avg(diff)),
        different=sum(not r['same']for r in z),
        filtered_when_different=num(avg([r['selected']-r['without_filter']for r in z if not r['same']])),
        cash_day_mean=num(sum(v,F(0))/len(obs) if obs else None),less_best=num(avg(ordered[:-1])),
        cents=num(62*sel/100 if sel is not None else None),by_coin=dict(Counter(r['who']for r in z)))
def slices(rows):
    z=figures(rows)
    parts=[figures([x for x in rows if (x['time']>=CUT)==part])for part in [False,True]]
    periods=sorted(set(x['quarter'] for x in rows))
    omit={k:figures([x for x in rows if x['quarter']!=k])['mean']for k in periods}
    coins={k:figures([x for x in rows if x['who']==k])for k in COINS}
    return dict(all=z,halves=parts,omitted=omit,coins=coins)
def positive(x):return x is not None and x>0
def ahead(z):return all(positive(z[k])for k in ('mean','gap','change'))
def score(rows):
    need(len(rows)==len(calendar()))
    for x,t in zip(rows,calendar()):
        need(type(x['t'])is int and x['t']==t)
        s,m,_=choose(x['h'])
        need((s,m)==(x['selection'],x['unfiltered']),'selection')
    records={}
    for bps,stop in ((20,True),(0,True),(50,True),(20,False)):
        tape=[outcome(row,bps,stop)for row in rows]
        key=str(bps)if stop else 'clock'
        records[key]=[slices(tape[i::2]) for i in (0,1)]
    p,o=records['20']
    tests=dict(coverage=p['all']['picked']>=30 and all(v['picked']>=10 for v in p['halves']),
        halves=all(ahead(v)for v in p['halves']),stress=positive(records['50'][0]['all']['mean']),
        best=positive(p['all']['less_best']),quarters=all(positive(v)for v in p['omitted'].values()),
        alternate=ahead(o['all']))
    return dict(tests=tests,consistent=all(tests.values()),cases=records)
