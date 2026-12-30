"""Public, non-executing matching and cost sensitivity on closed cohorts."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from statistics import median
from dataclasses import dataclass
from math import floor
from decimal import Decimal, localcontext
COMPLETE=frozenset(('cost','full_impact'))
PRINCIPAL=723662
CUT=F('0.9680325452380952')
def need(ok,n):
    if not ok:raise ValueError(n)
def express(x):
    if x is None:return None
    with localcontext(prec=60):
        return format(Decimal(x.numerator)/Decimal(x.denominator),'.10f')
def avg(values):
    return sum(values,F(0))/len(values)if values else None
def drop(values,k):
    return avg(sorted(values)[:-k])if len(values)>k else None
def metrics(values):
    return {k:express(z)for k,z in dict(mean=avg(values),median=median(values)if values else None,omit1=drop(values,1),omit2=drop(values,2)).items()}
def money(change,hold,stress):
    need(type(change)is F and change>-1 and hold in (0,1521825) and stress in (0,1),'money')
    discount=F(100-stress,100)
    gross=floor(PRINCIPAL*CUT*discount*(1+change))
    return F(gross-PRINCIPAL)-(100000+hold)*F(6129,100000)
@dataclass(frozen=True)
class Entry:
    reason:str
    status:str
    move:F|None
    original:int|None
    planned:int
    def __post_init__(self):
        need(self.status in ('seen','initial','absent','conflict'),'eligible')
        need((self.status=='seen')==(self.move is not None),'seen')
        need(self.move is None or type(self.move)is F and self.move>-1,'price')
        need(type(self.planned)is int and self.planned in (420000,620000,820000),'planned')
        need(self.original is None or type(self.original)is int and self.original>0,'original')
def group(entries):
    valid=[q for q in entries if q.move is not None]
    n=len(entries)
    moves=[q.move for q in valid]
    pct=[100*m for m in moves]
    seen=len(valid)
    win=sum(x>0 for x in pct)
    gaps=n-seen
    sizes=lambda items:{'aligned':sum(z.original==z.planned for z in items),'fixed':sum(z.original==PRINCIPAL for z in items),'unknown':sum(z.original is None for z in items)}
    cases=[]
    for deposit in (0,1521825):
        for stress in (0,1):
            values=[money(x,deposit,stress)/10000 for x in moves]
            cases.append(dict(held=deposit,stress=stress,positive=sum(x>0 for x in values),cents=metrics(values)))
    return dict(eligible=n,known=seen,unseen=gaps,status=dict(Counter(q.status for q in entries)),positive=win,
      lower=express(F(100*win,n)if n else None),upper=express(F(100*(win+gaps),n)if n else None),
      over4=sum(x>4 for x in pct),over175=sum(x>F(35,2)for x in pct),
      pct=metrics(pct),reference=sizes(entries),priced_reference=sizes(valid),cases=cases)
def grouped(entries):
    output={'all':group(entries),'complete':group([r for r in entries if r.reason in COMPLETE]),
       'incomplete':group([r for r in entries if r.reason not in COMPLETE])}
    reasons={k:group([r for r in entries if r.reason==k])for k in sorted({x.reason for x in entries})}
    for field in ('eligible','known','unseen','over4','over175','positive'):
        t=output['all'][field]
        need(output['complete'][field]+output['incomplete'][field]==t==sum(v[field]for v in reasons.values()),'cohort sum')
    return dict(groups=output,by_reason=reasons)
def keep(times):
    clock={}
    for item in times:
        now,key=item
        if key in clock and now<clock[key]+1800:continue
        clock[key]=now
        yield item
def movement(start,initial_value,valid,conflicted,finish,future):
    if finish<start+1200:return 'time',None
    if not valid:return 'initial',None
    if conflicted:return 'conflict',None
    for when,stamp,at_later_cycle,ok,clash,price in future:
        if when>=start+1200:break
        if not ok or not at_later_cycle:continue
        if not all(start+900<=x<start+1200 for x in (when,stamp)):continue
        if clash:return 'conflict',None
        return 'seen',F(str(price))/F(str(initial_value))-1
    return 'absent',None
