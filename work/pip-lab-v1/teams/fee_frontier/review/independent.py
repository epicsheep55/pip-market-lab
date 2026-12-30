"""PIP-58 independent critic: standalone accounting from timestamped spot bars."""
from array import array
from collections import Counter
import csv
from datetime import UTC, datetime
from functools import cache
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
ROOT=HERE.parent
ORIGIN=int(datetime(2024,1,1,tzinfo=UTC).timestamp())
format_time=lambda i: ORIGIN+3600*i
def index(y,m):
    return (int(datetime(y,m,1,tzinfo=UTC).timestamp())-ORIGIN)//3600
FROM,SPLIT,END=index(2024,2),index(2025,7),index(2026,12)
WINDOWS={'full':(FROM,END),'early':(FROM,SPLIT),'late':(SPLIT,END)}
NAMES={'next':'DOGE DOT ICP LINK MATIC TON TRX','upper':'ADA AVAX BNB BTC ETH SOL XRP'}
PAIRS={k:tuple(s+'USDT' for s in v.split()) for k,v in NAMES.items()}
PINS={'next':'e70e69dbfbe88ad9e5f2142d7322f0752c7db923874c715c5e954e0b85e294cf',
      'upper':'e22d9e6722899ce023bd8bd2a8d59abac930d5c4751aa5ea90410e60ced6278e'}
INITIAL=8_000_000
TARGET_COST=46_242
CHECKS=Counter()

def must(value,tag):
    if not value: raise ValueError(tag)

def eq(observed,expected,tag):
    must(observed==expected and type(observed)==type(expected),f'{tag}: {observed!r} vs {expected!r}')

def hash_file(path):
    must(path.is_file() and path.resolve()==path and path.is_relative_to(LAB),'input path')
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def verify_inputs():
    for group,h in PINS.items():
        eq(hash_file(LAB/'sectors'/(group+'.csv')),h,'sector CSV')

def load_tapes():
    """Three dense double arrays per asset. Unoccupied slots remain zero."""
    verify_inputs()
    data={}
    for group,members in PAIRS.items():
        prior=('',-1)
        for pair in members:
            data[pair]=[array('d',[0])*END for _ in range(3)]
        with (LAB/'sectors'/(group+'.csv')).open('r',encoding='ascii',newline='') as h:
            stream=csv.reader(h,strict=True)
            eq(next(stream),'symbol utc open high low close'.split(),'header')
            for pair,t,open_,high,low,close in stream:
                i,lag=divmod(int(t)-ORIGIN,3600)
                must(not lag and pair in members and 0<=i<END and (pair,i)>prior,'bar sequence')
                op,hi,lo,cl=map(float,(open_,high,low,close))
                must(0<lo<=min(op,cl)<=max(op,cl)<=hi<math.inf,'OHLC')
                opened,bottom,finished=data[pair]
                opened[i],bottom[i],finished[i]=op,lo,cl
                prior=pair,i
                CHECKS[group+'_hours']+=1
    verify_inputs()
    return data

