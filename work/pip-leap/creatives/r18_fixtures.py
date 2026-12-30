"""Only synthetic fixtures. Integer hourly clocks, exact ratios, no market input or evaluator imports."""
from fractions import Fraction as F
from itertools import product
from collections import Counter
S='BNB BTC ETH TAO XRP ZEC'.split()
checks=Counter()
def verify(k,a,b):
    if a!=b:raise AssertionError((k,a,b))
    checks[k]+=1
def history(ends,starts=(100,)*6,t=0):
    return {a:[((t+i)*60,60,y if i==-1 else x,1) for i in range(-8,1)] for a,x,y in zip(S,starts,ends)}
def pick(d,t=0):
    ratios={}
    for a in S:
        c={}
        for stamp,length,v,n in d.get(a,[]):
            if not (t-7)*60<=stamp<60*t:continue
            if stamp%60 or stamp in c or length!=60 or v<=0 or n<=0:return None
            c[stamp]=v
        if len(c)!=7:return None
        ratios[a]=F(c[60*(t-1)],c[60*(t-7)])
    k=max(S,key=ratios.get)
    leader=k if ratios[k]*100>=102 else None
    b=sum(r*100>=101 for r in ratios.values())
    return leader,b,None if b>=5 else leader
def sell(o,l,t=0):
    p=o.get(t+1)
    if not p:return 'missing_entry',t+1,None
    for j in range(t+1,t+7):
        if not l.get(j):return 'unknown_stop',j,None
        if 20*l[j]<=17*p:return 'stop',j,l[j]
    if not o.get(t+7):return 'unknown_exit',t+7,None
    return 'time',t+7,o[t+7]
