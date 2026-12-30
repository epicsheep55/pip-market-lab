"""Reproduce public-vote summary arithmetic and show loss of follow-up support.
Diagnostics are post-release observations, never replacements for the plans.
"""
from pathlib import Path
import json
from hashlib import sha256
from collections import defaultdict,Counter
from fractions import Fraction as Q
from decimal import Decimal
from itertools import combinations

D=Path(__file__).resolve().parent
H=D.parent/'architecture'/'handoffs'
PIN={
  H/'public-60.json':'4b25f12983294ff51bcdf3fbee655aef10ff8ef0e3e73b94c234ab055c666959',
  H/'all-passed-60.json':'4d677a9a90957a1268574c87510e7219a90b3a343c36daadcfff923475a4a979',
  D/'Duration-19-49-audit.json':'7123499948c13208e663ac49df8cf6e0b3395cbe7a8820e6d70ac508caf64f81',
  D/'Ceiling-15-60-audit.json':'6ff48a673d8839a20f82c1aade22f971d8805b285276c907ec0cc32112ac1ab7',
  D/'prospective'/'prefix-60-final.json':'da848c783cf10cf9a029ae628744fa5fe0d24be3bbf3ccdab355e28dd0d12598'}
def read(p):
    b=p.read_bytes()
    if sha256(b).hexdigest()!=PIN[p]:raise ValueError('changed input')
    return json.loads(b,parse_float=Decimal)
def mean(x):
    a=list(x)
    return sum(a,Q(0))/len(a)if a else None
def show(x):return round(float(x),10)if x is not None else None
def grouped(rows,f,key='slot'):
    temp=defaultdict(list)
    for r in rows:temp[r[key]].append(f(r))
    return {i:mean(x)for i,x in temp.items()}
def summary(t):
    j=max(t,key=lambda s:(t[s],-s))
    return dict(starts=len(t),average=show(mean(t.values())),
        positive=sum(x>0 for x in t.values()),without_best=show(mean(v for i,v in t.items()if i!=j)))

def duration():
    obj=read(D/'Duration-19-49-audit.json')
    rows=obj['rows']
    assert len(rows)==71
    for a in rows:
        a['v']=[None if n is None else Q(n) for n in a['results']['20'][0]]
        assert all((v is not None)==(a['start']+h<=35)for h,v in zip((0,2,11),a['v']))
        assert all(z in (None,'missing_packet')for z in a['issues'])
    assert Counter(sum(x is not None for x in r['v'])for r in rows)=={3:20,2:33,1:11,0:7}
    t=[a for a in rows if a['status']=='matched']
    def by(g,j):return grouped(g,lambda a:a['v'][j],'start')
    full=by(t,2)
    early=by(t,0)
    assert len(early)==len(full)==6 and sorted(full)==list(range(19,25))
    gap={i:full[i]-early[i]for i in full}
    assert mean(gap.values())==Q(obj['matched']['20']['long_minus_short'])
    assert all(Q(v)==mean(by(t,i).values())for i,v in enumerate(obj['matched']['20']['net_versus_cash']))
    def support(j,s,e):
        a=[w for w in rows if s<=w['start']<=e]
        assert all(z['v'][j]!=None for z in a)
        return summary(by(a,j))
    pair={i:mean(rate for k,rate in full.items()if k not in i)for i in combinations(full,2)}
    single={}
    for asset in sorted(set(a['symbol']for a in t)):
        m=by([a for a in t if a['symbol']!=asset],2)
        assert len(m)==6
        single[asset]=show(mean(m.values()))
    return dict(four_hour=summary(full),advantage=summary(gap),leaders=71,
      support='All 71 follow-up vectors have an observed bid exactly when start plus offset is at most 35.',
      observed_horizons={'three':20,'first_two':33,'early_only':11,'none':7},
      hour_matched=support(1,19,24),hour_excluded=support(1,25,33),hour_all=support(1,19,33),
      early_matched=support(0,19,24),early_excluded=support(0,25,35),early_all=support(0,19,35),
      common_minutes=235-(max(full)-min(full))*20,
      worst_pair_mean=show(min(pair.values())),removed=min(pair,key=pair.get),
      worst_adjacent_mean=show(min(v for (a,b),v in pair.items()if b==a+1)),
      when_one_symbol_removed=single,
      missing_twelve_mean_to_erase={k:show(-sum(a.values())/12)for k,a in [('long',full),('gap',gap)]},
      invalid=13,spaced_supported=obj['matched']['20']['disjoint_supported'],
      spaced_delta=show(Q(obj['matched']['20']['disjoint_delta'])))

