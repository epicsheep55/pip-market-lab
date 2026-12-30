"""Retrospective scanner follow-up. No requests, wallet, retry or change to any voter."""
from collections import defaultdict
from native import ROOT,ok,read,iso
import morning as m
import wallet_votes as w


def summarize(pairs,stop):
    market=defaultdict(list)
    items=[]
    last=0
    for p,v in pairs:
        ok((p['token'],p['t'],p['cycle'],p['digest'],p['real'])==
           (v['tag'],v['t'],v['cycle'],v['hash'],v['approved']) and p['t']>=last and
           p['obs']<=p['t']<=stop,'different snapshot')
        last=p['t']
        if v['watch'] or not v['market'] or not v['good'] or not p['good']:continue
        k=p['token'],p['pool']
        market[k].append((p,v))
        if v['approved']:items.append((p,k))
    rows=[]
    for p,k in items:
        start=p['t']
        ready=start+900<=stop
        later=[]
        seen=set()
        for a,v in market[k]:
            if not(start<a['obs']<=a['t']<=start+900 and a['cycle']>p['cycle']):continue
            if a['obs'] in seen:continue
            seen.add(a['obs'])
            later.append(v)
        first=later[0] if later else None
        rows.append(dict(time=m.local(start),token=p['symbol'],ready=ready,
              total=len(later),impact=sum(v['reason']=='impact' for v in later),
              approvals=sum(v['approved'] for v in later),
              first=len(first['y']) if first else None,passed=first['approved'] if first else None,
              seconds=round(first['t']-start) if first else None))
    return dict(rows=rows,through=iso(stop))


def report():
    stages=[j for j in (3,4) if (ROOT/f'follow-prices-{j}.json').exists()]
    if not stages:return None
    j=max(stages)
    pkt,refs=w.inputs(j)
    actual=read(f'wallet-votes-{j}.json')['rows']
    out=summarize(zip(refs,actual,strict=True),min(w.p.END,pkt['through']))
    ok(len(out['rows'])==w.report(j)['approved'],'missed approvals')
    return out


if __name__=='__main__':print(report())
