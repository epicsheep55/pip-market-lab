"""Input is a trailing 168h block and the previous UTC day's broad sentiment score."""
from math import sqrt
from statistics import fmean
from tape import ok
LABELS=(
'Momentum','Buy a dip','Breakout','Taker flow','Established assets','Unusual activity',
'Technical trend','Market sentiment','Mean reversion','Long hold','Adaptive mix','Quiet to active')
HOLD=(24,12,24,12,48,12,24,24,12,96,24,24)
def row(hist):
    ok(len(hist)==168)
    cl=[q[3]for q in hist]
    if min(cl)<=0:return None
    last=cl[-1];full=hist[-24:];old=hist[-48:-24]
    high=max(x[1]for x in hist[-25:-1])
    vol=sum(x[4]for x in hist[-6:])
    base=sum(x[4]for x in hist[-30:-6])
    if min(vol,base)<=0:return None
    flow=sum(x[6]for x in hist[-6:])/vol
    ret=lambda k:last/cl[-1-k]-1
    noise=fmean(abs(x[3]/x[0]-1)for x in old)
    moves=[cl[a]-cl[a-1]for a in range(-14,0)]
    gross=sum(abs(t)for t in moves)
    rsi=sum(max(t,0)for t in moves)/gross if gross else .5
    ma=fmean(cl[-24:]);sig=sqrt(fmean((x-ma)**2 for x in cl[-24:]))
    return (ret(1),ret(6),ret(24),ret(72),last/cl[0]-1,last/high-1,
            vol*4/base,flow,noise,rsi,last/ma-1,(last-ma)/sig if sig>0 else 0.,
            fmean(cl[-8:])/ma-1,fmean(cl[-9:-1])/fmean(cl[-25:-1])-1,
            sum(x[4]for x in full))
def score(a,v,major,breadth,mood):
    r1,r6,r24,r72,week,hh,vr,flow,noise,rsi,dist,z,ma,earlier,dollars=v
    if a==1 and r24>0 and r6>0:return r24
    if a==2 and week>0 and r6<-.015 and r1>0:return -r6
    if a==3 and hh>0 and vr>1.25:return hh
    if a==4 and flow>.54 and vr>=1.2 and r6>0:return flow
    if a==5 and major and week>0 and r24>=0:return week
    if a==6 and vr>=2.0 and .005<r6<.10:return vr
    if a==7 and 0.5<rsi<.8 and ma>0>=earlier:return ma
    if a==8 and mood is not None and mood<=35 and r1>0 and r24<0:return -r24
    if a==9 and z<=-1.75 and rsi<.40:return -z
    if a==10 and week>0 and r72>0:return week+.5*r72
    if a==11:
        if breadth>=.6 and r24>0 and r6>0:return r24
        if breadth<=.4 and z<-1.75 and rsi<.4:return -z
    if a==12 and noise<.004 and vr>1.5 and hh>0 and flow>.5:return hh/(.0001+noise)
    return None
def pick(a,vs,syms,mood):
    ok(1<=a<=12 and len(syms)==len(vs))
    n=sum(v is not None for v in vs)
    if n<4:return None
    breadth=sum(bool(v and v[2]>0) for v in vs)/n
    ranks=[]
    for j,v in enumerate(vs):
        if v is None:continue
        s=score(a,v,syms[j][:-4]in {'BNB','BTC','ETH','SOL'},breadth,mood)
        if s is not None:ranks.append((-s,j))
    return min(ranks)[1]if ranks else None
