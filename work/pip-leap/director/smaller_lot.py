"""Offline synthetic set identification for a specified single-pool model.

No blockchain code, network, secrets, venue or clock. The two observations
are independent illustrations on the very same original state. The reverse
must be for the entire credited old lot. These assumptions require separate
evidence. Never apply this calculation to a later sale or different state.
"""
from math import gcd
from collections import defaultdict, Counter
from itertools import product
import json

U=(1<<64)-1
R=10**6


def natural(x,low=1,high=U):
    if type(x) is not int or not low<=x<=high:
        raise ValueError("integer outside the synthetic domain")
    return x


def net(gross,rate):
    return gross*(R-rate)//R


def limit(amount,output,n,d,lo,hi):
    # For X=kd, Y=kn, the expression is a*k*n/(k*d+a).
    # Equality at output is allowed. Equality at output+1 is forbidden.
    left=amount*n-output*d
    if left<=0:
        return 1,0
    lo=max(lo,(output*amount+left-1)//left)
    right=left-d
    if right>0:
        hi=min(hi,((output+1)*amount-1)//right)
    return lo,hi


def pair(k,n,d,gross,in_rate,out_rate):
    a=net(gross,in_rate)
    y=a*(k*n)//(k*d+a)
    c=net(y,out_rate)
    s=c*(k*d)//(k*n+c)
    return y,s


def identify(n,d,gross,y,s,small,in_rate=0,out_rate=0,max_atom=U):
    """Return exact ranges. A zero is a dust scenario, never a completed sale."""
    natural(max_atom)
    for val in (n,d,gross,y,s,small):
        natural(val,high=max_atom)
    for rate in (in_rate,out_rate):
        natural(rate,0,R-1)
    if gcd(n,d)!=1 or small>gross:
        raise ValueError("expected a reduced ratio and a non-increasing input")
    # Each independent branch can receive the gross input into its vault.
    lo=1
    hi=min((max_atom-gross)//d,(max_atom-y)//n)
    old=net(gross,in_rate)
    rev=net(y,out_rate)
    lo,hi=limit(old,y,n,d,lo,hi)
    lo,hi=limit(rev,s,d,n,lo,hi)
    if lo>hi:
        return dict(status="contradiction",ranges=[])
    assert pair(lo,n,d,gross,in_rate,out_rate)==(y,s)
    assert pair(hi,n,d,gross,in_rate,out_rate)==(y,s)
    b=net(small,in_rate)
    if b==0:
        return dict(status="dust",ranges=[(lo,hi,0,0)])
    first=pair(lo,n,d,small,in_rate,out_rate)[0]
    last=pair(hi,n,d,small,in_rate,out_rate)[0]
    assert 0<=last-first<=1 and last<=y
    regions=[]
    for target in range(first,last+1):
        u,v=limit(b,target,n,d,lo,hi)
        assert u<=v
        cc=net(target,out_rate)
        if cc==0:
            regions.append((u,v,target,0))
            continue
        reverse_low=pair(u,n,d,small,in_rate,out_rate)[1]
        reverse_high=pair(v,n,d,small,in_rate,out_rate)[1]
        assert 0<=reverse_high-reverse_low<=1 and reverse_high<=s
        for price in range(reverse_low,reverse_high+1):
            left,right=limit(cc,price,d,n,u,v)
            assert left<=right
            regions.append((left,right,target,price))
    current=lo
    for left,right,target,price in regions:
        assert current==left and right>=left
        for k in (left,right):
            assert pair(k,n,d,small,in_rate,out_rate)==(target,price)
        current=right+1
    assert current==hi+1 and 1<=len(regions)<=4
    status=("dust" if regions[-1][-1]==0 else "mixed_dust" if regions[0][-1]==0 else
            "unique" if len(regions)==1 else "unresolved")
    return dict(status=status,ranges=regions)


def brute(n,d,gross,small,rate1,rate2,cap):
    # Independent inverse-free enumeration. Debit equals gross less the
    # separately ceiled fee. Preserve the full gross in each input vault.
    def amount(a,r):
        return a-(a*r+R-1)//R
    def quote(x,y,g):
        i=amount(g,rate1)
        out,rem=divmod(y*i,x+i)
        assert 0<=rem<x+i
        c=amount(out,rate2)
        return out,(x*c)//(y+c)
    groups=defaultdict(dict)
    for k in range(1,cap//max(d,n)+1):
        x,y=k*d,k*n
        prev=quote(x,y,gross)
        if x+gross<=cap and y+prev[0]<=cap and min(prev)>0:
            groups[prev][k]=quote(x,y,small)
    checked=Counter()
    for (lot,sale),table in groups.items():
        result=identify(n,d,gross,lot,sale,small,rate1,rate2,cap)
        got={k:(a,b)for l,h,a,b in result["ranges"]for k in range(l,h+1)}
        assert got==table
        checked[result["status"]]+=1
    for lot,sale in ((1,1),(cap,cap),(max(1,cap//3),1),(cap-1,cap)):
        if (lot,sale) not in groups:
            result=identify(n,d,gross,lot,sale,small,rate1,rate2,cap)
            assert result["status"]=="contradiction"
            checked["contradiction"]+=1
    return checked


def run():
    total=Counter()
    for n,d in product(range(1,6),repeat=2):
        if gcd(n,d)!=1:
            continue
        for r1,r2 in ((0,0),(2000,5000),(120000,50000)):
            for a in range(2,13):
                for b in range(1,a+1):
                    total.update(brute(n,d,a,b,r1,r2,64))
    sharp=identify(1,1,20,16,13,18)
    assert sharp["ranges"]==[(80,83,14,11),(84,89,14,12),(90,97,15,12),(98,111,15,13)]
    # Equal observed amounts do not guarantee that both observations actually
    # came from the same state. Arithmetic can only test consistency.
    assert pair(5,1,1,10,0,0)==(3,1)
    assert 3*7//(7+3)==2
    assert identify(1,1,10,3,2,10)["ranges"]==[(6,6,3,2)]
    # Feeding a post-trade state into the unchanged-state proof is invalid.
    sequential=[]
    for k in (56,71,72,73,80):
        assert pair(k,1,1,10,0,0)==(8,7)
        b=k*9//(k+9)
        sequential.append((k+9)*b//k)
    assert sequential==[8,7,9,8,8]
    # Without the old reverse even identical old and new buys can permit >4 exits.
    assert [pair(k,1,60,119,0,0) for k in range(3,8)]==[(1,s)for s in (45,48,50,51,52)]
    assert identify(1,1,4,3,2,3)["ranges"]==[(12,U-4,2,1)]
    for bad in ((True,1,4,3,2,3),(1,1,4,3,2,5),(2,2,4,3,2,3),(1,1,4,3,0,3)):
        try:
            identify(*bad)
        except ValueError:
            continue
        raise AssertionError("invalid input accepted")
    # Same atom ratio and both observed prices, very different returns.
    n=1000
    large=identify(1,n,3*n,2,2*n-1,2*n+1)
    assert large["ranges"]==[(4*n-2,4*n+1,1,n-1),(4*n+2,(U-3*n)//n,2,2*n-1)]
    base=identify(1,1,750000,696376,649821,620000,2000,2000)
    assert base["ranges"][0][2:]==(582704,549577)
    assert base["ranges"][-1][2:]==(582704,549578)
    exact=identify(1,1,750000,696377,649823,620000,2000,2000)
    assert exact["ranges"]==[(10000158,10000363,582705,549579)]
    return dict(test_grid=dict(total),states_at_most_four=sharp,
                scaled_receipt_ambiguity=large,example_reference_amount=base,exact=exact)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
