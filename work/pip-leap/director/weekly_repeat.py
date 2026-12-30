"""Weekly repeat audit, independent of all live signal, account and trading code."""
from collections import Counter,defaultdict
from dataclasses import dataclass
from fractions import Fraction as Q
from hashlib import sha256
from itertools import combinations,product
from math import comb,sqrt,prod
import json
from weekly_grid import D,DOCUMENT,SETS,TIMES,check

INPUT='7f3c6a94fac54e8e33c4355a726708e8255200422bcc0787d47e0bc3c522a423'
P=723662
Z=Q(0)
SCALES={'raw':(Q(1),0),'one_allowance':(Q(998,1000),0),
        'primary':(Q(998,1000)**2,6129),'stress':(Q(995,1000)**2,6129)}

def gain(ratio,model):
    multiplier,fixed=SCALES[model]
    sale=P*ratio*multiplier
    return sale.numerator//sale.denominator-P-fixed

def mean(xs):
    values=list(xs)
    return sum(values,Z)/len(values) if values else None

def var(xs):
    mu=mean(xs)
    return mean((x-mu)**2 for x in xs)

def price(series,t,kind):
    p=series[t][kind]
    if p is None:return None
    value=Q(p)
    assert value>0
    return value

def change(data,name,i):
    o=price(data[name],i-1,'open0')
    c=price(data[name],i,'before')
    return c/o if c and o else None

def ratio(data,name,a,b):
    o=price(data[name],a,'open1')
    c=price(data[name],b,'open1')
    return c/o if c and o else None

def select(group,changes):
    return min(group,key=lambda symbol:(-changes[symbol],symbol))

def half(i):
    assert 3<=i<=76
    return 1 if i<40 else 2

@dataclass(frozen=True)
class Item:
    t:int
    names:tuple
    repeated:tuple
    returns:tuple
    @property
    def m(self):
        return sum(self.repeated)
    @property
    def before(self):
        return mean(self.returns)
    @property
    def effect(self):
        return -sum((r for r,b in zip(self.returns,self.repeated) if b),Z)/2
    @property
    def expected(self):
        return -self.before*self.m/2
    @property
    def residual(self):
        return self.effect-self.expected
    @property
    def diff(self):
        return self.returns[0]-self.returns[1]

def events(universe,data):
    slate={}
    records=[]
    runs={s:[] for s in SCALES}
    left,right=universe[:3],universe[3:]
    for i in range(1,77):
        c={a:change(data,a,i) for a in universe}
        missing=sorted(a for a in universe if c[a] is None)
        names=None if missing else (select(left,c),select(right,c))
        slate[i]=names
        r=dict(i=i,at=TIMES[i].strftime('%Y-%m-%d'),leaders=names,missing=missing)
        records.append(r)
        if i<3:
            r['status']='warmup' if names else 'warmup_missing'
            continue
        r['absent_history']=[t for t in range(i-2,i+1) if slate[t] is None]
        if r['absent_history']:
            r['status']='history'
            continue
        rep=tuple(a in (slate[i-1][j],slate[i-2][j]) for j,a in enumerate(names))
        ratios=tuple(ratio(data,a,i,i+1) for a in names)
        r['repeat']=rep
        if None in ratios:
            r['status']='price'
            r['missing_trade']=[a for a,x in zip(names,ratios) if x is None]
            continue
        r['status']='priced'
        r['gains']={}
        for model in SCALES:
            g=tuple(gain(x,model) for x in ratios)
            r['gains'][model]=g
            runs[model].append(Item(i,names,rep,g))
    return records,runs

def matched(rows,key):
    buckets=defaultdict(list)
    N=len(rows)
    assert N>0
    for e in rows:
        if e.m==1:buckets[key(e)].append(e)
    if not buckets:return dict(residual=Z,variance=Z,opportunities=0,overlap=0,
                                movable=0,schedules=1,strata=[])
    totals=[]
    for label,members in sorted(buckets.items()):
        d=[e.diff for e in members]
        t=[int(e.repeated[0]) for e in members]
        n,k=len(t),sum(t)
        share=Q(k,n)
        residual=-sum((r-share)*v for r,v in zip(t,d))/(2*N)
        control_variance=Q(k*(n-k),n-1)*var(d)/(4*N*N) if n>1 else Z
        observed=sum((r.effect for r in members),Z)/N
        counterfactual=-sum((share*e.returns[0]+(1-share)*e.returns[1])for e in members)/(2*N)
        assert residual==observed-counterfactual
        totals.append(dict(label=label,rows=n,repeatA=k,repeatB=n-k,
                           residual=residual,variance=control_variance,schedules=comb(n,k)))
    return dict(residual=sum((r['residual'] for r in totals),Z),
                variance=sum((r['variance']for r in totals),Z),
                opportunities=sum(r['rows']for r in totals),
                overlap=sum(r['rows']for r in totals if r['schedules']>1),
                movable=sum(r['rows']for r in totals if r['variance']>0),
                schedules=prod(r['schedules']for r in totals),strata=totals)

