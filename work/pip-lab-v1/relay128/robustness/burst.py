"""PIP-439. Historical net by recorded UTC sale hour, no reads of prices."""
from collections import Counter
from datetime import datetime,timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import json

HOME=Path(__file__).resolve().parent
IDEAS=HOME.parents[1]/'progress50/ideas'
SCOPE='2b6ce5350d5b41236e571a35c9b79617b2c0cf68675f5f16590c4f0b4924bb94'
RELEASE='779a2af2ceed7eef37c44be7d9f17c4bb33300df67cf98b111b47eb2bc15c074'
DURATIONS='4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc'
HOURS=168
H=timedelta(hours=1)
START={name:datetime.fromisoformat(date+'T00:00Z') for name,date in
       [('full','2025-08-01'),('restart','2026-08-01')]}
END=datetime.fromisoformat('2026-12-01T00:00Z')
HOLDS=('24','48','72')
FEEDS=('kucoin','binance')
FEES=('0','200')
KEYS=list(product(HOLDS,START,FEEDS,FEES))


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def money(x):
    return format(D(x),'f')


def stamp(hour):
    return hour.strftime('%Y-%m-%dT%H:00Z')


def validate_inputs():
    assert sha(HOME/'Scope.md')==SCOPE
    assert sha(IDEAS/'round61/Release.json')==RELEASE
    assert sha(IDEAS/'round61/Durations.csv')==DURATIONS
    with (IDEAS/'round61/Durations.csv').open(encoding='utf-8-sig',newline='') as f:
        source={}
        for row in csv.DictReader(f):
            k=tuple(row[x] for x in ['hours','window','feed','micro'])
            assert k not in source
            source[k]=row
    assert source.keys()==set(KEYS)
    return source


def strongest(start,end,sales,cash):
    """Moving sum over complete hourly bins. A sale exactly at end is excluded."""
    hours=(end-start)//H
    if start+hours*H!=end or hours<HOURS:
        raise ValueError('No complete interval or missing hourly boundary')
    buckets=[D(0)]*hours
    n=[0]*hours
    previous=-1
    for r in sales:
        t=datetime.fromisoformat(r['exit'])
        i=(t-start)//H
        net=D(r['credit'])-D(r['debit'])
        if not (previous<i<hours and start+i*H==t and stamp(t)==r['exit'] and net.is_finite()
                and D(r['net'])==net):
            raise ValueError(('Invalid sale',r['exit']))
        previous=i
        buckets[i]=net
        n[i]=1
    if 8+sum(buckets)!=D(cash):
        raise ValueError('Closing cash mismatch')
    selected=running=sum(buckets[:HOURS],D(0))
    left=0
    ties=1
    for right in range(HOURS,hours):
        running+=buckets[right]-buckets[right-HOURS]
        if running>selected:
            selected,left,ties=running,right-HOURS+1,1
        elif running==selected:
            ties+=1
    return dict(start=stamp(start+left*H),end=stamp(start+(left+HOURS)*H),
                count=sum(n[left:left+HOURS]),net=money(selected),ties=ties,
                cash=money(cash),remaining=money(D(cash)-max(D(0),selected)))


def solve(cases,source):
    assert cases.keys()==source.keys()==set(KEYS)
    best={}
    for key in KEYS:
        s=source[key]
        c=cases[key]
        window=key[1]
        assert D(c['cash'])==D(s['cash']) and len(c['sales'])==int(s['sales'])
        assert sum(x['reason']=='stop' for x in c['sales'])==int(s['stops'])
        best[key]=strongest(START[window],END,c['sales'],c['cash'])
    return best


def compare(best,other):
    assert best.keys()==other.keys()==set(KEYS)
    for key in KEYS:
        for f,x in best[key].items():
            y=other[key][f]
            if f in ('cash','remaining','net'):
                assert D(x)==D(y),(key,f,x,y)
            else:
                assert x==y,(key,f,x,y)


def identity(x):
    return (x['decision'],x['symbol'],x['entry'],x['exit'],x['reason'],
            *(D(x[k]) for k in ('units','buy','sell','debit','credit','net','gross','cap')))


def overlap(cases):
    counts={}
    for h,f,m in product(HOLDS,FEEDS,FEES):
        a=cases[h,'full',f,m]['sales']
        b=cases[h,'restart',f,m]['sales']
        full={identity(x) for x in a if x['decision']>=stamp(START['restart'])}
        reset={identity(x) for x in b}
        assert len(reset)==len(b)
        counts['|'.join((h,f,m))]=dict(restart_sales=len(b),repeats=len(reset & full),
                reset_only=len(reset-full),full_only=len(full-reset))
    return counts


def controls():
    t=START['full']
    def sample(dollars,span):
        sales=[dict(exit=stamp(t+hour*H),debit='5',credit=money(5+D(x)),net=x) for hour,x in dollars]
        return strongest(t,t+span*H,sales,8+sum(D(x) for hour,x in dollars))
    a=sample([(0,'1'),(168,'2')],169)
    assert a['net']=='2' and a['start']==stamp(t+H) and a['count']==1 and a['ties']==1
    a=sample([(0,'2'),(168,'2')],169)
    assert a['start']==stamp(t) and a['ties']==2 and a['count']==1
    a=sample([(0,'-2'),(167,'1')],168)
    assert a['net']=='-1' and a['remaining']=='7'
    a=sample([],169)
    assert a['remaining']=='8' and a['count']==0 and a['ties']==2
    for rows,span in [([(168,'1')],168),([(13,'1'),(13,'2')],168),([],167)]:
        try:
            sample(rows,span)
        except ValueError:
            continue
        raise AssertionError('Invalid synthetic case accepted')
