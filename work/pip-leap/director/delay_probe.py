"""Blind paired-entry design challenge. Fixed numbers below are entirely synthetic."""
from dataclasses import dataclass,replace
from fractions import Fraction as F
from collections import Counter,defaultdict
from pathlib import Path
import json
D=F(499,500)
C=F(82,100)
ROOT=Path(__file__).resolve().parent

@dataclass(frozen=True)
class Pick:
    pair:str
    team:str
    yes:int
    turnover:int
    ask:F
    bid:F
    minimum:F|None=F(5)
    asof:int=-1000
    clear:bool=True
    ready:bool=True

@dataclass(frozen=True)
class Read:
    market:int
    observer:int
    receipt:int
    ask:F
    bid:F
    pair:str='XUSDT'
    team:str='majors'
    good:bool=True

def choose(rows):
    valid=[r for r in rows if r.ready and r.clear and 10<=r.yes<=12 and -120000<=r.asof<=0
           and 0<r.bid<r.ask and r.turnover>0]
    if len(set(r.pair for r in valid))!=len(valid):raise ValueError('unresolved duplicate ballot')
    return min(valid,key=lambda r:(-r.yes,-r.turnover,r.pair),default=None)

def first(chosen,reads,t):
    """Time relative to the frozen decision in integer milliseconds. One receipt wins."""
    eligible=defaultdict(set)
    for r in reads:
        if (r.pair,r.team)!=(chosen.pair,chosen.team):continue
        if not (r.good and t<=r.market<=t+90000 and r.market<=r.observer<=r.receipt<=t+120000):continue
        if r.receipt-r.market>120000 or not 0<r.bid<r.ask:continue
        eligible[r.receipt].add(r)
    if not eligible:return None
    bucket=eligible[min(eligible)]
    if len(bucket)!=1:raise ValueError('disputed first receipt')
    return next(iter(bucket))

def sign(x):
    return 'cash' if x==0 else 'gain' if x>0 else 'loss'

def compare(selected,reads):
    """Fractions before display. Net ratios share the original quote, exit and deduction."""
    a=first(selected,reads,60000)
    b=first(selected,reads,900000)
    a0=selected.ask
    r0=D*b.bid/a0-1 if b else None
    out=dict(original=r0,below_min=None if selected.minimum is None else C<selected.minimum,
             has_later_ask=a is not None,has_exit=b is not None,measured=False)
    if not (a and b):
        # Given any positive missing quotes and no extra quantitative restrictions.
        possible=(r0 is None or r0>0) and (a is None or a.ask>a0)
        out.update(lost_lower=0,lost_upper=int(possible))
        return out
    r1=D*b.bid/a.ask-1
    lost=(r0>0 and r1<=0)
    found=(r1>0 and r0<=0)
    assert lost==(a0<D*b.bid<=a.ask)
    assert found==(a.ask<D*b.bid<=a0)
    k=D*b.bid/(a0*a.ask)
    mid=k*((a.ask+a.bid)-(selected.ask+selected.bid))/2
    spread=k*((a.ask-a.bid)-(selected.ask-selected.bid))/2
    assert r0-r1==mid+spread
    assert (1+r0)/(1+r1)==a.ask/a0
    out.update(measured=True,delayed=r1,original_sign=sign(r0),delayed_sign=sign(r1),drag=r0-r1,
               lost_lower=int(lost),lost_upper=int(lost),found=int(found),mid_part=mid,spread_part=spread,
               entry_overshoot_ms=a.market-60000,exit_overshoot_ms=b.market-900000,
               elapsed_ms=b.market-a.market,receipt_lag_ms=a.receipt,market_lag_ms=a.market-selected.asof)
    return out

def summary(rows):
    n=len(rows)
    measured=[(s,m)for s,m in rows if m['measured']]
    g=defaultdict(list)
    for s,m in measured:g[s].append(m['drag'])
    def avg(series):
        xs=list(series)
        return sum(xs,F(0))/len(xs)if xs else None
    total=sum(m['lost_lower']for _,m in rows)
    return dict(selected=n,paired=len(measured),baseline_gain_pairs=sum(m['original']>0 for _,m in measured),
        distinct_assets=len(g),loss_of_gain=total,paired_drag=avg(m['drag']for _,m in measured),
        original_all_exit_bids=avg(m['original']for _,m in rows if m['original']is not None),
        original_paired=avg(m['original']for _,m in measured),delayed_paired=avg(m['delayed']for _,m in measured),
        equal_asset_drag=avg(avg(v)for v in g.values()),
        lost_any_unrestricted=[total,total+n-len(measured)],lost_with_partial_evidence=[total,sum(m['lost_upper']for _,m in rows)],
        drop_each_asset={s:avg(m['drag']for k,m in measured if k!=s)for s in g},
        drop_each_start=[avg(m['drag']for j,(_,m)in enumerate(measured)if i!=j)for i in range(len(measured))],
        switch_table=dict(Counter(m['original_sign']+' to '+m['delayed_sign']for _,m in measured)))