def metrics(rows,detail=True):
    if not rows:return dict(priced=0)
    n=len(rows)
    gain0=mean(e.before for e in rows)
    delta=mean(e.effect for e in rows)
    expect=mean(e.expected for e in rows)
    excess=mean(e.residual for e in rows)
    assert excess==delta-expect
    mixed=[e for e in rows if e.m==1]
    differences=[(-1 if e.repeated[0] else 1)*e.diff for e in mixed]
    assert excess==sum(differences,Z)/(4*n)
    measures=dict(priced=n,mean_original=gain0,mean_skipping=gain0+delta,
        effect=delta,expected=expect,excess=excess,uniform_variance=sum((Q(e.diff**2,16*n*n) for e in mixed),Z),
        uniform_schedules=2**len(mixed),mixed=len(mixed),mixed_difference=mean(differences),
        repeats=sum(e.m for e in rows),both=sum(e.m==2 for e in rows),
        positive=sum(e.effect>0 for e in rows),negative=sum(e.effect<0 for e in rows))
    if not detail:return measures
    buckets={'group':lambda e:'all','pair':lambda e:'/'.join(e.names),
             'pair_half':lambda e:str(half(e.t))+'/'+'/'.join(e.names)}
    profile={label:matched(rows,key) for label,key in buckets.items()}
    measures['matching']=profile
    g,p,h=[profile[key]['residual'] for key in ('group','pair','pair_half')]
    decomposition=dict(group=excess-g,names=g-p,half=p-h,within=h)
    assert sum(decomposition.values(),Z)==excess
    measures['decomposition']=decomposition
    measures['halves']=[metrics([e for e in rows if half(e.t)==j],False) for j in (1,2)]
    best=max(rows,key=lambda e:e.effect)
    measures['best_removed']=dict(i=best.t,**metrics([e for e in rows if e.t!=best.t],False))
    impacts=defaultdict(Q)
    for event in rows:
        for a,b,y in zip(event.names,event.repeated,event.returns):
            if b:impacts[a]-=Q(y,2*n)
    assert sum(impacts.values(),Z)==delta
    measures['muted']={a:delta-v for a,v in sorted(impacts.items())}
    return measures

def analyze(data):
    result={}
    for panel,universe in SETS.items():
        prices=data['raw'][panel]
        records,runs=events(universe,prices)
        count=Counter(r['status']for r in records)
        summary={model:metrics(values)for model,values in runs.items()}
        hold=[ratio(prices,a,3,77)for a in universe]
        context={s:None if None in hold else mean(gain(h,s)for h in hold) for s in SCALES}
        assert len(records)==76
        assert all(v['priced']==count['priced']for v in summary.values())
        result[panel]=dict(status=count,held_once=context,controls=summary,rows=records)
    return result

def synthetic():
    assert gain(Q(1),'primary')==-9021
    assert gain(Q(2),'raw')==P
    assert select(['B','A'],{'B':1,'A':1})=='A'
    assert half(39)==1 and half(40)==2
    names='ABCDEF'
    test={a:[dict(open0='100',before='100',open1='50')for _ in TIMES] for a in names}
    records,runs=events(names,test)
    assert len(runs['primary'])==74
    base=metrics(runs['primary'])
    assert base['repeats']==148 and base['effect']==9021 and base['excess']==0
    assert base['matching']['pair']['schedules']==1 and base['mixed_difference'] is None
    test['F'][8]['before']=None
    test['D'][3]['open1']=None
    recs,_=events(names,test)
    assert [e['i']for e in recs if e['status']=='history']==[8,9,10]
    assert [e['i']for e in recs if e['status']=='price']==[3]
    assert recs[3]['repeat']==(True,True)
    rows=[Item(t,('A','D'),(True,False),(-1,1))for t in range(3,10)]
    m=metrics(rows)
    assert m['excess']==Q(1,2) and m['matching']['group']['residual']==0
    cases=0
    for n in range(1,7):
        for mask in product((0,1),repeat=n):
            rows=[Item(j+3,('A','D'),(flag,1-flag),(j*j,-j-1)) for j,flag in enumerate(mask)]
            grouped=matched(rows,lambda e:'same')
            choices=list(combinations(range(n),sum(mask)))
            null=[-sum((Q(e.returns[0 if j in c else 1],2*n)for j,e in enumerate(rows)),Z)for c in choices]
            observed=mean(e.effect for e in rows)
            assert observed-mean(null)==grouped['residual']
            assert len(null)==grouped['schedules']
            assert var(null)==grouped['variance']
            cases+=1
    assert cases==126
    return cases

if __name__=='__main__':
    check()
    cnt=synthetic()
    buf=(D/'weekly-observations.json').read_bytes()
    assert sha256(buf).hexdigest()==INPUT
    grid=json.loads(buf)
    assert grid['design']==DOCUMENT and grid['dates']==[d.isoformat()for d in TIMES]
    result=dict(design=DOCUMENT,source=INPUT,enumerated_masks=cnt,
        units='Micro at par, one normalized weekly opportunity. Fractions are shown as exact strings. No fills or wallet returns.',
        panels=analyze(grid))
    data=(json.dumps(result,indent=2,default=str)+'\n').encode('utf-8')
    dest=D/'weekly-results.json'
    if dest.exists():assert dest.read_bytes()==data
    else:
        with dest.open('xb')as f:f.write(data)
    print(sha256(data).hexdigest(),len(data))
    for k,v in result['panels'].items():
        print(k,v['status'],v['held_once'])
        for mode,m in v['controls'].items():
            print(mode,{a:round(100*float(m[a])/P,6)for a in ('mean_original','mean_skipping','effect','expected','excess')})
        primary=v['controls']['primary']
        print({a:primary[a]for a in ('mixed','repeats','both','decomposition','muted')})
        for key,m in primary['matching'].items():
            print(key,m['residual'],m['schedules'],m['overlap'],m['movable'])