def public():
    x=read(H/'public-60.json')
    rows=x['records']
    y=read(D/'prospective'/'prefix-60-final.json')
    assert len(rows)==len(y['pairs'])==1112 and not y['pair_conflicts']
    pk=lambda r:(r['comparison'],r['slot'],r['category'],r['asset'])
    a={pk(r):r for r in rows}
    assert len(a)==len(rows)
    for r in y['pairs']:
        z=a[pk(r)]
        for k in ('yes','quote','status','peers','count','self_draw','entry_gate','resale_gate','minimum'):
            assert r[k]==z[k],(k,pk(r))
        for k in ('net','gross','drift','stress','ask','bid','later_bid'):
            if r[k]is None:assert z[k]is None
            else:assert abs(Q(r[k])-Q(z[k]))<=Q(1,10**9),(k,pk(r))
    def priced(key):return [v for v in rows if v['comparison']==key and v['status']=='priced']
    def net(v):return Q(v['net'])
    def raw(v):return Q(v['later_bid'])/Q(v['ask'])*Q(499,5)-100
    def totals(v,f):return summary(grouped(v,f))
    output={}
    for col in x['comparisons']:
        k=col['comparison']
        p=priced(k)
        t=totals(p,net)
        assert t['starts']==col['starts']and len(p)==col['paired']
        for out,idx in [('average','net'),('without_best','drop_best')]:
            assert abs(t[out]-float(col[idx]))<1e-9
        output[k]=dict(**t,pairs=len(p))
    for k in ('cash','score10','score11','score12'):
        assert all(abs(raw(r)-net(r))<Q(1,10**8)for r in priced(k))
    alt={}
    for k in ('rank','clearedMean'):
        p=priced(k)
        assert all(r['count']==len(r['peers'].split()) and r['asset']in r['peers'].split()for r in p)
        group=[r for r in p if r['count']>1]
        # With k members including the leader, leader minus others scales by k/(k-1).
        def delta(v):return net(v)*v['count']/(v['count']-1)
        def drift(v):return Q(v['drift'])*v['count']/(v['count']-1)
        alt[k]=dict(single_only=len(p)-len(group),multiple=len(group),against_others=totals(group,delta),
                    drift_vs_others=totals(group,drift),focal=totals(group,raw),
                    others=totals(group,lambda v:raw(v)-delta(v)))
    ten=priced('10vs9')
    assert all(v['yes']==10 and v['count']==1 and v['asset']!=v['peers']for v in ten)
    return dict(status='12 comparison summaries reproduced from 1112 records',
        cash_ask_bid=totals(priced('cash'),raw),exact_ten=totals(ten,raw),
        paired_nine=totals(ten,lambda v:raw(v)-net(v)),published=output,exclusion=alt,
        self_draws=sum(r['self_draw']for r in priced('random')),
        supported_packet_count=sum(a['state']=='ready'for a in y['files']))

def flags():
    t=read(H/'all-passed-60.json')['data']['events']
    rows=[x for a in t.values()for x in a]
    assert len(rows)==247
    z=[]
    for a in rows:
        if a['bid']is None:
            assert a['after']is None
            continue
        q=Q(499,5)*Q(a['bid'])/Q(a['ask'])-100
        assert abs(q-Q(a['after']))<Q(1,10**8)
        z.append(q)
    tao=[Q(499,5)*Q(a['bid'])/Q(a['ask'])-100 for a in t['TAOUSDT']if a['yes']==10]
    return dict(passed=len(rows),priced=len(z),positive=sum(v>0 for v in z),
        tao_at_ten=dict(n=len(tao),positive=sum(v>0 for v in tao),mean=show(mean(tao))),
        minimum_counts=dict(Counter(str(a['minimum'])for a in rows)))

def report():
    ceil=read(D/'Ceiling-15-60-audit.json')
    return dict(sources={p.name:h for p,h in PIN.items()},
        scope='Arithmetic review of published results. Post-release exclusions illustrate dependence and missingness. No unobserved quotes are filled.',
        duration=duration(),comparisons=public(),all_passes=flags(),ceiling={k:ceil[k]for k in
            ('scheduled','received','invalid','empty','original_occupied','fully_observed','verdict')})
if __name__=='__main__':
    r=report()
    raw=(json.dumps(r,sort_keys=True,indent=2)+'\n').encode()
    p=D/'Selection-60.json'
    if p.exists():assert p.read_bytes()==raw
    else:
        with p.open('xb')as f:f.write(raw)
    print('receipt',sha256(raw).hexdigest())
    print(r['duration'],r['comparisons']['exact_ten'],r['all_passes'])
