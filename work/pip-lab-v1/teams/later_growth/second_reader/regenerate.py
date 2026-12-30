"""Recalculate the indicator panel and the 12 underlying standard role histories."""
from collections import Counter
from math import fsum, sqrt
import json

from fixed import (HOUR, DAY, LEFT, RIGHT, SYMBOLS, LAB, orig, require, dump, digest, read)


def mean(xs):
    return fsum(xs)/len(xs)


def compute(series):
    require(len(series)==168,'incomplete history')
    ends=[v[3] for v in series]
    today=ends[-1]
    prev=series[-48:-24]
    high=max(v[1] for v in series[-25:-1])
    recent=sum(v[4] for v in series[-6:])
    volume=sum(v[4] for v in series[-30:-6])
    pressure=sum(v[6] for v in series[-6:])/recent
    typical=mean(ends[-24:])
    movement=[a-b for a,b in zip(ends[-14:],ends[-15:-1],strict=True)]
    total=sum(map(abs,movement))
    oscillator=sum(max(x,0) for x in movement)/total if total else .5
    rms=sqrt(mean([(v-typical)**2 for v in ends[-24:]]))
    return [*[today/ends[-1-t]-1 for t in (1,6,24,72)],
            today/ends[0]-1,today/high-1,4*recent/volume,pressure,
            mean([abs(v[3]/v[0]-1) for v in prev]),oscillator,
            today/typical-1,(today-typical)/rms if rms else 0.0,
            mean(ends[-8:])/typical-1,mean(ends[-9:-1])/mean(ends[-25:-1])-1,
            sum(v[4] for v in series[-24:])]


def indicators(market, mood, a, b, epoch, expected=None):
    choices, trace = {}, bytearray()
    for t in range(a,b,6*HOUR):
        lag=range(t-168*HOUR,t,HOUR)
        completed=[compute([market[s][k] for k in lag]) for s in SYMBOLS]
        key=(t-epoch)//HOUR
        payload=[key,mood.get((t//DAY-1)*DAY),completed]
        if expected is not None:
            require(payload==expected[key],f'feature mismatch {key}')
        trace.extend(dump(payload))
        choices[t]=orig.choices(SYMBOLS,payload)
    return choices,digest(trace)


def old_signals(market, mood, desc, protocol):
    stored=read(LAB/'inputs/majors.jsonl',protocol['sources']['majors']['jsonl'])
    expected={}
    for i,row in zip(range(168,desc['hours'],6),stored.splitlines(),strict=True):
        payload=json.loads(row)
        require(i==payload[0],'feature positions')
        expected[i]=payload
    t0=desc['start']
    schedule, proof=indicators(market,mood,t0+168*HOUR,LEFT,t0,expected)
    require(proof==digest(stored),'feature file discrepancy')
    return schedule,proof


def native(market, signals, protocol, a, b):
    # The original paper accounts use capped 42-62 cent sizes. Their histories
    # determine the eligible dates independently of the funded overlay.
    prices={s:{k:(v[0],v[2]) for k,v in book.items() if a<=k<b} for s,book in market.items()}
    records={}
    audit={}
    for role in orig.ROLES:
        settled, busy, block=8_000_000,-1,protocol['hours'][role-1]
        events, coverage={}, Counter()
        for t in range(a,b,6*HOUR):
            ticker=signals[t][role]
            coverage['reviews']+=1
            if not ticker:
                coverage['no_signal']+=1
                continue
            coverage['signals']+=1
            if t<=busy:
                coverage['overlap']+=1
                continue
            if t+(block+1)*HOUR>=b:
                coverage['window_end']+=1
                continue
            cents=min(62,(min(settled//10,820_000)-6200)//10000)
            if cents<42:
                coverage['too_small']+=1
                continue
            stake=cents*10000
            why, mark, ratio=orig.archived_price(prices[ticker],t,block)
            require(why in ('time','stop'),'invalid validated market')
            coverage[why]+=1
            net=orig.legacy_credit(stake,ratio,20)-stake-6200
            events[t]=dict(decision=t,entry=t+HOUR,event=why,final=mark,role=role,
                           symbol=ticker,ratio=ratio,original_size=stake,original_net=net)
            settled+=net
            busy=mark
        coverage['unreviewed']=0
        audit[role]=dict(coverage)
        records[role]=events
    return records,audit


def normalized(records, audit, protocol, a, b):
    result={}
    for role in orig.ROLES:
        events=[dict(decision=v['decision'],symbol=v['symbol'],entry=v['entry'],kind=v['event'],
                     native=v['original_size'],net=v['original_net'],observed=v['final'],ratio=v['ratio'])
                for v in records[role].values()]
        result[role]=dict(events=events,role=role,duration=protocol['hours'][role-1],
                          audit=audit[role],earliest=a,right=b)
    return result


def historical_archives(market, signals, protocol, reference):
    stages, proof = {}, {}
    points=list(map(orig.start, protocol['periods']['majors']))
    for i,phase in enumerate(orig.PERIODS):
        a,b=points[i:i+2]
        records, stats=native(market,signals,protocol,a,b)
        result=normalized(records,stats,protocol,a,b)
        for role,r in result.items():
            original=reference[f'majors/{phase}/{role:02d}']
            require(r==original,(phase,role,'earlier calendar mismatch'))
        stages[phase]=records
        proof[phase]=dict(roles=len(result),opportunities=sum(len(rows) for rows in records.values()),
                          review_grid=(b-a)//(6*HOUR),digest=digest(dump(result)))
    return stages,proof
