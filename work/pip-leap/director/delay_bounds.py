"""Model-free sign bounds for partially observed timing comparisons, using synthetic cases only."""
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import json
SIGNS=(-1,0,1)
def sign(a):return int(a>0)-int(a<0)
def feasible(a0,late_ask=None,exit_bid=None):
    """Potential signs under strictly positive missing prices and a common exit."""
    assert a0>0 and (late_ask is None or late_ask>0)and(exit_bid is None or exit_bid>0)
    if exit_bid is not None:
        x=F(499,500)*exit_bid
        return {(sign(x-a0),y)for y in (SIGNS if late_ask is None else (sign(x-late_ask),))}
    if late_ask is None:return set(product(SIGNS,repeat=2))
    lo,hi=sorted((a0,late_ask))
    # Every attainable cell is represented by one positive net bid in each interval or boundary.
    return {(sign(x-a0),sign(x-late_ask))for x in (lo/2,lo,(lo+hi)/2,hi,2*hi)}
def bounds(items,zero_loss=True):
    pairs={(0,0)}
    for a,b,p in items:
        possibilities={(int(i>0),int(i>0 and (j<=0 if zero_loss else j<0)))for i,j in feasible(a,b,p)}
        pairs={(n+w,m+loss)for n,m in pairs for w,loss in possibilities}
    assert all(0<=m<=n<=len(items)for n,m in pairs)
    by_positive=[F(m,n)for n,m in pairs if n]
    return dict(starts=len(items),positive_baseline=[min(n for n,m in pairs),max(n for n,m in pairs)],
                lost=[min(m for n,m in pairs),max(m for n,m in pairs)],
                among_positives=[str(min(by_positive)),str(max(by_positive))]if by_positive else None,
                can_have_zero_positive=(0,0)in pairs,
                reachable=sorted(pairs))
def verify():
    assert len(feasible(F(1),F(2)))==5 and len(feasible(F(1),F(1)))==3
    assert len(feasible(F(1)))==9
    assert not any(a>0 and b<=0 for a,b in feasible(F(2),F(1)))
    assert not any(a<=0 and b>0 for a,b in feasible(F(2),F(3)))
    a,b=F(100),F('100.4')
    sample=[(a,b,b)]*6 + [(a,F('99.2'),b),(a,None,F(94)),(a,F('99.2'),None),(a,None,None)]
    result=bounds(sample)
    assert result['lost']==[6,7]and result['among_positives']==['2/3','7/8']
    tie=[(F('99.7'),F('99.8'),F(100))]
    assert bounds(tie)['lost']==[1,1] and bounds(tie,False)['lost']==[0,0]
    assert bounds([(F(100),None,F(99))])['among_positives']is None
    assert bounds([(F(100),F(101),None)])['can_have_zero_positive']
    # Independent exhaustive check on a finite positive-rational support.
    goods=[F(k)for k in range(1,6)]
    net=[F(k,2)for k in range(1,12)]
    for opening,later in product(goods,goods):
        explicit={(sign(x-opening),sign(x-later))for x in net}
        assert explicit==feasible(opening,later,None)
    out=dict(scope='Synthetic only. Positive unconstrained missing prices, no independence or route inference.',
             case=result,zero_counts_as_lost_gain=bounds(tie),negative_only=bounds(tie,False),
             no_observations=bounds([(a,None,None)]*36))
    body=(json.dumps(out,indent=2)+'\n').encode()
    p=Path(__file__).resolve().with_name('delay-bounds.json')
    if p.exists():assert p.read_bytes()==body
    else:
        with p.open('xb')as f:f.write(body)
    print(result)
if __name__=='__main__':verify()
