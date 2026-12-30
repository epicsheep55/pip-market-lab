"""Bound medians and identify top-six names by pair counts using exact rationals."""
from fractions import Fraction as Q
from functools import lru_cache
from heapq import nlargest, nsmallest
from typing import NamedTuple
from archive import D,U,check

class Leaders(NamedTuple):
    bounds:dict
    conservative:tuple
    midpoint:tuple
    certified:bool
    returns:dict

def median28(a):
    check(len(a)==28,'history length')
    return (nsmallest(14,a)[-1]+nlargest(14,a)[-1])/2

def rectangle(obs):
    lo = [x.volume*x.low for x in obs]
    hi = [x.volume*x.high for x in obs]
    return median28(lo),median28(hi),median28([(l+h)/2 for l,h in zip(lo,hi,strict=True)])

def group(rectangles):
    # Count OTHER names that could tie or beat this one given only box intervals.
    safe = {c for c,(lo,_,_) in rectangles.items() if
            sum(other!=c and upper >= lo for other,(_,upper,_) in rectangles.items()) <= 5}
    check(len(safe)<=6,'inconsistent certification')
    guaranteed = len(safe)==6
    base = tuple(nsmallest(6,rectangles,key=lambda c:(-rectangles[c][0],c)))
    alternate = tuple(nsmallest(6,rectangles,key=lambda c:(-rectangles[c][2],c)))
    if guaranteed:
        check(safe==set(base)==set(alternate),'incoherent top six')
    return base, alternate, guaranteed

def signals(panel,asset_list=U):
    @lru_cache(maxsize=None)
    def records(d,c):
        dates = [d-k*D for k in range(2,30)]
        rect = rectangle([panel[day][c] for day in dates])
        ratio = panel[dates[0]][c].close/panel[dates[7]][c].close
        return rect,ratio
    @lru_cache(maxsize=None)
    def nominate(d,ignore=''):
        check(d.weekday()==0,'not Monday')
        bound = {c:records(d,c)[0] for c in asset_list if c!=ignore}
        ratio = {c:records(d,c)[1] for c in bound}
        return Leaders(bound,*group(bound),ratio)
    return nominate

def select(f,rule):
    if rule not in ('all','mid') and not f.certified:
        return None
    if rule in ('matched','all'):
        eligible = f.returns
    elif rule=='mid':
        eligible = f.midpoint
    else:
        eligible = f.conservative
    return tuple(nsmallest(3,(n for n in eligible if f.returns[n]>1),key=lambda c:(-f.returns[c],c)))
