"""Offline fixed-entry research. No network imports, wallet or signing path."""
from fractions import Fraction as Q
from collections import Counter
from statistics import mean,median
from math import isfinite
BASE=Q(6129,100000) # micro-dollar per lamport
FEE=50000*BASE
G=Q("0.9680325452380952")
PERIOD=300
NAMES=('chart','reversal','time_machine','breadth','seed')
METHODS=('original','longer','mark','staged')
def require(ok,why='invalid'):
    if not ok:raise ValueError(why)
def ratio(x):
    require(type(x)in (int,float) and isfinite(x)and 0<x<=1e26,'price')
    return Q(str(x))
def prices(series,start,bars):
    require(type(start)is int and start%PERIOD==0 and bars in(3,12))
    output=[]
    for t in range(start,start+bars*PERIOD,PERIOD):
        if t not in series:return None
        a,h,l,c,v=map(ratio,series[t])
        require(l<=min(a,c)<=max(a,c)<=h,'inverted')
        output.append((a,h,l,c))
    return output
def funds(x):
    v=x['amount_in'];d=x['locked']
    require(type(v)is int and 420000<=v<=820000,'amount')
    require(type(d)is int and d in (0,767350,1521825),'storage')
    cost=v+FEE+d*BASE
    require(cost<=820000,'limit')
    return v,cost
def micros(q):
    # Network fees have at most five decimal places in micro-dollars.
    require(type(q) in (Q,int)and int(q*100000)==q*100000,'precision')
    return int(q*100000)
def simulate(x,method,market,stress=False):
    require(method in METHODS and type(stress)is bool)
    bars=3 if method=='original'else 12
    require(len(market)>=bars,'incomplete')
    principal,cost=funds(x)
    initial=market[0][0]
    k=G*(Q(99,100) if stress else 1)
    unit=principal/initial
    kept=4;stage=0;pending=False;rechecks=0;rejected=0;records=[]
    peak=initial
    def raw(price,shares):
        return int(price*unit*k*shares/4)
    def sell(cause,p,shares,t,part):
        nonlocal kept
        require(0<shares<=kept,'oversell')
        records.append(dict(action=cause,shares=shares,bar=t,where=part,usd=raw(p,shares)))
        kept-=shares
    def stop(price):
        if method in ('original','longer'):
            hard=100*(raw(price,4)-FEE)<=85*cost
        else:hard=100*price*unit<=85*cost
        return 'hard'if hard else 'trail'if stage and price*10<=9*peak else None
    for j,(a,h,l,c)in enumerate(market[:bars]):
        if pending:
            limit=6+stage
            pending=False
            rechecks+=1
            halt=stop(a)
            if halt:
                sell(halt,a,kept,j,'open')
                break
            q=kept//2
            if 5*unit*a>=limit*cost and 20*(raw(a,q)-FEE)>=q*limit*cost:
                stage+=1
                sell('first'if stage==1 else'second',a,q,j,'open')
                peak=max(peak,a)
            else:rejected+=1
        halt=stop(l)
        if halt:
            sell(halt,l,kept,j,'low')
            break
        if j+1==bars:
            sell('time',c,kept,j,'close')
            break
        peak=max(peak,c)
        if method=='staged'and stage<2 and 5*c*unit>=(6+stage)*cost:
            pending=True
    require(kept==0 and 1<=len(records)<=3,'incomplete sales')
    cash=sum(s['usd']for s in records)
    net=micros(cash-cost-FEE*len(records))
    return dict(net=net,why=records[-1]['action'],tiers=stage,checks=rechecks,rejected=rejected,sales=records)
def compare_one(x,market,stress=False):
    principal,cost=funds(x)
    require(len(market)==12)
    outs={m:simulate(x,m,market,stress)for m in METHODS}
    ceiling=int(principal*G*(Q(99,100)if stress else 1)*max(b[1]for b in market)/market[0][0])
    for v in outs.values():require(v['net']<=micros(ceiling-cost-FEE),'impossible outcome')
    return dict(results=outs,ideal=micros(ceiling-cost-FEE),ideal_without_storage=micros(ceiling-principal-2*FEE))
def dollars(q):
    return float(q/10**11)if q is not None else None
def sample(z):
    return dict(n=len(z),wins=sum(v>0 for v in z),ties=sum(v==0 for v in z),
        mean=dollars(mean(z))if z else None,median=dollars(median(z))if z else None,
        excluding_best=dollars(Q(sum(z)-max(z),len(z)-1))if len(z)>=2 else None)
def describe(rows,stress):
    q=[r['stress'if stress else'standard']for r in rows]
    methods={}
    for key in METHODS:
        a=[r['results'][key]for r in q]
        methods[key]=dict(**sample([v['net']for v in a]),
          ends=dict(Counter(v['why']for v in a)),first=sum(v['tiers']>=1 for v in a),
          second=sum(v['tiers']>=2 for v in a),requested=sum(v['checks']for v in a),
          refused=sum(v['rejected']for v in a),sales=sum(len(v['sales'])for v in a))
    for key,first,last in [('wait','original','longer'),('basis','longer','mark'),
                            ('part','mark','staged'),('total','original','staged')]:
        methods[key]=sample([r['results'][last]['net']-r['results'][first]['net']for r in q])
    for key in ('ideal','ideal_without_storage'):methods[key]=sample([r[key]for r in q])
    return methods
