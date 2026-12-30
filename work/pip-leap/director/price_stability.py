"""Synthetic one-book vote stability. Never queries a venue or consumes a quote."""
from reachable_votes import spot,teams,HASHES,HOME,make,prior,ref,tally
from copy import copy
from decimal import Decimal as D
from functools import lru_cache
import json

def scan(s,btc,history,tick,exhaustive=False):
    # Synthetic tick sizes only. Mark unavailable instead of extrapolating a snapshot.
    team=teams.team_for(s.base)
    if team not in spot._RULES or s.base=='BTC':raise ValueError('requires an independently supplied BTC reference')
    if tick is None or D(str(tick))<=0:raise ValueError('verified increment missing')
    step=D(str(tick))
    lo=max(D(str(s.low)),D(str(s.bid)))
    hi=min(D(str(s.high)),D(str(s.ask)))
    if hi<lo or lo%step or hi%step:raise ValueError('invalid grid')
    first,last=int(lo/step),int(hi/step)
    model=spot._RULES[team]
    assert (10000+3*model.spread_bps)/(10000-3*model.spread_bps)<1+model.rise_pct*.2/100
    original=tally(s,btc,history)
    if original['vetoes'] or original['waiting']:raise ValueError('no complete clear panel')
    @lru_cache(None)
    def assess(i):
        q=copy(s)
        q.price=float(step*i)
        result=tally(q,btc,history)
        if result['vetoes'] or result['waiting']:raise ValueError('perturbed input not comparable')
        pattern=''.join('1' if r['vote']=='YES' else '0' for r in result['votes'])
        return pattern,result['yes'],result['passed']
    def pieces(a,b):
        # Complete vote vectors are necessary. Equal totals can hide an interior dip.
        va,vb=assess(a),assess(b)
        if va[0]==vb[0]:yield [a,b,*va]
        else:
            mid=(a+b)//2
            yield from pieces(a,mid)
            yield from pieces(mid+1,b)
    out=[]
    for p in pieces(first,last):
        if out and p[2]==out[-1][2]:out[-1][1]=p[1]
        else:out.append(p)
    checks=assess.cache_info().currsize
    if exhaustive:
        for a,b,*v in out:
            for i in range(a,b+1):assert assess(i)==tuple(v)
    return dict(step=str(step),aligned_grid=last-first+1,adaptive_checks=checks,
                exhaustive_checks=last-first+1 if exhaustive else 0,intervals=out,
                endpoint_yes=[assess(first)[1],assess(last)[1]],min_yes=min(x[3] for x in out),
                max_yes=max(x[3] for x in out),always_passes=all(x[4] for x in out))

def check():
    groups={}
    for team,r in spot._RULES.items():
        base=min(k for k in teams._SYMBOLS[team] if k!='BTC'and teams.team_for(k)==team)
        x=100+r.rise_pct
        s=make(base,r,round(x+.02,3),round(x-.01,3),round(x-.01,3),x-.1,100,x+1,round(x+.01,3),(True,)*12)
        s.volume=r.turnover//2
        h=prior(x-.05,x-.06)
        t=scan(s,ref(r),h,'0.01',True)
        assert t['endpoint_yes']==[10,10] and t['min_yes']==9 and not t['always_passes']
        fine=scan(s,ref(r),h,'0.00001',True)
        assert fine['endpoint_yes']==[10,10] and fine['min_yes']==9 and fine['aligned_grid']==3001
        flip=make(base,r,100.01,100.01,100,100,99.45,100.46,100,(True,)*12)
        q=scan(flip,ref(r),prior(100,100),'0.01',True)
        assert q['endpoint_yes']==[8,12]
        changed=[a for a,j,k in zip(spot.AGENTS,q['intervals'][0][2],q['intervals'][-1][2]) if j!=k]
        for b,g,unit in [(ref(r),h,None),(ref(r),h,'0.07'),(ref(r),(),'.01'),(ref(r,True),h,'.01')]:
            try:scan(s,b,g,unit)
            except ValueError:pass
            else:raise AssertionError('unknown inputs accepted')
        groups[team]=dict(two_endpoints=t,fine_grid=fine,one_field=q,changed=changed)
    data=dict(sources=HASHES,groups=groups,order=spot.AGENTS,
              scope='Synthetic public evaluator diagnostic. Hold reported daily change fixed. No claim about historical frequency or order access.',
              adaptive_calls=sum(g['fine_grid']['adaptive_checks'] for g in groups.values()),
              exhaustive_calls=sum(g['fine_grid']['exhaustive_checks'] for g in groups.values()))
    print(data['adaptive_calls'],data['exhaustive_calls'],groups['majors']['two_endpoints'])
    body=(json.dumps(data,indent=2)+'\n').encode()
    dest=HOME/'price-stability.json'
    if dest.exists():assert dest.read_bytes()==body
    else:
        with dest.open('xb')as f:f.write(body)
if __name__=='__main__':check()
