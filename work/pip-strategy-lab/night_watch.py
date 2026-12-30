"""Manual watch-only diagnostics for public, post-closure market observations.

Never publishes or changes a scanner row, submits an order, opens the wallet,
or makes a network request. The primary study stays sealed and independent.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from statistics import median
from types import SimpleNamespace
from pathlib import Path
import math, os, time, tempfile, json

from market_snapshot import (
    MARKET, ORIGINAL, ROOT, STATE, require, sha, checksum, trusted, read_previous, mh,
    warning, identity, point, History, tally, holders, strength, stability, path,
    safe_name, guess, WSOL, USDC, NEW
)
from night_cost import mock
from agents.trade import make_plan

BIND='dcca5ae0d1eaeed26e30b0126c8ec2a9683131f84f2f52eb07ff32427736959c'
RULE=trusted(ROOT/'night-watch-start.json',BIND)
require(RULE['protocol']==checksum(ROOT/'Night-watch.md') and RULE['at']<RULE['start'],
        'Different study')
START,END,FINAL,STOP=[RULE[k]for k in ('start','end','follow','stop')]
STORE=ROOT/'night-watch-facts.json'
THREE='triple'
STRICT='strict'
COMPARE='pair'
LABELS={THREE:'Three indicators',STRICT:'Three plus Rug Filter and Migration',COMPARE:'Rug Filter and Migration'}
def verify(data):
    require(data['bind']==BIND and data['sum']==sha([data['rows'],data['finished'],data['exclusions']]),
            'Unexpected observation history')
    seen=set()
    for r in data['rows']:
        key=(r['cycle'],r['token'])
        require(STOP<r['t']<=FINAL and key not in seen and 0<=r['t']-r['stamp']
             and 0<r['price']<math.inf and set(r['indicators'])<=NEW and r['cycle']>3503
             and type(r['flag']) is bool and type(r['checks']) is bool
             and not ('approved' in r or 'signature' in r or 'mint' in r),'Invalid watch fact')
        seen.add(key)
    require(all(a['t']<=b['t'] for a,b in zip(data['rows'],data['rows'][1:])),'Out of order')
    return data

def project(r,c,past,flagged):
    now=r['at']
    h=History(point(c,r['cycle'],now),tuple(past),flagged,True)
    ctx=SimpleNamespace(market=h,token=c,now=now,reference_only=False)
    indicators=[f(ctx) for f in (strength,stability,holders)]
    require({x['agent']for x in indicators}==NEW,'Unexpected indicators')
    positive=[x['agent']for x in indicators if x['vote']=='YES']
    checks={'RUG_GUARD','MIGRATION'}<={x['agent']for x in r['votes']if x['vote']=='YES'}
    # Test amounts only. The fixed rate yields the recorded $0.0031 ceiling.
    plan=make_plan(c,mock(61.38)|{'cash':7.68})
    require(plan.gas_usd==.0031,'Unexpected fee sensitivity')
    return dict(token=sha(c.mint),pool=sha(identity(c)),symbol=safe_name(c.symbol),cycle=r['cycle'],
                t=now,stamp=c.observed_at,price=c.price,flag=flagged,
                indicators=positive,checks=checks,amount=plan.amount,
                costs=guess(c.token_program,c.quote_mint,plan.amount,plan.gas_usd))

def snapshot():
    require(STORE.resolve()==STORE,'Unexpected output path')
    old=verify(json.loads(STORE.read_bytes())) if STORE.exists() else None
    if old and old['finished']:return old
    baseline=read_previous()
    require(sha(baseline[:RULE['baseline_len']])==RULE['baseline'],'Funded evidence changed')
    stream=list(mh.journal(STATE,START))
    require(stream and stream[-1]['at']<=START-3500,'Warm-up incomplete')
    rows=[]
    finished=''
    flags=set(RULE['warnings'])
    excluded=Counter()
    history=defaultdict(deque)
    repeats=Counter((r['cycle'],r['mint'])for r in stream)
    for r in reversed(stream):
        if r['at']>FINAL:
            finished='Window complete'
            break
        after=r['at']>STOP
        if after and (r.get('roster')!=ORIGINAL or r.get('reference_only') is not True):
            finished='Roster changed'
            break
        c=mh.evidence(r)
        token=sha(c.mint)
        if warning(c):flags.add(token)
        d=tally(r['votes'])
        if (r.get('roster') not in (ORIGINAL,MARKET) or r.get('faults')!=[] or len(r['votes'])!=12
             or d.faults or r.get('yes')!=d.yes or tuple(r.get('vetoes',()))!=d.vetoes
             or repeats[r['cycle'],r['mint']]!=1 or not all(identity(c))
             or not (0<c.price<math.inf) or not (0<c.observed_at<=r['at'])):
            if after:excluded['incomplete']+=1
            continue
        q=history[identity(c)]
        while q and q[0].at<r['at']-3600:q.popleft()
        require(not q or (q[-1].cycle<r['cycle'] and q[-1].at<r['at']),'History discontinuity')
        if after:
            require(r.get('approved') is False and r.get('entered') is False,'Unexpected watch-only outcome')
            rows.append(project(r,c,q,token in flags))
        q.append(point(c,r['cycle'],r['at']))
    if old:require(old['rows']==rows[:len(old['rows'])],'Earlier watch record changed')
    data=verify(dict(bind=BIND,rows=rows,finished=finished,exclusions=dict(excluded),
                     sum=sha([rows,finished,dict(excluded)])))
    with tempfile.NamedTemporaryFile(mode='wb',dir=ROOT,delete=False)as dest:
        dest.write(json.dumps(data,separators=(',',':'),allow_nan=False).encode('ascii'))
        dest.flush();os.fsync(dest.fileno())
    os.replace(dest.name,STORE)
    require(verify(json.loads(STORE.read_bytes()))==data,'Read back failed')
    return data

def signals(rows,kind):
    require(kind in LABELS,'Invalid group')
    taken={}
    for r in rows:
        if not (START<=r['t']<END) or r['flag']:continue
        if kind in (THREE,STRICT) and set(r['indicators'])!=NEW:continue
        if kind in (STRICT,COMPARE) and not r['checks']:continue
        taken.setdefault(r['pool'],r)
    return list(taken.values())

def table(data):
    rows=data['rows']
    result=[]
    for kind,label in LABELS.items():
        anchors=signals(rows,kind)
        for minutes in (15,60):
            mature,moves,covered=path(rows,anchors,minutes)
            result.append((label,minutes,len(anchors),mature,len(moves),median(moves)if moves else None,
                           sum(covered),len(covered)))
    return result

def main():
    data=snapshot()
    print('Public observations',len(data['rows']),'excluded',sum(data['exclusions'].values()),
          'state',data['finished']or 'collecting')
    for r in table(data):print(*r)

if __name__=='__main__':main()
