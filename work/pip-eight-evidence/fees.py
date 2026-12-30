"""Separate fee sensitivity on a sealed time series. No private account access."""
from __future__ import annotations
import math,time,json
import native as n
from native import RULES,CASES,ok,read,write,ROOT
def check():
    n.confirm()
    h=read('pre-dec.json')
    ok(n.sha((ROOT/'pre-dec.json').read_bytes())=='5cab63c495af960eeef0e068ba23ec339ba67fd2d4d615b602b0edbebc0deee5' and
       n.hashes(h['files'])==h['files'],'later sample changed')
    g=read('replay-frozen.json')
    ok(n.sha((ROOT/'replay-frozen.json').read_bytes())=='f62d53e08e73bcee1ae41ec6daf5430272f9e6a528ef0524e8b4d0fa4b6ead48'
        and g['files']==n.hashes(g['files']),'projection inputs changed')
def same(rows,fee,stress):
    value=0;best=float('-inf');payments=0
    for r in rows:
        paid=(r['entry']+r['exit'])*fee/1e9
        outcome=(r['cash_out']*(100-stress)//100-r['cash_in'])/1e6-paid
        best=max(best,outcome);payments+=paid;value+=outcome
    return dict(n=len(rows),net=value,no_best=value-best if rows else 0,fees=payments)
def compute(p):
    q=n.tape(p);lo,hi=n.bounds(p)
    times=n.candidates(q,lo,hi)
    out=[]
    for i,a in enumerate(read('native-'+p+'.json')['trials']):
        r=a['primary']['trades']
        ok(abs(same(r,50000,0)['net']-a['primary']['net'])<1e-9,'reconciliation')
        proposal=n.path(q,times[i],lo,hi,n.Friction(fee=21000))
        stressed=n.path(q,times[i],lo,hi,n.Friction(fee=21000,extra=100))
        out.append(dict(same=same(r,21000,0),same_stress=same(r,21000,1),optimized=proposal,
            small_stress=stressed,interval=n.ci(proposal['trades'],lo,hi)))
    return out
def quote():
    q=read('sample1.json')
    a,b=q['buy'],q['reverse']
    ok(not q['signed'] and a['minimum']==b['raw'] and a['raw']==750000 and b['minimum']==738637,'indicative amounts')
    return dict(quoted_at=a['at'],minimum=b['minimum'],raw=a['raw'],full=(a['raw']+6129)/b['minimum']-1,
             lower=(a['raw']+2574.18)/b['minimum']-1)
if __name__=='__main__':
    check()
    all={}
    for p in n.PERIODS:
        rows=compute(p)
        all[p]=rows
        print(p,'lower fee totals',[(r['optimized']['n'],round(r['optimized']['net'],5))for r in rows],flush=True)
    print(write('fee-check.json',dict(cases=all,quote=quote())))
