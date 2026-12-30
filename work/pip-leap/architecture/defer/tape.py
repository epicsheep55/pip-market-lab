"""Two preselected, purely historical repeat checks. No requests or trading methods."""
from fractions import Fraction as F
from dataclasses import dataclass
from collections import Counter,defaultdict
from math import isfinite
SKIP=('skip_safety','skip_sale')
BLOCK={'impact_entry':'impact','unsupported_entry':'unsupported','overlap_entry':'unsupported'}
SCHEDULE=(500000,750000,820000)
BOTH=('cost','full_impact','accepted','other_complete')

def need(c,msg='check'):
    if not c:raise ValueError(msg)
def numeric(q):
    return type(q)in (float,int)and isfinite(q)and q>0
def failure(label):return BLOCK.get(label,'')
def exact(n):return F(str(n))

@dataclass(frozen=True)
class Inputs:
    mint:str
    pool:tuple
    size:int|None
    cycle:int
    seen:float
    done:float
    price:float
    depth:float
    def valid(self):
        return (numeric(self.done) and numeric(self.seen) and 0<=self.done-self.seen<=90
                and numeric(self.price)and numeric(self.depth)and self.size in SCHEDULE
                and type(self.cycle)is int and self.cycle>0 and len(self.pool)==5
                and all(type(x)is str and x for x in self.pool)and self.mint==self.pool[0])
@dataclass(frozen=True)
class Event:
    item:Inputs
    result:str
    aligned:bool

def same_market(now,old,elapsed):
    return (now.pool==old.pool and now.size==old.size and old.cycle<now.cycle
       and old.seen<now.seen and 0<now.seen-old.done<=elapsed)

def unchanged(now,old):
    return (200*abs(exact(now.price)-exact(old.price))<exact(old.price)
           and 20*abs(exact(now.depth)-exact(old.depth))<exact(old.depth))
def policy(tape,limit):
    need(type(limit)is int and limit in (1,2))
    history=defaultdict(list)
    force=set()
    decisions=[]
    for e in tape:
        x=e.item
        if e.result in SKIP or not x.valid():
            history.pop(x.mint,None)
            continue
        trials=history[x.mint]
        if trials and not same_market(x,trials[-1][0],900):
            trials.clear()
        while trials and not same_market(x,trials[0][0],900):
            trials.pop(0)
        choice=False
        if x.mint not in force and len(trials)==limit:
            end,f=trials[-1]
            if (same_market(x,end,300)and unchanged(x,end)and f
                  and all(label==f for _,label in trials)):
                choice=True
        if choice:
            force.add(x.mint)
            decisions.append((x.cycle,x.mint))
        else:
            force.discard(x.mint)
            trials.append((x,failure(e.result)))
            if len(trials)>limit:trials.pop(0)
    return decisions
def rerun(tape,limit):
    """Independent calculation, grouped by token. It uses only carried, nondeferred responses."""
    grouped=defaultdict(list)
    for i,row in enumerate(tape):grouped[row.item.mint].append((i,row))
    out={}
    for name,records in grouped.items():
        observations=[];must_refresh=False
        for i,row in records:
            q=row.item
            if row.result in SKIP or not q.valid():
                observations=[]
                continue
            if observations:
                recent=observations[-1].item
                if (q.pool!=recent.pool or q.size!=recent.size or q.cycle<=recent.cycle or
                    q.seen<=recent.done or q.seen>recent.done+900):observations=[]
            r=observations[-limit:]
            if not must_refresh and len(r)==limit:
                prior=r[-1].item
                ok=all(q.pool==h.item.pool and q.size==h.item.size and h.item.done<q.seen<=h.item.done+900
                      and h.item.cycle<q.cycle for h in r)
                ok=ok and q.seen<=prior.done+300
                ok=ok and F(199,200)<exact(q.price)/exact(prior.price)<F(201,200)
                ok=ok and F(19,20)<exact(q.depth)/exact(prior.depth)<F(21,20)
                tagged={e.result for e in r}
                ok=ok and (tagged=={'impact_entry'}or tagged.issubset({'unsupported_entry','overlap_entry'}))
                if ok:
                    must_refresh=True;out[i]=(q.cycle,name)
                    continue
            observations.append(row);must_refresh=False
    return [out[i]for i in sorted(out)]

def stats(tape,limit):
    ids=policy(tape,limit)
    need(ids==rerun(tape,limit),'recurrence')
    keys=set(ids);need(len(keys)==len(ids),'duplicates')
    eligible=[e for e in tape if e.result not in SKIP]
    subset=[e for e in eligible if (e.item.cycle,e.item.mint)in keys]
    need(len(subset)==len(ids),'lost decision')
    by_token=Counter(e.item.mint for e in subset)
    def stats_one(rows):
        counts=Counter(r.result for r in rows)
        continued=sum(counts[r]for r in BLOCK)
        pair=sum(counts[r]for r in BOTH)
        clear=counts['cost']+counts['accepted']
        return dict(n=len(rows),tokens=len({e.item.mint for e in rows}),continued=continued,both=pair,
             cost_or_clear=clear,other=len(rows)-continued-pair,details=dict(counts))
    def group(rows):return stats_one([e for e in rows if e.aligned])
    return dict(count=stats_one(subset),matches=group(subset),
           without_largest=len(subset)-max(by_token.values(),default=0))
def run(tape):
    need(len(set((e.item.cycle,e.item.mint)for e in tape))==len(tape),'unique entries')
    need(all(tape[j].item.done<=tape[j+1].item.done for j in range(len(tape)-1)),'time order')
    rows=[e for e in tape if e.result not in SKIP]
    counts=Counter(e.result for e in rows)
    return dict(reviews=len(tape),skipped=len(tape)-len(rows),attempts=len(rows),
                invalid=sum(not r.item.valid()for r in rows),
                both=sum(counts[tag]for tag in BOTH),before=dict(counts),
                matched=sum(e.aligned for e in rows),matched_both=sum(e.aligned and e.result in BOTH for e in rows),
                one=stats(tape,1),two=stats(tape,2))
