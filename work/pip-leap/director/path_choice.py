"""Opening-only path review. Synthetic checks here, sealed end-of-study adapter separate."""
from dataclasses import dataclass
from hashlib import sha256
from fractions import Fraction as F
from collections import Counter
from itertools import product
import json

P=723662
LAM=F(6129,100000)
BASE=F(P+6129)
BOTH=1521825
SINGLE=767350
TWO=BASE+BOTH*LAM
ONE=BASE+SINGLE*LAM
TIMES=tuple(range(3,10))
NAMES=('JUP','RAY','PYTH')
KEYS=tuple(product(TIMES,NAMES))
CHARGES={'common':(TWO,TWO),'asymmetric':(ONE,TWO)}

def require(valid,message):
    if not valid: raise ValueError(message)

def number(v):
    return type(v)is int and v>0

def absent(v):
    return v is None

@dataclass(frozen=True)
class Entry:
    acquired:int|None
    immediate:int|None

    def __post_init__(self):
        require(absent(self.acquired)or number(self.acquired),'invalid acquired atoms')
        require(absent(self.immediate) or(number(self.immediate)and self.immediate<P
            and number(self.acquired)),'invalid independent reverse')

@dataclass(frozen=True)
class Opening:
    direct:Entry
    via:Entry

    def __post_init__(self):
        require(type(self.direct)is Entry and type(self.via)is Entry,'path missing')

@dataclass(frozen=True)
class Case:
    time:int
    name:str
    opening:Opening
    later:tuple

    def __post_init__(self):
        require(type(self.time)is int and self.time in TIMES and self.name in NAMES,'wrong key')
        require(type(self.opening)is Opening and type(self.later)is tuple and len(self.later)==2,'envelope')
        for mark,path in zip(self.later,(self.opening.direct,self.opening.via)):
            require(absent(mark) or (number(mark)and number(path.acquired)),'sale without acquired lot')

def choice(opening):
    require(type(opening)is Opening,'unexpected choice inputs')
    d=opening.direct.immediate
    w=opening.via.immediate
    if w is None:
        if d is None:return None,None,'no support'
        return 0,0,'direct only'
    if d is None:return 1,1,'via only'
    if w>d:return 1,0,'different'
    return 0,0,('immediate tie'if d==w else 'direct preferred')

def indicator(value,threshold):
    if value is None:return (0,1)
    passed=int(value>threshold)
    return passed,passed

def contrast(case,charges):
    a,b,state=choice(case.opening)
    if a is None:return state,'both abstain','abstain','abstain',(0,0),None
    path=case.later
    selected=(path[a],path[b])
    x=indicator(path[a],charges[a])
    y=indicator(path[b],charges[b])
    label={(0,0):'nonpositive',(0,1):'unknown',(1,1):'positive'}
    if a==b:
        interval=(0,0)
        net=None
        coverage='shared unknown' if path[a]is None else 'shared priced'
    else:
        require(a==1 and b==0,'invalid comparison')
        interval=x[0]-y[1],x[1]-y[0]
        net=None
        if None not in selected:
            net=path[a]-charges[a]-path[b]+charges[b]
            coverage='both priced'
        elif path[a]is not None:coverage='A only'
        elif path[b]is not None:coverage='B only'
        else:coverage='neither priced'
    return state,coverage,label[x],label[y],interval,net

def sum_intervals(items):
    v=list(items)
    return tuple(sum(item[i] for item in v)for i in (0,1))

def summary(cases,charges):
    metrics=[contrast(case,charges)for case in cases]
    statuses,coverage,a,b,bounds,nets=zip(*metrics)
    active=[x for x in nets if x is not None]
    signed=Counter('higher'if z>0 else 'lower'if z<0 else 'equal'for z in active)
    available=len(active)
    avg=None if not active else sum(active,F(0))/available

    per_time={t:sum_intervals(b for c,b in zip(cases,bounds)if c.time!=t)for t in TIMES}
    per_name={n:sum_intervals(b for c,b in zip(cases,bounds)if c.name!=n)for n in NAMES}
    def omissions(group):
        pairs=tuple(group.values())
        return dict(count=len(pairs),lower_range=(min(i for i,j in pairs),max(i for i,j in pairs)),
             upper_range=(min(j for i,j in pairs),max(j for i,j in pairs)),
             positive_all=all(i>0 for i,j in pairs),negative_all=all(j<0 for i,j in pairs))
    primary=sum_intervals(bounds)
    counts=Counter(statuses)
    distinct=counts['different']
    evidence=('no different choices' if distinct==0 else 'more positive counts for A'if primary[0]>0
              else 'more positive counts for B'if primary[1]<0 else 'equal counts'if primary==(0,0)
              else 'strict advantage unresolved')
    return dict(case_count=len(cases),support=dict(counts),completion=dict(Counter(coverage)),
        counts_A=dict(Counter(a)),counts_B=dict(Counter(b)),count_difference=primary,
        decision=evidence,leave_one_time=omissions(per_time),leave_one_name=omissions(per_name),
        different_with_both_later=available,net_comparisons=dict(signed),mean_micro=str(avg)if available else None)

def run(cases):
    ledger={}
    for item in cases:
        require(type(item)is Case,'typed cases only')
        key=(item.time,item.name)
        require(key not in ledger,'duplicate key')
        ledger[key]=item
    require(set(ledger)==set(KEYS),'incomplete schedule')
    ordered=[ledger[key]for key in KEYS]
    def project(entry):
        return entry.acquired,entry.immediate
    serialized=json.dumps([(c.time,c.name,project(c.opening.direct),project(c.opening.via),
                            choice(c.opening))for c in ordered],separators=(',',':')).encode('ascii')
    return dict(opening_digest=sha256(serialized).hexdigest(),
        cases={k:summary(ordered,v)for k,v in CHARGES.items()})
