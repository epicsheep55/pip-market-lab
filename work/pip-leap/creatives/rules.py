"""Fixed causal signal definitions. Every i and j is a completed bar index."""
from tape import *
from functools import lru_cache
from statistics import stdev, correlation
from math import log, sqrt, fsum

RULES=['Daily leader','Cost-ranked leader','Historical neighbors','BTC gate','Dip reclaim',
       'Range compression','Volume breakout','Breadth jump','EMA recross','Laggard',
       'Risk-adjusted momentum','Wick reclaim','SMA crossover','Autocorrelation','Defensive peak']
HURDLE=(S+F)/(S*G)-1
def ranks(i,h):
    return sorted(NAMES,key=lambda a:-ret(a,i,h))
def buildema(a,n):
    out=[c(a,0)]
    for i in range(1,N):
        out.append(out[-1]+2/(n+1)*(c(a,i)-out[-1]))
    return out
EMA={(a,h):buildema(a,h) for a in NAMES for h in (20,48,50)}
def ema(a,i,h):return EMA[a,h][i]
def avgup(a,i):return c(a,i)>sma(a,i,24)
def breadth(i):return sum(avgup(a,i) for a in NAMES)
def risk(a,i):
    vals=[log(c(a,t)/c(a,t-1)) for t in range(i-23,i+1)]
    norm=sqrt(fsum(x*x for x in vals))
    return fsum(vals)/norm if norm else 0.
@lru_cache(maxsize=None)
def width(a,i):
    return (priorhi(a,i+1,24)-priorlo(a,i+1,24))/c(a,i)
@lru_cache(maxsize=None)
def state(a,i):return ret(a,i,1),ret(a,i,6),ret(a,i,24)
@lru_cache(maxsize=None)
def analog(a,i):
    # Only outcomes known by the close i. Earliest historical state must have a full 24h lookback.
    if i<2184:return None
    x,y,z=state(a,i)
    def distance(j):
        xx,yy,zz=state(a,j)
        return (xx-x)**2+(yy-y)**2+(zz-z)**2
    pool=sorted(range(i-2160,i-6),key=distance)
    used=set()
    rows=[]
    for j in pool:
        if j in used:continue
        assert j+7<=i and j>=24
        rows.append(op(a,j+7)/op(a,j+1)-1)
        used.update(range(j-5,j+6))
        if len(rows)==20:
            return median(rows)
    return None
def wick(a,i):
    b=A[a][i]
    floor=priorlo(a,i,24)
    return b.l<floor<b.c and b.h>b.l and min(b.o,b.c)-b.l>=.60*(b.h-b.l)
