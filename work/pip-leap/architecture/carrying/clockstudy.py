"""Seed 19. Reuse the stock skill's pure numerical functions on a fixed UTC crypto window."""
from capital import *
from bars import module,TM
from statistics import mean
from random import Random
SEED=19
DRAWS=10000
STEPS=range(3,75)
def realized(counts,levels,p,marks):
    actual=len(levels)
    need(actual==sum(counts.values())==len(marks)and actual>0,'counts')
    money={'reuse':0,'direct':HOLD,'bridge':HOLD*2}
    raw=[]
    for value in levels:
        ratio=F(str(value))/100
        raw.append(proceeds(p,ratio.numerator,ratio.denominator))
    green=sum(v>100 for v in levels)
    net=[(q-p)*U-100000*L for q in raw]
    after={k:dict(above=sum(x>charge*L for x in net),total=sum(net)-charge*L*actual)for k,charge in money.items()}
    dist=sorted(marks)
    return dict(n=actual,target=counts['target'],stop=counts['stop'],neither=counts['close'],
       green=green,avg_R=round(mean([(v-100)/15 for v in levels]),3),
       p5=round(dist[int(.05*actual)],2),median=round(dist[int(.50*actual)],2),p95=round(dist[int(.95*actual)],2),after=after)
def actual(days,p):
    result=Counter();levels=[];closes=[]
    for day,rows in days:
        base=rows[2][3]
        level=100*rows[74][3]/base
        closes.append(level);label='close'
        for k in STEPS:
            if 100*rows[k][2]<=85*base:
                label='stop';level=85;break
            if 100*rows[k][1]>=115*base:
                label='target';level=115;break
        result[label]+=1
        levels.append(level)
    return realized(result,levels,p,closes)
def repeated(days,p):
    rng=Random(SEED)
    levels=[];closes=[];types=Counter()
    for _ in range(DRAWS):
        loc=100.;gross=None;kind='close'
        for j in STEPS:
            k=j+rng.randint(-2,2)
            raw=days[rng.randrange(len(days))][1]
            prior=raw[k-1][3];o,h,l,c=raw[k]
            if gross is None:
                if loc*(l/prior)<=85:
                    kind='stop';gross=85
                elif loc*(h/prior)>=115:
                    kind='target';gross=115
            loc*=c/prior
        levels.append(gross if gross is not None else loc)
        types[kind]+=1
        closes.append(loc)
    return realized(types,levels,p,closes)
def study(days):
    result=dict(full_days=len(days),seed=SEED,calendar_days=60,available=False)
    if len(days)<20:return result
    engine=module(TM,'price_time_machine')
    need(engine.SESSION_BARS==78,'skill')
    enc=[(d,[dict(zip('ohlc',row,strict=True))for row in bars])for d,bars in days]
    data=engine.simulate(engine.build_pool(enc),100.,85.,115.,2,74,replays=DRAWS,seed=SEED,window=2)
    p=allocation(CASH,GAS)
    z=repeated(days,p)
    for k in ['target','stop','neither','green']:
        need(z[k]/DRAWS==data['p_'+k],'counts '+k)
    for k in ['p5','p95','median']:
        need(z[k]==data[k+'_close'],'close '+k)
    need(z['avg_R']==data['avg_R'],'return')
    data['until']='07:00'
    return result|dict(available=True,principal=p,simulated=z,observed=actual(days,p),verdict=engine.verdict(data),
        notes=engine.verdict_notes(data),on=[day for day,_ in days])
