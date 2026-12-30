"""Six-token price rotation. Historical market data only. No custody or execution."""
from __future__ import annotations
from statistics import mean,median
from collections import Counter
from math import floor
from datetime import date
import time,sys,math,random,json
from dataclasses import dataclass
import native as n
from native import H,S,D,T,ROOT,ok,stamp,iso,read,write,U,L
import basket,spot
from basket import COINS
PROGS={t['token']:t for t in read('universe.json')}
WATCH=('Seven-day leader','Momentum pullback','Late reversal','Unexpected turnover',
       'Early recovery','Regime filter','Random control')
SPL=754475
SOL0=61.29
FILES=['rotation-plan.json','test_rotate.py','universe.json','spot.py','native.py','basket.py','rotate.py','Rotation.md','sealed.json']
@dataclass(frozen=True)
class Cost:
    bridge:bool=True
    fee:int=50000
    marked:float=.9871920631902439
    returned:float=.9730256097560975
    historical:bool=False
BASE=Cost()
COST={'primary':BASE,'lower':Cost(fee=21000),'direct':Cost(False,21000,.997,.997**2),'historical':Cost(historical=True)}
def verify():
    n.check_seal()
    d=read('rotation-choice.json')
    ok(n.hashes(FILES)==d['files'] and n.sha((ROOT/'rotation-dev.json').read_bytes())==d['study'],'rotation lock')
    sel=choose(read('rotation-dev.json')['table'])
    ok(d['selection']==sel,'failed replication')
    return sel
