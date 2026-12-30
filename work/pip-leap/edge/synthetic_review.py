"""Independent streaming test of the delayed holding-window oracle on simulated bars."""
from random import Random
from decimal import Decimal as D,localcontext
from oracle import ASSETS, HOURS, evaluate, CAPITAL

def stream(bars,rule,fee,delay,first,mode):
    n=len(bars['BTC'])
    duration=HOURS[rule]
    cash=CAPITAL
    history=[]
    schedule={}
    exits=[]
    live=None
    def sale(live,price):
        ratio=D(price)/D(live['price'])
        proceeds=ratio*live['size']
        if fee=='stress':return int(proceeds*D('0.9680325452380952'))-6129
        return int(D(price)*live['size']*(10000-fee)/(D(live['price'])*(10000+fee)))
    for i in range(first-1,n):
        active=first<=i
        if active:
            if live and live['end']==i:
                cash+=sale(live,bars[live['s']][i][0])
                exits.append((live['s'],i,cash,False,i))
                live=None
            if not live and i in schedule and i+duration<=n:
                pick=schedule[i]
                reject=False
                if exits and exits[-1][1]==i:
                    s,last_end,_,stop,due=exits[-1]
                    reject=s==pick or (stop and (mode=='wait' or (mode=='timer' and last_end!=due)))
                if not reject:
                    amount=min(723662 if fee=='stress' else 820000,cash//10)
                    live=dict(s=pick,size=amount,price=bars[pick][i][0],end=i+duration)
                    cash-=amount
            if live:
                s=live['s']
                lo=bars[s][i][1]
                if D(lo)/live['price']<=D('.85'):
                    cash+=sale(live,lo)
                    exits.append((s,i+1,cash,True,live['end']))
                    live=None
                elif i==n-1:
                    assert live['end']==n
                    cash+=sale(live,bars[s][i][2])
                    exits.append((s,n,cash,False,n))
                    live=None
            history.append(cash+(sale(live,bars[live['s']][i][2]) if live else 0))
        if rule=='RELATIVE' and (i-first+1)%24:continue
        rank=sorted((D(bars[a][i][2])/bars[a][i-24][2],a) for a in ASSETS)
        if rule=='RELATIVE':
            if rank[6][0]>1:schedule[i+1+delay]=min(a for v,a in rank if v==rank[-1][0])
        elif rank[3][0]>1 and rank[3][0]-rank[0][0]>=D('.03'):
            schedule[i+1+delay]=rank[0][1]
    assert not live
    high=CAPITAL
    dd=0
    for v in history:
        high=max(high,v)
        dd=max(dd,high-v)
    return cash,dd,history[23::24],[(s,t-first,c,stop)for s,t,c,stop,_ in exits]

def test():
    rng=Random(481)
    first=25
    bars={}
    for s in ASSETS:
        b=[]
        for i in range(first+24*8):
            op=rng.randint(9400,10600)
            cl=rng.randint(9200,10800)
            lo=min(cl,op,rng.choice([op,op,op,op,op,8300]))
            b.append((op,lo,cl))
        bars[s]=b
    checks=0
    for rule in HOURS:
        for fee in [0,10,20,50,'stress']:
            for delay in [0,1]:
                for mode in ['switch','timer','wait']:
                    with localcontext() as ctx:
                        ctx.prec=48
                        cash,dd,daily,seq=stream(bars,rule,fee,delay,first,mode)
                    q=evaluate(rule,bars,first,fee,delay,mode)
                    assert seq==[(x['symbol'],x['end'],x['balance'],x['stop']) for x in q['fills']]
                    assert q['ending']==cash and q['dd']==dd
                    assert [x-y for x,y in zip(daily,[CAPITAL]+daily)]==q['daily']
                    checks+=1
    print('PASS',checks,'synthetic comparisons, including cash, drawdown, daily marks and complete exits.')

if __name__=='__main__':test()
