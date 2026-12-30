"""Audit only the two approved, digest-pinned public summaries. No feed access."""
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path
from statistics import mean


def released(name, expected):
    path=Path(__file__).resolve().parents[1]/'architecture/handoffs'/name
    b=path.read_bytes()
    if hashlib.sha256(b).hexdigest()!=expected:
        raise ValueError('Release identity mismatch')
    return json.loads(b,parse_float=D)


p=released('public-04.json','ed4709251a6c82f3f7564b22e850b6c03eab1bb1ec2b9ef7145dbfa018a5e725')
f=released('floors-04.json','a9261708308b969e487f4f422057219e69a797498590860edbd0c517f6b3b09b')
assert p['sources']==f['sources'] and len(set(p['sources']))==8 and p['starts']==f['n']==4
roles=defaultdict(dict)
for r in p['records']:
    key=(r['slot'],r['category'])
    group=roles[r['comparison']]
    assert key not in group
    group[key]=r
base=roles['cash']
assert len(base)==14 and len(p['records'])==94
for role,group in roles.items():
    for k,r in group.items():
        assert all(r[a]==base[k][a] for a in ('asset','ask','later_bid','bid','yes','volume','quote'))
        assert r['status'] in ('priced','no_peer')
        assert (r['net'] is not None)==(r['status']=='priced')
for k,r in base.items():
    assert abs(r['net']-(D('99.8')*r['later_bid']/r['ask']-100))<D('1e-10')
    assert r['quote']=='USDT' and r['entry_gate']==r['resale_gate']=='too_high' and r['minimum']==5
    assert roles['score'+str(r['yes'])][k]['net']==r['net']
for name in ('rank','random','clearedMean'):
    assert set(roles[name])==set(base)


def slots(group):
    out=defaultdict(list)
    for (s,_),r in group.items():
        if r['net'] is not None:
            out[s].append(r['net'])
    return {s:mean(v) for s,v in out.items()}


def close(a,b):
    return a==b or (a is not None and b is not None and abs(a-b)<D('1e-9'))


report={}
for c in p['comparisons']:
    name=c['comparison']
    g=roles[name]
    by=slots(g)
    vals=[x['net'] for x in g.values() if x['net'] is not None]
    net=mean(by.values()) if by else None
    assert (len(g),len(vals),len(by))==(c['selected'],c['paired'],c['starts'])
    assert close(net,c['net'])
    assert all(close(v,c['outcomes'][str(k)]) for k,v in by.items())
    report[name]=dict(rows=len(g),priced=len(vals),starts=len(by),positive=sum(x>0 for x in vals),
                      per_start=by,net_pp=net,pooled_pp=mean(vals) if vals else None)
scores={s:set(r['asset'] for r in roles['score'+str(s)].values()) for s in (10,11,12)}
names=Counter(r['asset'] for r in base.values())
assert not set.intersection(*scores.values()) and len(names)==8
assert sum(v*v for v in names.values())==34
support={s:{k:r['net'] for k,r in roles[str(s)+'vs9'].items() if r['status']=='priced'}
         for s in (10,11,12)}
assert [len(g) for g in support.values()]==[3,1,0]
assert not (support[10].keys() & support[11].keys())
assert sum(r['self_draw'] for r in roles['random'].values())==9
assert all(not r['self_draw'] or r['net']==0 for r in roles['random'].values())
assert len(roles['multiRank'])==1
rank=roles['rank']
ties=[(k,r) for k,r in rank.items() if r['count']>1]
assert len(ties)==1 and ties[0][0]==(0,'payments')
k,r=ties[0]
assert r['peers'].split()==['ZECUSDT','LTCUSDT']
assert all(x['net']==0 for x in rank.values() if x['count']==1)
ltc=base[k]['net']-2*r['net']
assert sum(x['count'] for x in rank.values())==f['flagged']['obs']==15
assert f['all']['obs']==1955 and f['all']['within']==0 and f['flagged']['minimum']==5
assert f['voting']['obs']+f['tracking']['obs']==1955
assert f['all']['obs']==sum(x['obs'] for x in f['by_slot'])
assert 'records' not in f

# Model sensitivity only. Neither arbitrary latent role is a recorded leader.
# On four observed nine-control cells, hold observed roles and peers fixed.
center=(sum(support[11].values())-sum(support[10].values()))/4
def gap(missing11,missing10):
    return center+(sum(missing11)-missing10)/4
lo,hi=gap([D(-1)]*3,D(1)),gap([D(1)]*3,D(-1))
assert lo<0<hi and lo==center-1 and hi==center+1
all_offer_center=sum(support[11].values())/4-sum(
    v/(4*sum(k[0]==s for k in roles['score10'])) for (s,_),v in support[10].items())
pool=[x['count'] for x in roles['clearedMean'].values()]
assert sum(pool)==63
# Hypothetical independent uniform choices, not evidence of the actual draw law.
coeff=[1]
for n in pool:
    new=[0]*(len(coeff)+1)
    for i,c in enumerate(coeff):
        new[i]+=(n-1)*c
        new[i+1]+=c
    coeff=new
out=dict(leader_counts=names,comparisons=report,
         adjusted_four_cells=dict(center=center,low=lo,high=hi),
         extended_offers=dict(center=all_offer_center,low=all_offer_center-D('1.5'),
                              high=all_offer_center+D('1.5')),
         conditional_ltc_net=ltc,rank_memberships=15,cleared_memberships=sum(pool),
         hypothetical_uniform_self_mean=str(sum(F(1,n) for n in pool)),
         hypothetical_independent_tail=str(F(sum(coeff[9:]),sum(coeff))))
print(json.dumps(out,indent=2,default=str))
