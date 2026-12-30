"""Synthetic conditional identification with no known exact reserve ratio.

A separate extension of smaller_lot.py. No network use or pricing of actual
records. Exact credited output amounts, verified common state, integer reserves
and the fixed synthetic fee model are assumptions.
"""
from collections import Counter,defaultdict
from itertools import product
from fractions import Fraction as F
from math import ceil,floor
from smaller_lot import U,R,natural,net


def old_scales(a,y,c,s,cap):
    # The unrounded amounts u,v satisfy u*v<a*c. Solving for X yields
    # X=a*v*(u+c)/(a*c-u*v), strictly increasing in both arguments.
    low=a*c-y*s
    if low<=0:
        return 1,0
    above=a*c-(y+1)*(s+1)
    start=ceil(F(a*s*(y+c),low))
    stop=cap
    if above>0:
        stop=min(stop,(a*(s+1)*(y+1+c)-1)//above)
    return start,stop


def bounds(a,c,y,s,b):
    # A continuous extension to the closed rectangle, even when one corner
    # itself would not describe an achievable state. A conservative envelope.
    if not (0<a and 0<c and 0<=b<=a and y*s<a*c):
        raise ValueError("inconsistent original pair")
    def formula(u,v):
        return F(b*c*u*(a+v),a*c*(v+b)+(a-b)*u*v)
    if b==0:
        return 0,0
    return floor(formula(y,s+1)),ceil(formula(y+1,s))-1


def infer(gross,y,s,small,r=0,j=0,cap=U,steps=12000):
    natural(cap)
    for arg in (gross,y,s,small):
        natural(arg,high=cap)
    natural(steps,high=100000)
    if small>gross:
        raise ValueError("expected non-increasing input")
    for rate in (r,j):
        natural(rate,0,R-1)
    a,c,b=net(gross,r),net(y,j),net(small,r)
    left,right=old_scales(a,y,c,s,cap-gross)
    if left>right:
        return {"status":"contradiction"}
    zlo,zhi=bounds(a,c,y,s,b)
    if right-left+1>steps:
        return dict(status="unresolved_budget",buy_envelope=(zlo,zhi))
    costs=Counter()
    used=0
    for x in range(left,right+1):
        low=max(1,ceil(F(y*(x+a),a)),c*x//(s+1)-c+1)
        high=min(cap-y,((y+1)*(x+a)-1)//a,c*x//s-c)
        if used+max(0,high-low+1)>steps:
            return dict(status="unresolved_budget",buy_envelope=(zlo,zhi))
        for v in range(low,high+1):
            assert a*v//(x+a)==y and c*x//(v+c)==s
            z=b*v//(x+b)
            w=net(z,j)
            t=w*x//(v+w)
            assert zlo<=z<=zhi and z<=y
            smin,smax=bounds(c,a,s,y,w)
            assert smin<=t<=smax
            costs[z,t]+=1
            used+=1
    if not costs:
        return {"status":"contradiction"}
    dust={sale==0 for (_,sale)in costs}
    status=("dust" if dust=={True} else "mixed_dust" if True in dust else
            "unique" if len(costs)==1 else "unresolved")
    return dict(status=status, states=sum(costs.values()),joint=costs,
                buy_envelope=(zlo,zhi))


def small_grid(cap=18):
    # Completely independent forward enumeration by individual reserves.
    tests=0
    for gross in range(2,9):
        for small in range(1,gross+1):
            for r,j in ((0,0),(2000,3500)):
                tables=defaultdict(Counter)
                for x,v in product(range(1,cap+1),repeat=2):
                    def forward(g):
                        a=g-ceil(F(g*r,R))
                        y=floor(F(v*a,x+a))
                        b=y-ceil(F(y*j,R))
                        return y,floor(F(x*b,v+b))
                    y,s=forward(gross)
                    if x+gross>cap or v+y>cap or min(y,s)<=0:
                        continue
                    tables[(y,s)][forward(small)]+=1
                for y in range(1,cap+1):
                    for s in range(1,gross+1):
                        inv=infer(gross,y,s,small,r,j,cap)
                        truth=tables.get((y,s))
                        if truth is None:
                            assert inv=={"status":"contradiction"}
                        else:
                            assert inv["joint"]==truth
                        tests+=1
    return tests


def run():
    ab=infer(750000,696376,649821,620000,2000,2000)
    assert ab["states"]==1697
    assert ab["joint"]==Counter({(582704,549577):759,(582704,549578):588,
                                 (582705,549578):280,(582705,549579):70})
    near=infer(750000,696377,649823,620000,2000,2000)
    assert near["states"]==1696
    assert near["joint"]==Counter({(582705,549579):1612,(582705,549580):84})
    assert infer(750000,696377,649823,620000,2000,2000,steps=20)["status"]=="unresolved_budget"
    assert infer(4,3,2,3)["status"]=="unresolved_budget"
    assert infer(4,3,4,3)["status"]=="contradiction"
    varied=infer(20,1600,13,18)
    assert varied["states"]==108 and len(varied["joint"])==7
    assert set(varied["joint"])=={(z,12) for z in range(1465,1472)}
    return dict(checked_states=small_grid(),example_pairs=len(ab["joint"]),
                second_pairs=len(near["joint"]),unknown_ratio_pairs=len(varied["joint"]))


if __name__=="__main__":
    print(run())
