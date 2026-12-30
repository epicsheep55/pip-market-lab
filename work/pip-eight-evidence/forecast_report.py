"""Human-readable native skill evidence with unchanged probability and verdict text."""
from __future__ import annotations
from pathlib import Path
import json, math, statistics
import native as n, panel, four, rotation_tm as rt, forward
from native import ROOT,ok
from panel import utc
def odds(row):
    long='p_target'in row
    fields=('p_target','p_stop','p_neither','p_green','median_close','p5_close','p95_close','avg_R')if long else ('target','stop','neither','green','median','p5','p95','avg')
    values=[row[k]for k in fields]
    assert all(math.isfinite(k)for k in values)
    ok(abs(sum(values[:3])-1)<.0003 and all(0<=k<=1 for k in values[:4]),'odds')
    ok(values[5]<=values[4]<=values[6],'quantiles')
    ok(row.get('seed',19)==19 and row.get('replays',10000)==10000,'path settings')
    return values
def history(x):
    if 'exits'in x:
        d=x['exits'];vals=(sum(d.values()),d.get('target',0),d.get('stop',0),d.get('time',0),x['avg_r'])
    elif 'targets'in x:vals=(x['n'],x['targets'],x['stops'],x['neither'],x['avg'])
    else:vals=tuple(x[k]for k in ('n','target','stop','neither','avg_r'))
    ok(sum(vals[1:4])==vals[0],'history')
    return vals
def one(source,name,t,x,hist,unit,setup,observed=None):
    return dict(source=source,title=name,date=utc(t),values=odds(x),history=history(hist),unit=unit,setup=setup,
                verdict=x['verdict'],notes=x['notes'],observed=observed)
def gather():
    items=[];omitted=[];cover={}
    for r in n.read('simulations.json')['checks']:
        p=r['sim'];a=r['observed']
        items.append(one('SOL signals',r['name'],p['start'],p,r['history'],'USD','Prior matches of this rule',
            f"Replayed trade after costs {a['net']:+.6f} USD."))
    for r in n.read('rotation-tm.json')['forecasts']:
        for hz in ('72','6'):
            p=r[hz];name=r['coin']+' · '+hz+'h'
            if 'reason'in p:
                omitted.append([name,utc(r['t']),p['reason']+' ('+str(p['n'])+')']);continue
            items.append(one('Token rotation',name,r['t'],p,p['history'],'index','Intact prior windows'))
    stages=['dev']+(['last']if (ROOT/'pool-last.json').exists()else ['first']if (ROOT/'pool-first.json').exists()else [])
    for stage in stages:
        d=n.read('pool-'+stage+'.json')
        tapes,_,_=four.tapes(stage)
        good=[r for r in d['forecasts']if 'skill'in r]
        for r in d['forecasts']:
            name=r['k']+' · 1h'
            if 'reason'in r:omitted.append([name,utc(r['t']),r['reason']]);continue
            series=four.history(tapes[r['k']],r['t'])
            old=rt.history(series);ok(old['n']==r['n'],'hours')
            items.append(one('Pool history'if stage=='dev'else 'New pools',name,r['t']+n.S,r['skill'],old,
                 'index','Intact earlier hours',f"Observed hour return {(r['actual']-1):+.2%}. The 15% downside level was "+('touched.'if r['stop']else'not touched.')))
        if good:
            cover[stage]=dict(n=len(good),hits=sum(x['stop']for x in good),
              models={k:dict(cover=sum(x[k]['cover']for x in good),brier=statistics.mean(x[k]['brier']for x in good),
              width=statistics.mean(x[k]['high']-x[k]['low']for x in good),score=statistics.mean(x[k]['score']for x in good))for k in ('independent','blocks','intact')})
    for stage in ('early','recent'):
        if not (ROOT/('weekly-'+stage+'.json')).exists():continue
        seen=set()
        label='SOL / USDT'if stage=='early'else'SOL / USDC'
        for r in n.read('weekly-'+stage+'.json')['forecasts']:
            ok(r['t']not in seen,'duplicate weekly');seen.add(r['t'])
            if r['why']!='ok':omitted.append([label,utc(r['t']),r['why']]);continue
            ok(r['latest']<=r['t']-n.D+n.S,'embargo')
            a=one('Weekly test',label+' · 72h',r['t'],r['odds'],r['prior'],'USD','Overlapping prior windows')
            ok(a['history'][0]==r['n'],'weekly prior')
            items.append(a)
    for r in forward.report():
        d=r.get('projection')
        if not d:continue
        if d['skill'] is None:omitted.append(['Prospective',utc(d['t']),d['state']]);continue
        items.append(one('Prospective','SOL / USDC · 6h',d['t'],d['skill'],d['prior'],'index','Complete prior six-hour windows',
                'Recorded '+utc(d['frozen'])+' UTC. '+d['state']+'.'))
    return dict(records=items,missing=omitted,pool_checks=cover)
def facts(r):
    t,s,m,g,c,p5,p95,avg=r['values']
    num,hit,cut,other,prior=r['history']
    score='no historical average'if prior is None else f'average {prior:+.3f}R'
    return [f'Target first {t:.2%} · Stop first {s:.2%} · Neither {m:.2%} · Green outcome {g:.2%}',
      f"Median close {c:.2f} {r['unit']} · 5th to 95th percentile {p5:.2f} to {p95:.2f} · Average {avg:+.3f}R",
      f"{r['setup']} · {num} cases, {hit} targets, {cut} stops, {other} time exits, {score}.",
      r['verdict'],*r['notes']]+([r['observed']]if r['observed']else [])
def markdown(data):
    d=data['records']
    out=['# Time Machine • price evidence','',
        f'**{len(d)} archived simulations** · 10,000 paths per setup · seed 19 · UTC. These are historical price replays. No order was submitted.',
        '', 'The first three figures show which price threshold came first. A green outcome means the target was first, or neither threshold was hit and price finished above entry. A green outcome can still lose money after costs. One R is the distance from entry to the price stop. The printed verdict and notes refer to price outcomes before costs. Interpret an even or close result as inconclusive.',
        '', 'SOL signal tests used a 12% price stop and 18% target, with 20 disjoint three-day histories and a one-day gap. Weekly tests used the same levels with overlapping historical sequences and a gap of at least 23 hours 55 minutes. Weekly and prospective timestamps are decision times. Prospective six-hour estimates use 12% and 18% on an index starting at 100. All other times identify the start of the simulated holding interval. Costs and conservative fills are evaluated separately.',
        '', 'Rotation and pool simulations use an index starting at 100 with a 15% price stop and 20% target. Real earlier sequences shown for those simulate intact windows. Earlier windows can overlap, so counts do not represent independent trades. Empty history means no valid comparison. The quoted lines below reproduce the local skill output.','']
    last=None
    for r in d:
        if r['source']!=last:
            last=r['source'];out+=['## '+last,'']
        out+=['### '+r['title']+' · '+r['date'],'']
        lines=facts(r)
        out+=lines[:3]+['']
        out+=[ '> '+x for x in [r['verdict'],*r['notes']]]+['']
        if r['observed']:out+=[r['observed'],'']
    if data['missing']:
        out+=['## Excluded forecasts','']
        out+=[f'- {k} · {t} UTC · {v}'for k,t,v in data['missing']]
    return '\n'.join(out)+'\n'
if __name__=='__main__':
    a=gather();print(len(a['records']),len(a['missing']),a['pool_checks']);print(len(markdown(a)))
