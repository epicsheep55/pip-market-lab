"""Discrete probabilities for a synthetic search. No random-number generator or observations."""
from decimal import Decimal as D
from math import comb
from itertools import accumulate

def require(cond, reason):
    if not cond:
        raise ValueError(reason)

def binom(n, a, b):
    """Integer masses, common denominator, support 0 through n."""
    require(all(type(t) is int for t in (n,a,b)) and n > 0 and 0<=a<=b and b>0, 'binomial inputs')
    p=[comb(n,i) * a**i * (b-a)**(n-i) for i in range(n+1)]
    q=b**n
    require(sum(p)==q,'binomial normalization')
    return p,q

def normalized(mass):
    p,q=mass
    require(q>0 and min(p)>=0 and sum(p)==q,'probability')
    return [D(x)/q for x in p]

def best(mass, names):
    """Law of largest win count among independent, exchangeable candidates."""
    p,q=mass
    require(type(names) is int and names>0,'name count')
    require(q>0 and min(p)>=0 and sum(p)==q,'probability')
    edges=[D(0)]+[(D(s)/q)**names for s in accumulate(p)]
    result=[y-x for x,y in zip(edges,edges[1:])]
    require(min(result)>=0 and edges[-1]==1,'order statistic')
    return result

def product_weighted(items):
    return sum((p*D(x) for x,p in items),D(0))