def ranks():
    counts=Counter()
    for x in product(range(3),repeat=6):
        k=S[x.index(2)] if 2 in x else None
        b=6-x.count(0)
        got=pick(history([100+n for n in x]))
        verify('labels',got,(k,b,k if b<=4 else None))
        name='below' if not got[0] else 'admit' if got[2] else 'veto'
        counts[name]+=1
        if x.count(max(x))>1:counts[name+'_tie']+=1
    verify('totals',dict(counts),dict(below=64,admit=416,veto=249,below_tie=58,admit_tie=260,veto_tie=213))
    print('Classification',dict(counts))
    for x,k in [(10199,None),(10200,'BNB'),(10201,'BNB')]:
        verify('threshold',pick(history([x,10100,10050,10000,9950,9900],[10000]*6)),(k,2,k))
    for x,y,b in [(100999,100999,4),(101000,100999,5),(101000,101000,6)]:
        verify('breadth',pick(history([102000,101000,101000,101000,x,y],[100000]*6)),('BNB',b,'BNB' if b==4 else None))
    for q,r,b,c in [(306,101,5,None),(306,100,4,'BNB'),(307,101,5,None),(307,100,4,'BTC')]:
        verify('tie_veto',pick(history([102,q,204,101,r,100],[100,300,200,100,100,100])),('BNB' if q==306 else 'BTC',b,c))
    for v,a in [(3117,'TAO'),(3120,'ETH'),(3121,'ETH')]:
        verify('units',pick(history([618,90900,v,260,198,99],[600,90000,3000,250,200,100])),(a,4,a))
    for x,y,a in [(1,0,'BNB'),(-1,0,'BTC'),(0,1,'BTC'),(0,-1,'BNB'),(-1,-1,None),(0,0,'BNB')]:
        u=10**18
        verify('large_tick',pick(history([102*u//100+x,102*u//100+y]+[u]*4,[u]*6)),(a,2,a))
    for x,b in [(10198,None),(10199,'BNB')]:
        verify('odd_price',pick(history([x,10099,10098,9999,9999,9999],[9999]*6)),(b,2,b))
    d=history([104,103,100,100,100,100])
    d['BNB']=[(60*j,60,v,1) for j,v in enumerate([104,100,103,100,100,100,100,104,101],-8)]
    d['BTC']=[(60*j,60,v,1) for j,v in enumerate([102,100,100,100,100,100,100,103,104],-8)]
    verify('index',pick(d),('BNB',2,'BNB'))
    for extreme in [1,10**18]:
        for a in S:d[a][-1]=(0,60,extreme,1)
        verify('future',pick(d),('BNB',2,'BNB'))
def defects():
    for a in S:
        for j in range(-8,1):
            d=history([102,101,101,101,100,100])
            del d[a][j+8]
            bad=-7<=j<0
            verify('required' if bad else 'outside',pick(d),None if bad else ('BNB',4,'BNB'))
        for j in range(-7,0):
            for tag in ['duplicate','unaligned','inactive','zero','duration']:
                d=history([102,101,101,101,100,100])
                if tag=='duplicate':d[a].append(d[a][j+8])
                else:d[a][j+8]=(j*60+5*int(tag=='unaligned'),59 if tag=='duration' else 60,0 if tag=='zero' else 100,0 if tag=='inactive' else 1)
                verify(tag,pick(d),None)
    for b in (1,4):
        d=history([102]+[101]*(b-1)+[100]*(6-b))
        d['SOL']=[(j*60,60,250 if j==-1 else 100,1) for j in range(-7,0)]
        verify('extra',pick(d),('BNB',b,'BNB'))
        del d['ZEC']
        verify('substitute',pick(d),None)
def exits():
    for seq in product([84,85,86],repeat=6):
        l=dict(enumerate(seq,1))
        l.update({0:20,7:20})
        j=next((i for i,v in enumerate(seq,1) if v!=86),7)
        verify('lows',sell({1:100,7:105},l),('time',7,105) if j==7 else ('stop',j,seq[j-1]))
    for p in [10000,10001,10003,10007]:
        h=17*p//20
        for v in (h-1,h,h+1):
            verify('stop_tick',sell({1:p,7:p},dict.fromkeys(range(1,7),v)),('stop',1,v) if v<=h else ('time',7,p))
    for v,j,p in [(68,3,68),(69,4,64)]:
        verify('first_breach',sell({1:80,7:100},dict(enumerate([79,75,v,64,50,60],1))),('stop',j,p))
    for j in range(1,7):
        lows=dict.fromkeys(range(1,7),99)
        del lows[j]
        verify('missing_low',sell({1:100,7:100},lows),('unknown_stop',j,None))
    verify('missing_buy',sell({2:100,7:100},{}),('missing_entry',1,None))
    verify('missing_sale',sell({1:100},dict.fromkeys(range(1,7),99)),('unknown_exit',7,None))
    verify('post_stop',sell({1:100},{1:95,2:90,3:84}),('stop',3,84))
    for x in [100,110]:verify('sale_open',sell({1:100,7:x},dict.fromkeys(range(1,7),99)),('time',7,x))
def clocks():
    totals=[]
    for reverse in (False,True):
        end=-999
        n=k=0
        for i in range(546):
            t=24*i
            d=history([[101,101,101,101,101,101],[102,101,101,101,101,100],[102,101,101,101,100,100]][i%3],t=t)
            if reverse:d=dict(reversed(list(d.items())))
            a,b,c=pick(d,t)
            verify('selection',(a,b,c),[(None,6,None),('BNB',5,None),('BNB',4,'BNB')][i%3])
            verify('disjoint',t-7>end,True)
            end=t+7
            verify('timing',sell({t+1:100,t+7:101},dict.fromkeys(range(t+1,t+7),90),t),('time',t+7,101))
            n+=int(bool(a))
            k+=int(bool(c))
        verify('clock_totals',(n,k,end),(364,182,13087))
        totals.append((n,k))
    verify('grid_pair',totals[0],totals[1])
if __name__=='__main__':
    ranks()
    defects()
    exits()
    clocks()
    print('PASS',sum(checks.values()),dict(checks))
