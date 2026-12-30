"""Synthetic-only subsetting checks with independent exhaustive enumeration."""
from collections import Counter
from itertools import combinations,combinations_with_replacement,accumulate
from math import floor


def best(values,minimum):
    """Unfunded arithmetic on known completed net amounts, in integer microdollars."""
    if type(minimum) is not int or minimum<1 or any(type(x) is not int for x in values):
        raise ValueError('counts and net units must be integers')
    ranked=sorted(values,reverse=True)
    totals=list(accumulate(ranked))
    n=len(values)
    profitable=max((k for k,s in enumerate(totals,1) if s>0),default=0)
    biggest=max([0,*ranked])
    k=max(minimum,sum(x>0 for x in ranked))
    robust=max((j for j,s in enumerate(totals,1) if s>biggest),default=0)
    enough=k<=n
    return dict(n=n,ordinary_profit_count=profitable,
                drop_losses=n-profitable if profitable else None,
                max_at_least_min=profitable if profitable>=minimum else None,
                min_deletions_at_least_min=n-profitable if profitable>=minimum else None,
                robust_count=robust,profit_after_best=totals[k-1]-biggest if enough else None,
                amount=totals[k-1] if enough else None,chosen_count=k if enough else None,
                exact_min=totals[minimum-1] if enough else None)


def enumerate_subsets(values):
    """Enumerate nonempty subsets by original indices, including tied duplicate values."""
    n=len(values)
    sums={}
    resilient={}
    deletions={}
    losses=sum(x<0 for x in values)
    positive=set()
    robust=set()
    tested=0
    for k in range(1,n+1):
        for indexes in combinations(range(n),k):
            chosen=tuple(values[i] for i in indexes)
            total=sum(chosen)
            less=total-max(0,max(chosen))
            sums[k]=max(sums.get(k,total),total)
            resilient[k]=max(resilient.get(k,less),less)
            if total>0:
                positive.add(k)
                lost=losses-sum(x<0 for x in chosen)
                deletions[k]=min(deletions.get(k,losses),lost)
            if less>0:
                robust.add(k)
            tested+=1
    assert tested==2**n-1
    for minimum in range(1,n+2):
        valid=range(minimum,n+1)
        greatest=max((sums[k] for k in valid),default=None)
        count=max(positive,default=0)
        candidates=positive.intersection(valid)
        result=dict(n=n,ordinary_profit_count=count,
                    drop_losses=min(deletions.values(),default=None),
                    max_at_least_min=max(candidates,default=None),
                    min_deletions_at_least_min=min((deletions[k] for k in candidates),default=None),
                    robust_count=max(robust,default=0),
                    profit_after_best=max((resilient[k] for k in valid),default=None),
                    amount=greatest,
                    chosen_count=min((k for k in valid if sums[k]==greatest),default=None),
                    exact_min=sums.get(minimum))
        assert best(values,minimum)==result
        assert best(values[::-1],minimum)==result
    return tested


def exhaustive():
    support=(-5,-2,-1,0,1,2,5)
    totals=Counter()
    for length in range(8):
        for amounts in combinations_with_replacement(support,length):
            totals['inventories']+=1
            totals['subsets']+=enumerate_subsets(amounts)
            totals['thresholds']+=length+1
    return dict(totals)


def round_one(p,rate,stress):
    bps,fee=(50,6200) if stress else (20,3100)
    return floor(p*((10000-bps)/10000)**2*rate)-p-2*fee
