"""Time-ordered selection from independent monthly observations. All amounts in microdollars."""
import sys,csv,json,time,os,collections,itertools,math,io,re,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
sys.path.insert(0,str(LAB/'engine'))
import race as r,sim as m,rules
from tape import ok,sha,get,write,ts,iso,canon,Tape
PARENT='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
U=1_000_000
SEED=8*U
MODES=('cash','fixed','leader','positive','resilient','proof','retire','exclude')
SPLITS=('no_split','immediate','delayed','marginal20','example_fit')
def ceiling(name,h):
    ok(type(h)is int and h>=SEED and name in SPLITS)
    if name=='no_split':return h
    if name=='immediate':return math.isqrt(SEED*h)
    if h<=2*SEED:return h
    if name=='delayed':return math.isqrt(2*SEED*h)
    if name=='marginal20':return 16*U+(h-16*U)//5
    if h<=100*U:return 16*U+(h-16*U)*17//42
    return 50*U+(h-100*U)//18
def cal(group):
    start,*_,end=m.PERIODS[group]
    def num(a):
        year,month=map(int,a.split('-'))
        return year*12+month-1
    return [f'{x//12:04d}-{x%12+1:02d}'for x in range(num(start),num(end)+1)]
def features(group,proof):
    buf=get(LAB/'inputs'/(group+'.jsonl'))
    ok(sha(buf)==proof['jsonl'])
    return buf.splitlines()
def signals(buf,group,arm):
    out=[]
    names=m.SYMS if group=='majors'else m.ECO
    for j,line in enumerate(buf):
        i,mood,info=json.loads(line)
        ok(i==168+6*j and len(names)==len(info))
        if arm==13:
            ok(names[-1]=='ZECUSDT'and group=='majors')
            choice=rules.pick(10,info[:-1],names[:-1],mood)
        else:choice=rules.pick(arm,info,names,mood)
        out.append((i,choice))
    return out
def practice(group,key,i):
    arm=10 if i==13 else i
    hist=features(group,key)
    picks=signals(hist,group,i)
    x=Tape(group,key['json'])
    try:
        months=cal(group)
        ok(len(picks)==len(range(168,x.n,6)))
        batches=[]
        for left,right in zip(months,months[1:]):
            values={}
            for case in m.CASES:
                q=m.part(x,group,arm,picks,left,right,'month',case)
                take={k:q[k]for k in ('net','n','draw','wins','hold_sol','closed_net','unresolved','audit')}
                take['best']=max([0]+[t[7]for t in q['trades']])
                take['hash']=sha(canon(q['trades']))
                values[case[0]]=take
            batches.append(dict(start=left,end=right,values=values))
    finally:x.close()
    return {'id':i,'group':group,'picks':picks,'history':batches}
def prior(series,month):
    # Only information already available at the calendar boundary enters the selector.
    ok(len(series)==6 and series[-1]['end']==month)
    ok(all(x['end']==y['start']for x,y in zip(series,series[1:])))
    ok(all(ts(x['start'])<ts(x['end'])<=ts(month)for x in series))
    a=[v['values']['standard']for v in series];b=[v['values']['stress']for v in series]
    num=sum(v['n']for v in a)
    net=sum(v['net']for v in a)if all(v['net']is not None for v in a)else None
    risk=sum(v['net']for v in b)if all(v['net']is not None for v in b)else None
    matched=sum(v['hold_sol']for v in a)if all(v['hold_sol']is not None for v in a)else None
    good=sum(v['net']is not None and v['net']>0 for v in a)
    reduced=net-max(v['best']for v in a)if net is not None else None
    return dict(n=num,net=net,stress=risk,sol=matched,omitted=reduced,winning=good,latest=a[-1]['net'])
def selects(by_arm,last_retired):
    ok(sorted(by_arm)==list(range(1,13)))
    available=[k for k,v in by_arm.items()if v['n']>0 and v['net']is not None]
    order=sorted(available,key=lambda i:(-by_arm[i]['net'],i))
    positive=[i for i in order if by_arm[i]['net']>0]
    strong=[i for i in positive if by_arm[i]['winning']>=3 and by_arm[i]['omitted']>0 and
            by_arm[i]['stress']is not None and by_arm[i]['stress']>0]
    proved=[i for i in strong if by_arm[i]['n']>=100 and by_arm[i]['sol']is not None and by_arm[i]['net']>by_arm[i]['sol']]
    block=last_retired if last_retired and by_arm[last_retired]['latest']is not None and by_arm[last_retired]['latest']<0 else None
    first=lambda q:q[0]if q else None
    return dict(cash=None,fixed=10,leader=first(order),positive=first(positive),resilient=first(strong),proof=first(proved),
                retire=first([p for p in positive if p!=block]),exclude=13),block