def load(p):
    if p!='dev':verify()
    lo,hi=n.bounds(p)
    history=iso(lo-45*D)[:7];last=iso(hi-1)[:7]
    booklets={};coverage={}
    for k in COINS+('SOL',):
        q={};absent=[]
        for m in spot.months(history,last):
            where=spot.FOLDER/f'{k}USDC-5m-{m}.zip'
            if k!='SOL'and not where.is_file():
                absent.append(m);continue
            q.update(spot.spool('SOLUSDC',m)if k=='SOL'else basket.import_one(k,m,None))
        if k=='SOL':ok(all(t in q for t in range(lo-30*D-S,hi,S)),'missing SOL rate')
        print('series',k,len(q),absent,flush=True)
        submitted=sum(1 for t in q if lo<=t<hi)
        coverage[k]=dict(available=submitted,possible=(hi-lo)//S,missing=absent)
        booklets[k]=q
    return booklets,coverage
def prev(q,t):
    return next((q[x][3]for x in (t-S,t-2*S,t-3*S)if x in q),None)
def history(q,t):
    close,six,day,week=(prev(q,a)for a in (t,t-6*H,t-D,t-7*D))
    if not all((close,six,day,week)):return
    def amount(end):
        active=[q[a][4]for a in range(end-D,end,S)if a in q]
        return sum(active)if len(active)>=231 else None
    volume=amount(t)
    if volume is None or volume<100000:return
    earlier=[amount(t-j*D)for j in range(1,8)]
    rel=volume/median(earlier) if all(earlier) else None
    return (close/week-1,close/day-1,close/six-1,rel)
def select(coins,sol_above,sol_week,rng):
    order=sorted(coins)
    if len(order)<3:return [None]*len(WATCH)
    def leader(cond,rank=0,asc=False):
        group=[k for k in order if cond(*coins[k])]
        if not group:return None
        return (min if asc else max)(group,key=lambda k:coins[k][rank])
    breadth=sum(coins[k][0]>0 for k in order)>len(order)/2
    return [leader(lambda w,d,s,x:w>0)if breadth else None,
         leader(lambda w,d,s,x:w>=.05 and d<0 and s>0),
         leader(lambda w,d,s,x:w<=-.10 and d>0,asc=True),
         leader(lambda w,d,s,x:x is not None and x>=2 and 0<d<=.20 and s>0,rank=3),
         leader(lambda w,d,s,x:d<=-.06 and s>0,rank=1,asc=True),
         leader(lambda w,d,s,x:sol_above and w>max(0,sol_week)),rng.choice(order)if breadth else None]
def schedules(data,lo,hi):
    rng=random.Random(19)
    tape=[];sol=data['SOL']
    for t in range(lo,hi-T-6*S,D):
        if t+T+7*S>hi:continue
        coins={k:v for k in COINS if (v:=history(data[k],t))is not None}
        s=[sol[t-S-D*j][3]for j in range(30)]
        signals=select(coins,s[0]>mean(s),s[0]/s[7]-1,rng)
        tape.append((t,signals,len(coins)))
    return tape
def terms(cash,gas,k,accounts,wrap,rate,m):
    # cash and units are integers, rates sampled at the entry marker.
    cap=min(.82,(cash/U+gas*rate/L)/10)
    if cap+1e-13<.42+.00505*rate:return None,'full reserve'
    amount=min(cash,floor((cap-(2*SPL+50000)*rate/L)*U+1e-8),floor(cap*100+1e-10)*10000)
    if amount<420000:return None,'minimum'
    rent=SPL*((k not in accounts)+int(m.bridge and not wrap))
    if gas-rent-m.fee<1_150_000:return None,'gas'
    debit=amount/U+(rent+m.fee)*rate/L
    ok(debit<=cap+1e-10 and amount<=cash and amount<=820000,'debit')
    receipt=floor(amount*m.returned)/U
    if receipt-(m.fee+50000)*rate/L<amount/U*.95:return None,'95% return'
    if min(receipt,amount*m.marked/U,amount*.97/U)-50000*rate/L<=.85*debit:return None,'15% stop'
    return (amount,rent,debit),None
def sale(q,t):
    for s in range(t,t+6*S,S):
        if s in q:return s,q[s][0]
    return None
def journey(q,sol,k,t,entry,m):
    # No future observation enters security selection. Price is unknown until the delayed opening.
    u,rent,basis=entry
    unit=10**PROGS[k]['decimals']
    first=t+S;price=q[first][0]
    raw=floor((u/U)*m.marked/price*unit)
    ok(raw>0,'zero purchased')
    rest=raw;peak=price;tier=0;disposals=[];missing=0
    def close(at,x,amount,kind):
        nonlocal rest
        ok(amount>0 and amount<=rest and at>=first,'sale quantity')
        at_rate=sol[at][0]if m.historical and at in sol else (sol[at-S][3]if m.historical else SOL0)
        units=floor(amount/unit*x*(m.returned/m.marked)*U)
        ok(units>=0,'sale receipt')
        disposals.append(dict(t=at,price=x,raw=amount,out=units,fee=m.fee*at_rate/L,reason=kind))
        rest-=amount
    for a in range(first,first+T,S):
        if a not in q:
            missing+=1
            if missing>6:return None
            continue
        missing=0
        o,h,l,c,v=q[a]
        if l*raw/unit<=basis*.85:
            close(a+S,l,rest,'stop');break
        if tier>0 and l<=peak*.90:
            close(a+S,l,rest,'trail');break
        peak=max(peak,h)
        if a+S==first+T:
            close(a+S,c,rest,'time');break
        target=basis*(1.2 if tier==0 else 1.4)*unit/raw
        if tier<2 and c>=target:
            event=sale(q,a+S)
            if not event or event[0]>=first+T:return None
            close(event[0],min(event[1],target),max(1,rest//2),'profit '+str(tier+1))
            tier+=1
            if not rest:break
    if rest:
        event=sale(q,first+T)
        if event is None or event[0]-(first+T)+missing*S>6*S:return None
        close(*event,rest,'time gap')
    ok(not rest and sum(z['raw']for z in disposals)==raw and 1<=len(disposals)<=3
        and all(a['t']<=b['t']for a,b in zip(disposals,disposals[1:])),'missing sale')
    return raw,disposals
def run_book(q,schedule,lo,hi,i,m):
    sol=q['SOL'];start_rate=sol[lo][0]if m.historical else SOL0
    start_cash=floor((8-.01*start_rate)*U+1e-7)
    cash=start_cash;gas=10000000;accounts=set();wrap=False
    last=lo-1;pending=None;done=[];refused=Counter();exits=Counter()
    for t,proposals,count in schedule:
        k=proposals[i]
        if not k:
            refused['no eligible set'if count<3 else 'no signal']+=1;continue
        if t<=last:
            refused['overlap']+=1;continue
        first=t+S
        if first not in q[k]:
            refused['no opening print']+=1;continue
        rate=sol[first][0]if m.historical else SOL0
        entry,why=terms(cash,gas,k,accounts,wrap,rate,m)
        if not entry:refused[why]+=1;continue
        u,rent,basis=entry
        r=journey(q[k],sol,k,t,entry,m)
        if not r:
            pending=dict(entry=first,ticker=k,amount=u,reason='unresolved price gap')
            break
        raw,events=r
        last=events[-1]['t']
        ok(last<=hi and first>=lo,'outside validation')
        receipts=sum(e['out']for e in events)
        fee=m.fee*rate/L+sum(e['fee']for e in events)
        locked=rent*rate/L
        net=(receipts-u)/U-fee-locked
        stress=(sum(e['out']*99//100 for e in events)-u)/U-fee-locked
        gas-=rent+(1+len(events))*m.fee
        cash+=receipts-u
        accounts.add(k);wrap=m.bridge or wrap
        ok(gas>=1000000 and cash>=0,'solvent')
        exits[events[-1]['reason']]+=1
        done.append(dict(buy=first,signal=t,sell=last,ticker=k,principal=u,raw=raw,price=q[k][first][0],
            sol_rate=rate,legs=events,return_raw=receipts,paid=m.fee*(1+len(events)),fee=fee,
            hold_lamports=rent,deposit=locked,net=net,stress=stress,cash=cash,gas=gas))
    pre=(cash-start_cash)/U;fees=sum(r['fee']for r in done);locked=sum(r['deposit']for r in done)
    result=pre-fees-locked;cut=sum(r['stress']for r in done)
    ok(abs(result-sum(r['net']for r in done))<1e-9,'ledger')
    last_rate=sol[hi-S][3]if m.historical else SOL0
    marked=pre+(gas-10000000)/L*last_rate
    return dict(n=len(done),wins=sum(r['net']>0 for r in done),incomplete=pending,exits=dict(exits),
            net=result if not pending else None,stress=cut if not pending else None,
            no_best=result-max((r['net']for r in done),default=0)if not pending else None,
            against_idle=marked if not pending else None,pre_network=pre,fees=fees,locked=locked,
            gas=gas,days=len(schedule),skipped=dict(refused),trades=done)
def choose(table):
    valid=[(i,min(r['primary']['no_best'],r['primary']['stress']))for i,r in enumerate(table[:-1])
           if not r['primary']['incomplete'] and r['primary']['n']>=20]
    if not valid:return dict(index=0,score=None,rankable=0)
    i,metric=max(valid,key=lambda item:item[1])
    return dict(index=i,score=metric,rankable=len(valid))
def study(p):
    n.check_seal()
    if p=='dev':
        ok(not any((spot.FOLDER/f'{k}USDC-5m-2026-{month:02}.zip').exists()for k in COINS for month in range(1,12)),'later data already open')
    period=n.bounds(p)
    qs,coverage=load(p)
    lo,hi=period
    schedule=schedules(qs,lo,hi)
    table=[]
    for i,label in enumerate(WATCH):
        trial={k:run_book(qs,schedule,lo,hi,i,m)for k,m in COST.items()}
        a=trial['primary']
        if not a['incomplete']:trial['interval']=n.ci(a['trades'],lo,hi)
        table.append(trial)
        print(label,[(v['n'],v['wins'],round(v['net'],4)if v['net']is not None else None)for v in [trial[k]for k in COST]],flush=True)
    series={k:n.sha(n.dump(sorted(a.items())))for k,a in qs.items()}
    digest=write('rotation-'+p+'.json',dict(lo=lo,hi=hi,coverage=coverage,coins=COINS,series=series,
        schedule=schedule,names=WATCH,seed=19,table=table))
    print('proof',digest)
    if p=='dev':
        v=choose(table)
        print('locked',v,write('rotation-choice.json',dict(files=n.hashes(FILES),selection=v,study=digest)))
if __name__=='__main__':study(sys.argv[1])