def ranking(tapes,members):
    """Reconstruct at the end of each completed six-hour block, before next open."""
    scores=[[] for _ in range(END//6)]
    present=[set() for _ in scores]
    for pair in members:
        closes=tapes[pair][2]
        available=0
        for bar,cl in enumerate(closes):
            available=available+1 if cl else 0
            if bar%6!=5 or available<168 or bar+1>=END: continue
            cell=(bar+1)//6
            present[cell].add(pair)
            week=cl/closes[bar-167]-1
            recent=cl/closes[bar-72]-1
            if week>0 and recent>0:
                scores[cell].append((-(week+recent/2),pair))
    ranks=[[pair for _,pair in sorted(row)] for row in scores]
    return present,ranks

def select(present,rank,exclude):
    if len(present)-int(exclude in present)<4: return None
    return next((s for s in rank if s!=exclude),None)

def slot(balance,flat,lock):
    ceiling=min(820_000,balance//10)
    units=(ceiling-flat-flat-lock)//10_000
    return 0 if units<42 else min(units,62)*10_000

def potential(op,lo,selected,pair,entry,end):
    """Price an admitted position through sale or first missing bar. Next decision must be later."""
    basis=op[entry]
    must(basis>0 and entry+96<end,'invalid purchase')
    timer=entry+96
    extra=0
    for t in range(entry,end):
        if not op[t]: return t,'unpriced',None,extra
        if t==timer:
            if t+96>=end or selected.get(t-1)!=pair:
                return t,'time',op[t]/basis,extra
            extra+=1
            timer+=96
        if lo[t]<=basis*.85:
            return t,'stop',min(.85,op[t]/basis),extra
    raise AssertionError('open position beyond end')

def from_grid(tapes,active,picks,begin,end,omit):
    """Memoize exit arithmetic across fee schedules only, never order admission."""
    selected={x:select(active[x//6],picks[x//6],omit) for x in range(begin,end,6)}
    candidates=[(t,s) for t,s in selected.items() if s and t+97<end]
    @cache
    def exit_at(pair,buy):
        return potential(tapes[pair][0],tapes[pair][1],selected,pair,buy,end)
    return candidates,exit_at

def sale(stake,factor,bp,flat,discount,setup):
    roundtrip=((10000-bp)/10000)**2
    proceeds=int((stake*roundtrip)*factor*discount)-flat
    cash_out=stake+setup+flat
    raw=int(stake*factor)-stake
    return proceeds-cash_out,raw,proceeds,cash_out

@cache
def month(hour):
    return datetime.fromtimestamp(format_time(hour),UTC).strftime('%Y-%m')

def account(tapes,candidates,exit_at,bp,flat,discount,setup):
    last=-1
    balance=peak=INITIAL
    high_loss=locked=0
    active=set()
    bunch=Counter()
    tally=Counter()
    contributions=Counter()
    costs=Counter()
    start=None
    trouble=None
    events=[]
    for t,symbol in candidates:
        if t<=last: continue
        lock=setup if symbol not in active else 0
        stake=slot(balance,flat,lock)
        if not stake:
            costs['too_small']+=1
            continue
        entry=t+1
        if not tapes[symbol][0][entry]:
            costs['missed_entry']+=1
            continue
        if start is None: start=(symbol,entry)
        active.add(symbol)
        locked+=lock
        must(420_000<=stake<=620_000 and stake%10_000==0 and stake+2*flat+lock<=min(balance//10,820_000),'unfunded principal')
        last,why,ratio,extensions=exit_at(symbol,entry)
        costs['extensions']+=extensions
        if why=='unpriced':
            trouble=(symbol,format_time(entry),format_time(last),stake)
            balance-=stake+flat+lock
            break
        pnl,raw,returned,spent=sale(stake,ratio,bp,flat,discount,lock)
        balance+=pnl
        peak=max(peak,balance)
        high_loss=max(high_loss,peak-balance)
        costs['gross']+=raw
        costs['paid']+=spent
        costs['received']+=returned
        costs['fees']+=raw-pnl-lock
        costs['stops']+=int(why=='stop')
        costs['shrunk']+=int(stake<620_000)
        costs['wins']+=int(pnl>0)
        contributions[symbol]+=pnl
        tally[month(last)]+=pnl
        bunch[last]=pnl
        events.append((symbol,format_time(entry),format_time(last),stake,pnl,balance))
    closed=sum(bunch.values())
    eq(closed,costs['received']-costs['paid'],'cash proceeds')
    eq(sum(contributions.values()),closed,'symbol proceeds')
    eq(sum(tally.values()),closed,'calendar proceeds')
    net=None if trouble else closed
    if not trouble:
        eq(INITIAL+closed,balance,'cash balance')
        eq(costs['gross']-costs['fees']-locked,closed,'cash vs gross')
    def without(values):
        return None if trouble else net-max([0,*values.values()])
    best=lambda source:max([(v,k) for k,v in source.items() if v>0],default=(0,''))[1]
    encoded=''.join(','.join(map(str,e))+'\n' for e in events)
    output=dict(sales=len(events),net=net,closed_net=closed,cash=balance,draw=high_loss,
                deposit=locked,raw=costs['gross'],fees=costs['fees'],paid=costs['paid'],received=costs['received'],
                without_asset=without(contributions),without_month=without(tally),without_sale=without(bunch),
                asset_name=best(contributions),month_name=best(tally),sale_name=best(bunch),
                min_stake=min((e[3] for e in events),default=None),max_stake=max((e[3] for e in events),default=None),
                digest=hashlib.sha256(encoded.encode()).hexdigest(),first=start,gap=trouble,
                **{k:costs[k] for k in ('stops','extensions','too_small','missed_entry','shrunk','wins')})
    return output,events

def passive(op,entry,end,bp,flat,discount,setup):
    if entry is None or not min(op[entry:end],default=0): return None
    lot=slot(INITIAL,flat,setup)
    if not lot: return None
    return sale(lot,op[end-1]/op[entry],bp,flat,discount,setup)[0]

