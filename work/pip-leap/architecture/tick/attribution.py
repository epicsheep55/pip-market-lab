"""An additive explanation of a difference in two hypothetical sale returns."""
from fractions import Fraction as F
from collections import defaultdict
def num(x):return F(str(x))
def ensure(cond):
    if not cond:raise ValueError('invalid spread comparison')
def explain(a0,b0,a1,b1,exit_bid):
    a0,b0,a1,b1,exit_bid=map(num,(a0,b0,a1,b1,exit_bid))
    ensure(a0>b0>0 and a1>b1>0 and exit_bid>0)
    k=100*F(998,1000)*exit_bid
    drift=(a0+b0-a1-b1)*k/(2*a1*a0)
    spread=(a0-b0-a1+b1)*k/(2*a1*a0)
    change=k/a1-k/a0
    ensure(drift+spread==change)
    return drift,spread,change
def mean(vals):return float(sum(vals)/len(vals)) if vals else None
def describe(data):
    parts={};by_asset=defaultdict(list);dy=[];ds=[]
    excluded=0;couldlose=0;couldgain=0
    for r in data['rows']:
        slot=str(r['slot'])
        sale=r['sale'];delay=r['delay'];a0=num(r['ask'])
        p0=r['original'];p1=r['delayed']
        a1=None if delay['value'] is None else num(delay['value'])
        if p1 is None:
            excluded+=1
            if sale['value'] is None:
                couldlose+=int(a1 is None or a1>a0)
                couldgain+=int(a1 is None or a1<a0)
            else:
                couldlose+=int(p0['sign']=='positive')
                couldgain+=int(p0['sign']!='positive')
            continue
        obs=[v for v in data['marks'][slot] if v[0]==delay['receipt'] and v[1]==delay['at']]
        ensure(len(obs)==1 and a1==num(obs[0][-1]))
        x,y,z=explain(a0,r['bid'],a1,obs[0][-2],sale['value'])
        ensure(float(z)==r['difference'])
        dy.append(x);ds.append(y)
        by_asset[r['base']].append(z)
        parts[slot]=dict(mid=float(x),spread=float(y),change=float(z),later_bid=obs[0][-2])
    res=data['results']['all'];m=res['matrix']
    lost=m['positive_to_negative']+m['positive_to_zero']
    gained=m['negative_to_positive']+m['zero_to_positive']
    ensure(excluded+len(parts)==res['picks'] and len(parts)==res['matched'])
    return dict(attribution=parts,mean_mid=mean(dy),mean_spread=mean(ds),
                equal_asset_mean=mean([sum(g)/len(g) for g in by_asset.values()]),
                lost=[lost,lost+couldlose],gained=[gained,gained+couldgain],
                observations=len(parts),incomplete=excluded)
