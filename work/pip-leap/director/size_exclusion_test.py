"""Exhaustive and differential checks. Every price and bank is invented."""
from size_exclusion import *
from depth_bounds import Interior
from depth_bounds_test import reference
from depth_contract_test import seal
from affordability_test import sample
from copy import deepcopy
from random import Random


def rejected(f,*args):
    try:f(*args)
    except Unsupported:return
    raise AssertionError('bad input accepted')


def algebra():
    n=0
    for b,v,w in product((1,2,17,180),(0,-2,-5,-23,-38,-800,-1201),(-1,0,1,4,9,11,45,100,480)):
        for lo,hi in [(1,32),(3,3),(12,19),(14,53)]:
            xs=[i for i in range(lo,hi+1)if b*i*i+v*i+w<=0]
            expected=(min(xs),max(xs))if xs else None
            assert candidates((lo,hi),(b,v,w))==expected
            n+=1
    assert candidates((1,303663),(1,-200000,10**10))==(100000,100000)
    return n


def compare_exact():
    rng=Random(421208)
    outcomes=Counter()
    for i in range(400):
        legs=[]
        for j in range(1+i%4):
            p=rng.randint(Q//3,3*Q)
            L=rng.choice((50,300,10**5,10**12,2**64+7))
            fee=rng.choice((0,1,5,2000,123456,500001))
            usable=rng.choice((5,20,50,2000,10**9))
            z=rng.choice((True,False))
            legs.append(Interior(p,L,fee,p//3,p*4,usable,z))
        valid={}
        for m in range(1,101):
            y=m
            for leg in legs:
                y=reference(leg,y)
                if y is None:break
            assert gross(legs,m)==y
            if y is not None:valid[m]=y
        span=intersect((1,100),chain_interval(legs))
        if not valid:
            assert span is None
            outcomes['unsupported']+=1
            continue
        assert span==(min(valid),max(valid))
        assert len(valid)==span[1]-span[0]+1
        for h in [1,2,5,10,19,100,1000]:
            truth=any(y>=m+h for m,y in valid.items())
            assert decide(legs,span,h)==truth
            assert ascend(legs,span,h)==descend(legs,span,h)==truth
            outcomes['strict'if truth else 'excluded']+=1
    return outcomes


def states():
    a,b=sample('2a'),sample('2b')
    seen=set()
    def expect(status,first=a,last=b,dep=0):
        actual=classify(first,last,'JUP',False,dep)
        assert actual==status,(actual,status)
        seen.add(actual)
    def missing(frame,name):
        rec=deepcopy(frame)
        rec['pools'][name]=dict(ok=False,why='invented refusal')
        return rec
    def tweak(frame,name='JUP-USDC',**changes):
        rec=deepcopy(frame);rec['pools'][name].update(changes)
        return rec
    blank=missing(a,'WSOL-USDC')
    expect('missing_start_mark',blank)
    expect('budget_below_minimum',tweak(a,'WSOL-USDC',sqrt=Q,lower=Q//2,upper=2*Q),dep=1521825)
    expect('unknown_entry_pool',missing(a,'JUP-USDC'))
    expect('no_supported_entry',tweak(a,usable0=1))
    expect('unverified_interval',last=dict(b,bank=a['bank']))
    expect('missing_exit_mark',last=missing(b,'WSOL-USDC'))
    expect('unknown_exit_pool',last=missing(b,'JUP-USDC'))
    expect('no_supported_reversal',last=tweak(b,usable1=1))
    subset=tweak(a,usable0=500000)
    high=tweak(b,sqrt=Q*11//10,lower=Q,upper=Q*12//10)
    expect('positive_full',a,high)
    expect('positive_subset',subset,high)
    expect('excluded_full')
    expect('excluded_subset',subset)
    assert seen==set(PUBLIC_STATUS)
    return len(seen)


def gate():
    packets=[seal(label,sample(label))for label in LABELS[2:]]
    for i in range(16):rejected(final_counts,packets[:i])
    rejected(final_counts,[packets[-1]]+packets)
    rejected(final_counts,[seal('1a')]+packets)
    full=final_counts(packets)
    assert len(full['counts'])==3
    assert all(sum(x.values())==48 for x in full['counts'].values())
    assert set(full)=={'scope','contract','inputs','counts'}
    assert full==final_counts(packets[::-1])
    return 18


if __name__=='__main__':
    print({'quadratics':algebra(),'integer_probes':40000,
           'decisions':dict(compare_exact()),'states':states(),'refused_releases':gate()})