@lru_cache(maxsize=None)
def select(v,i,hurdle=HURDLE):
    assert START<=i<LAST
    if v in (1,4):return pick14(v,i)
    if v==2:
        rank=ranks(i,24)
        if ret(rank[0],i,24)>0 and ret(rank[0],i,24)-ret(rank[3],i,24)>3*hurdle:return rank[0]
    if v==3:
        if i<2184:return
        values={a:analog(a,i) for a in NAMES}
        if None in values.values():return
        a=max(values,key=values.get)
        if values[a]>hurdle:return a
    if v==5:
        ok=[a for a in NAMES if c(a,i-1)<=.97*c(a,i-7) and c(a,i)>A[a][i-1].h]
        if ok:return min(ok,key=lambda a:ret(a,i-1,6))
    if v==6:
        for a in NAMES:
            if c(a,i)<=priorhi(a,i,24):continue
            past=sorted(width(a,t) for t in range(i-169,i-1))
            if width(a,i-1)<.6*past[33]+.4*past[34]:return a
    if v==7:
        scores={}
        for a in NAMES:
            if c(a,i)<=priorhi(a,i,12):continue
            md=median(b.q for b in A[a][i-24:i])
            if md>0 and A[a][i].q>2*md:scores[a]=A[a][i].q/md
        if scores:return max(scores,key=scores.get)
    if v==8:
        if breadth(i-1)<=2 and breadth(i)>=5:
            cross=[a for a in NAMES if avgup(a,i) and not avgup(a,i-1)]
            assert len(cross)>=3
            return max(cross,key=lambda a:ret(a,i,3))
    if v==9:
        for a in NAMES:
            if (c(a,i)>ema(a,i,20)>ema(a,i,50)>ema(a,i-6,50)
                and c(a,i-1)<=ema(a,i-1,20)):return a
    if v==10:
        rr={a:ret(a,i,6) for a in NAMES}
        m=median(rr.values())
        a=min(rr,key=rr.get)
        if sum(x>0 for x in rr.values())>=5 and m>=.01 and m-rr[a]>=.02 and ret(a,i,1)>0:return a
    if v==11:
        scores={a:risk(a,i) for a in NAMES}
        a=max(scores,key=scores.get)
        if scores[a]>1.5 and c(a,i)>sma(a,i,72):return a
    if v==12:
        for a in NAMES:
            if wick(a,i):return a
    if v==13:
        for a in NAMES:
            if sma(a,i,12)>sma(a,i,48) and sma(a,i-1,12)<=sma(a,i-1,48):return a
    if v==14:
        vals={}
        for a in NAMES:
            rs=[log(c(a,t)/c(a,t-1)) for t in range(i-71,i+1)]
            if rs[-1]<=stdev(rs):continue
            try:rho=correlation(rs[:-1],rs[1:])
            except ValueError:continue
            if rho>.2:vals[a]=rho
        if vals:return max(vals,key=vals.get)
    if v==15:
        vals={}
        for a in NAMES:
            if c(a,i)<=priorhi(a,i,3) or ema(a,i,48)<=ema(a,i-1,48):continue
            dd=1-c(a,i)/max(b.c for b in A[a][i-168:i])
            if .02<=dd<=.05:vals[a]=dd
        if vals:return min(vals,key=vals.get)

def should_exit(v,a,i,e,j):
    # i signal, e actual entry-open index, j completed bar. No order before open j+1.
    held=j-e+1
    if v in (1,4):return exit14(v,a,i,j)
    if v==2:return held>=12 or a not in ranks(j,24)[:2]
    if v==3:return held>=6
    if v==5:return held>=8 or c(a,j)<=.98*op(a,e) or c(a,j)>=1.03*op(a,e)
    if v==6:return held>=24 or c(a,j)<priorlo(a,j,12)
    if v==7:return held>=6 or c(a,j)<priorhi(a,i,12)
    if v==8:return held>=6 or breadth(j)<=3 or not avgup(a,j)
    if v==9:return held>=24 or c(a,j)<ema(a,j,20)
    if v==10:
        r=c(a,j)/op(a,e)
        return held>=6 or r<=.99 or r-median(c(z,j)/op(z,e) for z in NAMES)>=.01
    if v==11:return held>=24 or risk(a,j)<.5
    if v==12:return held>=6 or c(a,j)<A[a][i].l
    if v==13:return sma(a,j,12)<sma(a,j,48) and sma(a,j-1,12)>=sma(a,j-1,48)
    if v==14:return held>=3
    if v==15:return held>=24 or c(a,j)<ema(a,j,48) or c(a,j)<=.93*max(b.c for b in A[a][i-168:i])

def stream(v,start=START,end=LAST,hurdle=HURDLE):
    i=start
    while i<end-1:
        a=select(v,i,hurdle)
        if not a:
            i+=1
            continue
        e=i+1
        j=e
        while j<end-1 and not should_exit(v,a,i,e,j):j+=1
        forced=j==end-1 and not should_exit(v,a,i,e,j)
        yield a,i,e,j+1,forced
        i=j+1+(23 if v==1 else 0)
if __name__=='__main__':
    for v,name in enumerate(RULES,1):
        xs=list(stream(v))
        ratios=[op(a,x)/op(a,e) for a,i,e,x,f in xs]
        net=[S*(G*r-1)-F for r in ratios]
        low=[S*(.998*r-1) for r in ratios]
        print(v,name,len(xs),sum(f for *_,f in xs),*(round(z,5) for z in (sum(low),sum(net),sum(net)-max(net,default=0))),flush=True)
