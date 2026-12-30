"""One position per paper wallet, no live imports. Money is integer microdollars."""
import math,collections
from tape import *
from rules import LABELS,HOLD,pick
D=1_000_000
START=8*D
FEE=3100
LIMIT=620_000
CASES=(('standard',20,FEE),('stress',50,6200),('lower',10,310))
PERIODS={'majors':('2024-08','2025-08','2026-02','2026-08'),
         'solana':('2025-01','2025-12','2026-06','2026-12')}
def cost(principal,r,bp,fee):
    ok(type(principal)is int and type(bp)is int and 0<=bp<=100 and type(fee)is int and 0<=fee and math.isfinite(r)and r>=0)
    return math.floor(principal*((10000-bp)/10000)**2*r)-principal-2*fee
def position(equity,fee):
    cap=min(820_000,equity//10)
    order=min(LIMIT,(cap-2*fee)//10000*10000)
    return order if order>=420000 else 0
def outcome(x,j,i,h):
    # Submit a full hour after decision, enter at that open, sell at open h hours later.
    a=i+1
    end=a+h
    entry=x.col(j,a,0)
    if entry<=0:return 'no_entry',a,0.
    for k in range(a,end):
        o=x.col(j,k,0)
        if o<=0:return 'unpriced',k,0.
        if x.col(j,k,2)<=.85*entry:
            return 'stop',k,min(.85,o/entry)
    p=x.col(j,end,0)
    if p<=0:return 'unpriced',end,0.
    return 'time',end,p/entry
def buyhold(x,a,b,bp,fee):
    j=next(k for k,s in enumerate(x.syms)if s.startswith('SOLUS'))
    p=x.col(j,a+1,0);q=x.col(j,b-1,0)
    return cost(LIMIT,q/p,bp,fee)if min(p,q)>0 else None
def part(x,grp,arm,signals,left,right,split,case):
    tag,bp,fee=case
    a=(ts(left)-x.start)//3600;b=(ts(right)-x.start)//3600
    ok(168<=a<b<=x.n)
    mark=lambda i:x.start+3600*i
    h=HOLD[arm-1]
    cash=peak=START
    ledger=[]
    unresolved=None
    audit=collections.Counter()
    draw=0
    busy=-1
    for i,j in signals:
        if not a<=i<b:continue
        audit['reviews']+=1
        if j is None:continue
        audit['signals']+=1
        if busy>=i:
            audit['overlap']+=1;continue
        if i+1+h>=b:
            audit['window_end']+=1;continue
        stake=position(cash,fee)
        if not stake:
            audit['too_small']+=1;continue
        why,k,ratio=outcome(x,j,i,h)
        audit[why]+=1
        if why=='no_entry':continue
        if why=='unpriced':
            unresolved=dict(decision=mark(i),asset=x.syms[j],entry=mark(i+1),unknown=mark(k),size=stake)
            break
        pnl=cost(stake,ratio,bp,fee)
        before=cash
        cash+=pnl
        peak=max(peak,cash)
        draw=max(draw,peak-cash)
        busy=k
        ok(cash>=0 and stake+2*fee<=min(before//10,820000))
        ledger.append([mark(i),x.syms[j],mark(i+1),mark(k),why,stake,round(ratio,12),pnl,cash])
    ret=[x[7]for x in ledger]
    ok(cash==START+sum(ret))
    return dict(group=grp,id=arm,phase=split,start=left,end=right,scenario=tag,bps=bp,fee=fee,
        n=len(ret),wins=sum(p>0 for p in ret),flat=sum(p==0 for p in ret),
        net=cash-START if unresolved is None else None,closed_net=cash-START,
        without_best=sum(ret)-max(ret)if len(ret)>1 else None,draw=draw,
        cost_total=sum(math.floor(t[5]*t[6])-t[5]-t[7]for t in ledger),
        hold_sol=buyhold(x,a,b,bp,fee),audit=dict(audit),unresolved=unresolved,trades=ledger)
def solo(name,arm,tape_hash,input_hash):
    ok(type(arm)is int and 1<=arm<=12)
    x=Tape(name,tape_hash)
    file=DATA/(name+'.jsonl')
    ok(sha(get(file))==input_hash)
    signals=[]
    with file.open('rb')as f:
        for z,line in enumerate(f):
            i,mood,feats=json.loads(line)
            ok(i==168+6*z and i<x.n)
            signals.append((i,pick(arm,feats,x.syms,mood)))
    ok(len(signals)==len(range(168,x.n,6)))
    try:
        bounds=PERIODS[name]
        results=[part(x,name,arm,signals,l,r,key,case)for key,l,r in zip(('explore','validation','later'),bounds,bounds[1:])for case in CASES]
    finally:x.close()
    return dict(id=arm,label=LABELS[arm-1],duration=HOLD[arm-1],outcomes=results)
