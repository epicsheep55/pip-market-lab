"""Aggregate-only support and a synthetic identification example at the released 18-start cut.
No return estimates or new filters are selected from the released prices.
"""
from fractions import Fraction as F
from itertools import combinations,product
from collections import Counter
from math import prod
from hashlib import sha256
from pathlib import Path
import json

DIGEST={"public-18.json":"5b9f26a3847f9857920a59bf0aff7a477dda4d5cd41000490c043f7d2555ed3a","floors-18.json":"3aaddc04321a92fd9035026109928f074712826a8e7ed20a90884c67d413feff","repeats-18.json":"c4df263ff0ba1594811bca987524fa72011478b761739f135ee742aa0051f433"}

def read():
    root=Path(__file__).resolve().parent.parent/'architecture'/'handoffs'
    payload={}
    for name,h in DIGEST.items():
        raw=(root/name).read_bytes()
        assert sha256(raw).hexdigest()==h
        payload[name.split('-')[0]]=json.loads(raw.decode('utf-8-sig'))
    return payload

def margins(docs):
    f,r,p=docs['floors'],docs['repeats'],docs['public']
    assert f['n']==p['starts']==r['last']==18
    assert p['observed']==p['expected_observations']==36
    quantities={}
    for k in ('all','voting','tracking','flagged'):
        z=f[k]
        assert z['above']==z['obs'] and z['unknown']==z['within']==0
        tiers={int(x['minimum']):x['observations']for x in z['tiers']}
        assert set(tiers)<=set([1,5]) and sum(tiers.values())==z['obs']
        quantities[k]=(z['obs'],z['assets'],z['pairs'],z['slots'])
    assert quantities['all'][:3]==(8822,541,556)
    assert quantities['flagged']==(55,11,11,16)
    assert quantities['voting'][0]+quantities['tracking'][0]==quantities['all'][0]
    assert f['flagged']['minimum']==5 and f['flagged']['minimum_rows']==55
    usd=f['by_quote']['USDC']
    assert (usd['obs'],usd['pairs'])==(41,15)
    assert {int(x['minimum']):x['observations']for x in usd['tiers']}=={1:2,5:39}
    # Pair coverage, flagged-pair counts and the 16 occupied starts restrict
    # the possible overlap. No token-level join is assumed.
    cells=[(k,z) for k in range(12)for z in range(40)if
        k<=z<=16*k and 11-k<=55-z<=16*(11-k)and 41-z>=15-k]
    assert min(z for k,z in cells)==0 and max(z for k,z in cells)==35
    assert max(k for k,z in cells)==9
    t=r['analysis']['total']
    assert (t['starts'],t['matched'],t['starts_with_skip'],t['empty'],t['invalid'])==(10,8,7,2,0)
    assert (t['planned'],t['planned_repeat'],t['unpriced'],t['bases'])==(21,16,0,6)
    obs=t['observations']
    assert obs['fresh']==obs['fresh_negative']==5 and obs['repeat']==obs['repeat_negative']==16
    return dict(groups=quantities,usdc_flags_upper_from_margins=35,revisits=44,
                selected=21,negative=21,repeat=16,fresh=5)

def witness(flip):
    # Fictional histories with the same disclosed headline counts. The
    # actual eligibility list and actual observed history are not reproduced.
    selected=['GHIJ','ABCD','ABCD','ABC','AB','ADF','ADE','ADE','A','BC','','']
    flags=['GHK']+['GHI']*5+selected[:2]+[s+'G'for s in selected[2:9]]+['BCH','','']
    assert len(flags)==18 and sum(map(len,flags))==55
    assert len(set(''.join(flags)))==11 and sum(bool(g)for g in flags)==16
    groups=[]
    holds=[]
    histories={'repeat':Counter(),'fresh':Counter()}
    for j,record in enumerate(selected[2:],2):
        if not record:continue
        recent=set(selected[j-2]+selected[j-1])
        active={x:F(-2)for x in record}
        if j+7==12:active['D']=F(-2)+flip
        if j+7==13:active['E']=F(-2)-flip
        fresh=[v for k,v in active.items()if k not in recent]
        repeat=[v for k,v in active.items()if k in recent]
        for value in fresh:histories['fresh'][value]+=1
        for value in repeat:histories['repeat'][value]+=1
        K=len(active)
        groups.append((K,len(repeat),sum(active.values())/K,sum(fresh,F(0))/K))
        holds.append([sum(z,F(0))/K for z in combinations(active.values(),len(fresh))])
    assert [r for _,r,_,_ in groups]==[4,3,2,1,2,3,1,0]
    assert len(groups)==8 and sum(k for k,r,x,y in groups)==21
    assert sum(r for k,r,x,y in groups)==16
    assert prod(map(len,holds))==9
    original=sum(x for k,r,x,y in groups)/8
    muted=sum(y for k,r,x,y in groups)/8
    draws=Counter(sum(combo)/8 for combo in product(*holds))
    mean=sum(k*v for k,v in draws.items())/sum(draws.values())
    assert mean==sum((k-r)*x/k for k,r,x,y in groups)/8
    assert original==-2 and muted==F(-1,2)
    return dict(retained=muted,all=original,centered=muted-mean,counts=histories,draws=draws)

def check():
    actual=margins(read())
    a,b=witness(1),witness(-1)
    assert a['counts']==b['counts']
    assert a['centered']==-b['centered'] and abs(a['centered'])==F(1,72)
    assert sum(a['draws'].values())==sum(b['draws'].values())==9
    return dict(observed_coverage=actual,synthetic_control_gaps=[
        str(a['centered']),str(b['centered'])])

if __name__=='__main__':print(check())
