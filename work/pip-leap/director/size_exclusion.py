"""Existence only. No stake, winner or ranking is published.
All records are supplied by the caller after the final authorized release.
"""
from affordability_check import MINIMUM,P,CAP,FEE,DEPOSITS,opening,spot,route,cost_basis
from depth_contract import bind,scheduled,LABELS,TOKENS
from depth_bounds import Unsupported,Q,DEN,need,positive,chain,chain_interval
from collections import Counter
from fractions import Fraction as Fr
from hashlib import sha256
from math import isqrt,lcm,floor
from pathlib import Path
from itertools import product
import json

METHOD='c7009857949a7531a130eacf23fe80fe957b729d4553daab0bf1ba22bfd47a70'
PUBLIC_STATUS=('missing_start_mark','budget_below_minimum','unknown_entry_pool',
               'no_supported_entry','unverified_interval','missing_exit_mark',
               'unknown_exit_pool','no_supported_reversal',
               'positive_full','positive_subset','excluded_full','excluded_subset')


def intersect(a,b):
    if a is None or b is None:return None
    lo=max(a[0],b[0]);hi=min(a[1],b[1])
    return (lo,hi)if lo<=hi else None


def envelope(legs):
    A,B=Fr(1),Fr(0)
    for leg in legs:
        X,Z=leg.reserves()
        f=Fr(DEN-leg.fee,DEN)
        A,B=A*Z*f/X,B+A*f/X
    assert A>0 and B>0
    return A,B


def real_bound_coefficients(legs,h):
    A,B=envelope(legs)
    scale=lcm(A.denominator,B.denominator)
    a,b=int(A*scale),int(B*scale)
    return b,scale+b*h-a,scale*h


def square_bound(bounds,coef):
    """Independent discriminant cross-check from the reviewers."""
    b,v,w=coef
    disc=v*v-4*b*w
    if disc<0:return None
    root=isqrt(disc)
    return intersect(bounds,(-((v+root)//(2*b)),(root-v)//(2*b)))


def candidates(bounds,coef):
    low,high=bounds
    b,v,w=coef
    assert b>0 and low<=high
    def test(i):return (b*i+v)*i+w
    def clip(i):return min(high,max(low,i))
    vertex=(-v)//(2*b)
    x=min((clip(vertex),clip(vertex+1)),key=test)
    if test(x)>0:
        assert square_bound(bounds,coef)is None
        return None
    # First and last integer on which the continuous fee-and-size test permits cover.
    left=low-1;right=x
    while right-left>1:
        mid=(left+right)//2
        if test(mid)>0:left=mid
        else:right=mid
    first=right
    left=x;right=high+1
    while right-left>1:
        mid=(left+right)//2
        if test(mid)>0:right=mid
        else:left=mid
    result=(first,left)
    assert result==square_bound(bounds,coef)
    return result


def gross(legs,amount):
    """Independent direct-price formulas. None is never an amount."""
    need(positive(amount),'positive gross input')
    for leg in legs:
        p,L=leg.p,leg.L
        z=amount*(DEN-leg.fee)//DEN
        if leg.zero_in:
            end=-((-L*Q*p)//(L*Q+z*p))
            amount=L*(p-end)//Q
        else:
            end=p+z*Q//L
            amount=L*Q*(end-p)//(p*end)
        if not leg.lo<end<leg.hi or not 0<amount<=leg.usable:return None
    return amount


def descend(legs,span,h):
    """At most the length of span iterations, no optimization."""
    low,high=span
    while high>=low:
        amount=gross(legs,high)
        assert amount is not None
        if amount>=high+h:return True
        high=amount-h
    return False


def ascend(legs,span,h):
    """Independent direction and inverse calculation. No forward formula."""
    low,high=span
    while low<=high:
        q=chain_interval(legs,low+h)
        if not q or q[0]>high:return False
        assert q[1]>=high
        if q[0]<=low:return True
        low=q[0]
    return False


def decide(legs,span,h):
    need(positive(h) and span and span[1]>=span[0]>0,'domain or hurdle')
    subset=candidates(span,real_bound_coefficients(legs,h))
    if subset is None:return False
    answer=descend(legs,subset,h)
    assert answer==ascend(legs,subset,h)
    return answer


def classify(a,b,coin,via,deposit):
    x=spot(a)
    if x is None:return 'missing_start_mark'
    size=opening(x,deposit)['stake']
    if size is None:return 'budget_below_minimum'
    budget=(MINIMUM,size)
    try:buy=chain(a['pools'],coin,via)
    except Unsupported:return 'unknown_entry_pool'
    purchase=intersect(budget,chain_interval(buy))
    if not purchase:return 'no_supported_entry'
    if (b is None or b['slot']!=a['slot'][0]+'b' or not positive(b['bank'])
        or b['bank']<=a['bank'] or not 900<=b['clock']-a['clock']<=1140):
        return 'unverified_interval'
    y=spot(b)
    if y is None:return 'missing_exit_mark'
    try:sell=chain(b['pools'],coin,via,True)
    except Unsupported:return 'unknown_exit_pool'
    legs=buy+sell
    domain=intersect(budget,chain_interval(legs))
    if not domain:return 'no_supported_reversal'
    assert intersect(purchase,domain)==domain
    h=floor((deposit+FEE)*x+FEE*y)+1
    assert h+size==cost_basis(size,x,y,deposit)['strict_gain']
    exists=decide(legs,domain,h)
    # Reconcile original and adjusted doses. A cap breach receives no credit.
    for m in {P,size}:
        rows=route(a,b,coin,via,m)
        output=gross(legs,m)
        assert rows['sale']==output
        if m<=size:
            assert (output is not None)==(domain[0]<=m<=domain[1])
            if output is not None and output>=m+h:assert exists
    return ('positive'if exists else 'excluded')+('_full'if domain==budget else '_subset')


def final_counts(authorized):
    frames,pins=bind(authorized)
    need(set(frames)==set(LABELS[2:]),'all 16 released slots required')
    for k,frame in frames.items():
        if frame['clock']is not None:
            need(-60<=frame['clock']-scheduled(k)<92,'ambiguous receipt boundary')
    groups={}
    for dep in DEPOSITS:
        count=Counter({status:0 for status in PUBLIC_STATUS})
        for i,token,via in product(range(2,10),TOKENS,(False,True)):
            state=classify(frames[f'{i}a'],frames[f'{i}b'],token,via,dep)
            assert state in PUBLIC_STATUS
            count[state]+=1
        assert sum(count.values())==48
        groups[dep]=dict(count)
    return dict(contract=METHOD,inputs=pins,counts=groups,
                scope='Counts share the same snapshots and markets. Partial exclusions cannot rule out missing sizes. No amounts or rankings.')


def emit(authorized):
    here=Path(__file__).resolve().parent
    need(sha256((here/'Size-test.md').read_bytes()).hexdigest()==METHOD,'prior method')
    result=final_counts(authorized)
    blob=(json.dumps(result,indent=2)+'\n').encode()
    dest=here/'size-exclusion-final.json'
    if dest.exists():need(dest.read_bytes()==blob,'different prior output')
    else:
        with dest.open('xb')as w:w.write(blob)
    return sha256(blob).hexdigest(),result['counts']