def choices(group,practice_book):
    months=cal(group);retired=None
    scores=[]
    for pos in range(6,len(months)-1):
        stats={p:prior(practice_book[p]['history'][pos-6:pos],months[pos])for p in range(1,13)}
        policy,excluded=selects(stats,retired)
        if group!='majors':del policy['exclude']
        scores.append(dict(asof=months[pos],earliest=months[pos-6],end=months[pos+1],rank=stats,decision=policy,blocked=excluded))
        retired=policy['retire']
    return scores
class Ledger:
    def __init__(self,rule,case):
        self.rule=rule
        self.tag,self.bp,self.fee=case
        self.equity=self.high=SEED
        self.held=self.draw=self.expense=0
        self.logs=[]
        self.missing=None
    def capacity(self):
        ok(self.missing is None)
        return m.position(self.equity-self.held,self.fee)
    def sell(self,at,sym,start,stop,kind,factor,arm):
        amount=self.capacity()
        ok(420000<=amount<=620000 and self.missing is None)
        ok(kind in ('stop','time') and at<start<=stop and (not self.logs or at>self.logs[-1][3]))
        change=m.cost(amount,factor,self.bp,self.fee)
        prior=self.equity;reserve=self.held
        ok(amount+2*self.fee<=min((prior-reserve)//10,820000))
        gross=m.cost(amount,factor,0,0)
        total=gross-change
        self.equity+=change
        self.expense+=total
        self.high=max(self.high,self.equity)
        self.held=self.high-ceiling(self.rule,self.high)
        ok(0<=reserve<=self.held<=self.equity and self.held-reserve<=max(change,0))
        self.draw=max(self.draw,self.high-self.equity)
        self.logs.append([at,sym,start,stop,kind,arm,amount,change,self.equity,self.held,total])
def play(x,practice_book,scores,policy,rule,case):
    ledger=Ledger(rule,case)
    seen=collections.Counter();reports=[]
    mark=lambda i:x.start+3600*i
    for q in scores:
        month=q['asof']
        start=(ts(month)-x.start)//3600
        end=(ts(q['end'])-x.start)//3600
        previous=ledger.equity
        prior_count=len(ledger.logs)
        arm=q['decision'][policy]
        counts=collections.Counter()
        if arm:
            length=m.HOLD[(10 if arm==13 else arm)-1]
            busy=start-1
            for i,j in practice_book[arm]['picks']:
                if i<start:continue
                if i>=end:break
                if j is None:continue
                counts['signals']+=1
                if busy>=i:counts['overlap']+=1;continue
                if i+1+length>=end:counts['month_end']+=1;continue
                size=ledger.capacity()
                if not size:counts['too_small']+=1;continue
                why,k,ratio=m.outcome(x,j,i,length)
                counts[why]+=1
                if why=='no_entry':continue
                if why=='unpriced':
                    ledger.missing=dict(symbol=x.syms[j],month=month,entry=mark(i+1),ticket=size,unknown=mark(k))
                    break
                ledger.sell(mark(i),x.syms[j],mark(i+1),mark(k),why,ratio,arm)
                busy=k
        else:counts['cash_month']=1
        seen.update(counts)
        reports.append(dict(month=month,arm=arm,net=None if ledger.missing else ledger.equity-previous,closes=len(ledger.logs)-prior_count,
                      settled=ledger.equity,held=ledger.held,audit=dict(counts)))
        if ledger.missing:break
    realized=ledger.equity-SEED
    ok(sum(t[7]for t in ledger.logs)==realized and len(ledger.logs)==seen['time']+seen['stop'])
    if ledger.missing is None:
        ok(sum(t['net']for t in reports)==realized and len(reports)==len(scores))
    deltas=[v[7]for v in ledger.logs]
    months=[v['net']for v in reports if v['net']is not None]
    return dict(policy=policy,scenario=case[0],division=rule,net=None if ledger.missing else realized,
          closed_net=realized,closes=len(deltas),winners=sum(p>0 for p in deltas),month_count=len(months),
          skip=seen['cash_month'],active=sum(q['closes']>0 for q in reports),cost=ledger.expense,settled_high=ledger.high,
          locked=ledger.held,draw=ledger.draw,without_trade=None if ledger.missing else realized-max([0]+deltas),
          without_month=None if ledger.missing else realized-max([0]+months),first_gap=ledger.missing,
          events=dict(seen),reports=reports,trades=ledger.logs)