def run():
    s=Pick('XUSDT','majors',11,10000,F(100),F('99.98'))
    alt=replace(s,pair='AUSDT',yes=10,turnover=100000,minimum=F('.2'))
    assert choose([s,alt])==s
    assert choose([s,replace(alt,yes=11,turnover=s.turnover)]).pair=='AUSDT'
    assert choose([replace(s,clear=False),replace(alt,ready=False)])is None
    try:choose([s,s])
    except ValueError:pass
    else:raise AssertionError
    entry=Read(60000,60001,62000,F('100.4'),F('99.58'))
    exit0=Read(900000,904500,905000,F('100.42'),F('100.4'))
    for invalid in (dict(pair='XUSDC'),dict(team='other'),dict(market=59999),dict(good=False),
                    dict(observer=59999),dict(observer=62001),dict(receipt=180001),
                    dict(market=150001,observer=150001,receipt=170000),dict(bid=F('100.4'))):
        assert first(s,[replace(entry,**invalid)],60000)is None
    x=replace(entry,market=70000,observer=70000,receipt=71000,ask=F('100.02'))
    y=replace(entry,receipt=72000)
    assert first(s,[y,x,x],60000)==x
    assert first(s,[entry,entry,replace(x,ask=F('99.8'))],60000)==entry
    try:first(s,[entry,replace(entry,ask=F('99.9')),x],60000)
    except ValueError:pass
    else:raise AssertionError
    short=compare(replace(s,asof=-120000),[replace(entry,market=150000,observer=160000,receipt=180000),exit0])
    long=compare(s,[entry,replace(exit0,market=990000,observer=1010000,receipt=1020000)])
    assert (short['elapsed_ms'],short['market_lag_ms'],long['elapsed_ms'])==(750000,270000,930000)
    pure_spread=compare(s,[entry,exit0])
    pure_mid=compare(s,[replace(entry,bid=F('100.38')),exit0])
    assert pure_spread['mid_part']==pure_mid['spread_part']==0
    assert pure_spread['drag']==pure_mid['drag']==F('.003992')
    assert pure_spread['below_min']and pure_spread['lost_lower']
    zero=compare(replace(s,ask=F('99.7'),bid=F('99.6')),
                 [replace(entry,ask=F('99.8')),replace(exit0,bid=F('100'))])
    assert zero['delayed_sign']=='cash' and zero['lost_upper']==1
    good=compare(s,[replace(entry,ask=F('99.2'),bid=F('99.18')),exit0])
    miss_exit=compare(s,[replace(entry,ask=F('99.2'),bid=F('99.18'))])
    miss_entry=compare(s,[replace(exit0,bid=F('94'))])
    empty=compare(s,[])
    assert summary([])['paired_drag']is None
    mixed=summary([('X',pure_spread)]*6+[('Y',good),('X',miss_entry),('Y',miss_exit),('Z',empty)])
    assert mixed['lost_any_unrestricted']==[6,9] and mixed['lost_with_partial_evidence']==[6,7]
    assert mixed['paired_drag']>0>mixed['equal_asset_drag']
    assert min(mixed['drop_each_start'])>0>mixed['drop_each_asset']['X']
    assert mixed['original_all_exit_bids']<0<mixed['original_paired']
    one=summary([('X',pure_spread)])
    assert one['drop_each_start']==[None]and one['drop_each_asset']=={'X':None}
    def clean(x):
        if isinstance(x,F):return float(x)
        if isinstance(x,dict):return {k:clean(v)for k,v in x.items()}
        if isinstance(x,list):return list(map(clean,x))
        return x
    out=clean(dict(scope='Synthetic design challenges only. Units are ratios. No real observations.',
                   same_midpoint=pure_spread,same_spread=pure_mid,cash_tie=zero,
                   shortest=short,longest=long,concentration=mixed))
    dest=ROOT/'delay-probe.json'
    data=(json.dumps(out,indent=2)+'\n').encode()
    if dest.exists():assert dest.read_bytes()==data
    else:
        with dest.open('xb') as fp:fp.write(data)
    print(out['concentration'])
if __name__=='__main__':run()
