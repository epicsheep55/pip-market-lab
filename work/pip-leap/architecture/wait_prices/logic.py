"""Pure timing and same-size comparisons. No network and no portfolio."""
from fractions import Fraction as F
from collections import Counter,defaultdict
from statistics import median
from dataclasses import dataclass
from datetime import datetime,timezone
from math import isfinite
BEGIN=int(datetime(2026,12,27,19,tzinfo=timezone.utc).timestamp())
P=724451
MULT=F('0.9680325452380952')
GROUPS=('aligned','weaker')
SIZES=(500000,750000,820000)
def need(ok,why):
    if not ok:raise ValueError(why)
def window(j):
    need(type(j)is int and 1<=j<=6,'window')
    left=BEGIN+10800*(j-1)
    return left,left+9600
@dataclass(frozen=True)
class Event:
    stamp:float
    observed:float|None
    cycle:int
    mint:str
    market:tuple|None
    price:F|None
    valid:bool
    macro_yes:bool
    group:str|None
    size:int|None
    tokens:int|None
    quote:str
def gate(raw,back,impact,rate):
    need(type(raw)is type(back)is int and 0<raw<2**64 and 0<back<2**64,'atom')
    need(type(impact)is F and 0<=impact<=100 and type(rate)is F and F('.995')<=rate<=F('1.005'),'factor')
    if impact>1:return 'impact'
    debit=raw*max(1,rate)
    net=back*min(1,rate)-6200
    return 'possible'if 20*net>=19*debit else 'cost'
def follows(a,tape,lo):
    base=a.stamp
    for b in tape:
        if b.stamp>=base+lo+300:break
        if (b.market==a.market and b.mint==a.mint and b.cycle>a.cycle and b.stamp>=base+lo
            and b.observed is not None and base+lo<=b.observed<base+lo+300):return b
    return None
def label(b,size):
    if b is None:return 'absent'
    if not b.valid:return 'invalid mark'
    if size is None or b.size is None:return 'size unknown'
    if b.size!=size:return 'size changed'
    if b.group!='aligned':return 'filters'
    return b.quote
def same(a,b):
    return bool(b and a.size in SIZES and b.size==a.size)
def change(a,b):
    need(a.valid and b.valid and a.price>0 and b.price>0,'mark')
    ratio=b.price/a.price
    return dict(gross=str((ratio-1)*100),net=(P*ratio*MULT)//1-P-6129)
def evidence(a,b,c):
    opened=label(a,a.size);waited=label(b,a.size)
    if not a.valid and waited=='possible':waited='invalid opening'
    immediate=opened=='possible';delay=waited=='possible'
    tagged=('kept'if delay else'lost')if immediate else('recovered'if delay else'neither')
    marked=bool(b and c and b.valid and c.valid and a.valid and c.cycle>b.cycle)
    more=None
    if immediate and delay:
        need(same(a,b)and type(a.tokens)is type(b.tokens)is int and min(a.tokens,b.tokens)>0,'units')
        more=(b.tokens>a.tokens)-(b.tokens<a.tokens)
    return dict(group=a.group,opening=opened,waiting=waited,original_macro=a.macro_yes,
        delayed_macro=b.macro_yes if b else None,primary=tagged,size_match=same(a,b),matched_price=bool(a.valid and b and b.valid and same(a,b)),
        followup=b is not None,uniform_size=a.size if same(a,b)else None,later='none'if c is None else 'present'if c.valid else'bad price',
        lot_change=more,initial=change(a,c)if marked else None,delayed=change(b,c)if marked else None)
def starts(rows,left):
    seen={};market=defaultdict(list)
    prior=left
    for r in rows:
        need(isfinite(r.stamp)and prior<=r.stamp<left+9600,'time')
        prior=r.stamp
        if r.market is not None:market[r.market].append(r)
    for r in rows:
        if not left+3600<=r.stamp<left+8400 or r.group not in GROUPS:continue
        key=r.group,r.mint
        if key in seen and r.stamp-seen[key]<1800:continue
        seen[key]=r.stamp
        tape=market.get(r.market,[])
        yield evidence(r,follows(r,tape,300),follows(r,tape,900))
def average(seq):
    return str(sum(seq,F(0))/len(seq))if seq else None
def paired(sequence):
    sel=[r for r in sequence if r['initial']is not None and r['delayed']is not None]
    a=[x['initial']for x in sel];b=[x['delayed']for x in sel]
    def side(arr):
        gross=[F(x['gross'])for x in arr]
        net=[x['net']for x in arr]
        return dict(mean_pct=average(gross),net_micro=average(net),positive=sum(x>0 for x in net),
            median_pct=str(median(gross))if gross else None)
    worst=[v['net']for v in b]
    omit=worst.index(max(worst))if worst else None
    return dict(n=len(sel),initial=side(a),delayed=side(b),outperformed=sum(y['net']>x['net']for x,y in zip(a,b)),
        mean_advantage=average([y['net']-x['net']for x,y in zip(a,b)]),
        delayed_without_best=average([x['net']for i,x in enumerate(b)if i!=omit]),
        advantage_without_best=average([y['net']-x['net']for i,(x,y)in enumerate(zip(a,b))if i!=omit]))
def describe(seq):
    def count(k):return dict(Counter(x[k]for x in seq))
    return dict(starts=len(seq),opened=count('opening'),delayed=count('waiting'),decision=count('primary'),
        loss_reasons=dict(Counter(v['waiting']for v in seq if v['primary']=='lost')),
        recovery_reasons=dict(Counter(v['opening']for v in seq if v['primary']=='recovered')),
        matched_sizes=dict(Counter(str(v['uniform_size'])for v in seq if v['matched_price'])),
        next_rows=sum(v['followup']for v in seq),same=sum(v['matched_price']for v in seq),
        original_macro=sum(x['original_macro']is True for x in seq),
        next_macro=sum(x['delayed_macro']is True for x in seq),
        increased=sum(v['lot_change']==1 for v in seq),reduced=sum(v['lot_change']==-1 for v in seq),unchanged=sum(v['lot_change']==0 for v in seq),
        marked=paired(seq),dual=paired([x for x in seq if x['primary']=='kept']))
def study(parts):
    nums=[v['block']for v in parts]
    need(nums==list(range(1,len(parts)+1))and 0<len(nums)<=6,'sequence')
    sets=[parts,parts[:3],parts[3:]]
    by_kind={k:[describe([p for v in s for p in v['examples']if p['group']==k])for s in sets]for k in GROUPS}
    total,early,late=by_kind['aligned']
    check=dict(complete=len(nums)==6 and all(v['complete']for v in parts),
        matches=total['same']>=30,paired=total['dual']['n']>=10,
        net_recovery=total['decision'].get('recovered',0)>total['decision'].get('lost',0))
    for k,o in [('early',early),('late',late)]:
        a=o['dual']
        check[k]=bool(a['n']and F(a['delayed']['net_micro'])>0 and F(a['mean_advantage'])>0)
    return dict(through=len(nums),complete=sum(v['complete']for v in parts),
        groups=by_kind,tests=check,passed=all(check.values()))
