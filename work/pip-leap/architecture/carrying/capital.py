"""Spending-power accounting, exact to 10^-11 USD. Pure arithmetic, no app imports."""
from dataclasses import dataclass,field
from fractions import Fraction as F
from datetime import datetime,timezone
from itertools import product
from collections import Counter
from typing import NamedTuple
TICK=100_000_000
U=100000      # subunits in a micro-USDC
L=6129        # subunits in a lamport
N=9680325452380952
D=10**16
COINS=('JUP','PYTH','RAY')
PLANS=('pullback','rotation1','rotation2','trend')
ROUTES=('direct','bridge','reuse')
QUOTES=('USDT','USDC')
FEES=(50000,5000)
HOLD=754475
CASH=7667100
GAS=10000000
SEED_BAL=CASH*U+GAS*L
HOUR=3600
DAY=24*HOUR
def when(y,m,d=1):return int(datetime(y,m,d,tzinfo=timezone.utc).timestamp())
START=when(2025,2);END=when(2026,12);BEGIN=when(2025,1)
STARTS=tuple(range(START,END,DAY*4))
def need(ok,why):
    if not ok:raise ValueError(why)
class Hour(NamedTuple):
    opening:int
    close:int
    lows:tuple
    delay:int=0
def decision(at,tapes):
    snap={}
    for c in COINS:
        hours=[tapes[c].get(at-j*DAY-HOUR)for j in (0,1,28)]
        if any(v is None for v in hours):return dict(at=at,state='unavailable',**dict.fromkeys(PLANS))
        latest,prior,base=(v.close for v in hours)
        need(min(latest,prior,base)>0,'input')
        snap[c]=(F(latest,base),latest<prior)
    ranked=sorted((c for c in COINS if snap[c][0]>1),key=lambda c:(-snap[c][0],c))
    choice=next((c for c in ranked if snap[c][1]),None)
    def offset(n):return COINS[(COINS.index(choice)+n)%3]if choice else None
    return dict(at=at,state='priced',pullback=choice,rotation1=offset(1),rotation2=offset(2),
       trend=ranked[0]if ranked else None)
def proceeds(p,b,a,stress=False):
    need(type(p)is int and type(a)is int and type(b)is int and min(p,a,b)>0,'units')
    return p*b*N*(99 if stress else 100)//(a*D*100)
def openings(style,coin,existing):
    need(style in ROUTES and coin in COINS,'account')
    return (set()if style=='reuse'else {coin}|({'WSOL'}if style=='bridge'else set()))-existing
def allocation(cash,sol):
    value=cash*U+sol*L
    cap=min(value,820000*U*10)
    target=min(cash*U*10,cap)//(10000*U*10)*10000
    provisional=(cap-10*(5000000+50000)*L)//(10*U)
    if min(provisional,target)<420000:return None
    if target<=provisional:return target
    measured=(cap-10*(2*HOLD+50000)*L)//(10*U)
    return min(target,measured)
def gate(p,sol,accounts,fee):
    if p is None:return 'size'
    if sol-accounts*HOLD-fee<1150000:return 'reserve'
    back=proceeds(p,1,1)*U
    paid=p*U+(accounts*HOLD+fee)*L
    if 20*(back-(fee+50000)*L)<19*p*U:return 'recovery'
    if 20*(min(p*U*97//100,back)-50000*L)<=17*paid:return 'stop_margin'
    return 'ready'
def sell(tape,begin,p,opening,paid,fee,stress):
    for h in range(72):
        current=tape.get(begin+h*HOUR)
        if current is None:return None
        need(len(current.lows)==12 and any(current.lows),'hour')
        for j,low in enumerate(current.lows):
            if not low:continue
            net=proceeds(p,low,opening)*U-fee*L
            if 20*net<=17*paid:
                return (begin+h*HOUR+j*300,'stop',low,proceeds(p,low,opening,stress))
    hour=tape.get(begin+72*HOUR)
    if hour is None:return None
    return (begin+72*HOUR+hour.delay*300,'timer',hour.opening,proceeds(p,hour.opening,opening,stress))
@dataclass
class Book:
    cash:int=CASH
    sol:int=GAS
    existing:set=field(default_factory=set)
    def equity(self):return self.cash*U+self.sol*L
    def one(self,i,rec,policy,style,fee,stress,tapes):
        chosen=rec[policy]
        row=dict(i=i,at=rec['at'],asset=chosen,prior=self.equity())
        def state(label):return row|dict(reason=label,equity=self.equity(),sol=self.sol,cash=self.cash)
        if chosen is None:return state('idle'if rec['state']=='priced'else'missing_signal')
        extra=openings(style,chosen,self.existing)
        p=allocation(self.cash,self.sol);row['amount']=p
        issue=gate(p,self.sol,len(extra),fee)
        if issue!='ready':return state(issue)
        begin=rec['at']+HOUR
        tape=tapes[chosen]
        entry=tape.get(begin)
        if entry is None:return state('missing_entry')
        total=p*U+(fee+len(extra)*HOLD)*L
        need(10*total<=self.equity()and 420000<=p<=self.cash and total<=820000*U,'debit')
        self.cash-=p
        self.sol-=len(extra)*HOLD+fee
        self.existing.update(extra)
        need(self.sol>=1150000,'reserve')
        row.update(bought=begin+entry.delay*300,opening=entry.opening,created=sorted(extra),debit=total)
        done=sell(tape,begin,p,entry.opening,total,fee,stress)
        if done is None:return row|dict(reason='unresolved',equity=None,cash=self.cash,sol=self.sol)
        sold,reason,price,raw=done
        need(row['bought']<=sold<rec['at']+4*DAY,'clock')
        self.cash+=raw
        self.sol-=fee
        net=self.equity()-row['prior']
        need(net==(raw-p)*U-(2*fee+len(extra)*HOLD)*L,'cost mismatch')
        row.update(sold=sold,closing=price,received=raw,net=net)
        return state(reason)
def replay(choices,tapes,quote,policy,style,fee,stress):
    need(quote in QUOTES and policy in PLANS and style in ROUTES and fee in FEES and type(stress)is bool,'design')
    book=Book();events=[]
    for i,d in enumerate(choices):
        need(d['at']==STARTS[i],'clock')
        r=book.one(i,d,policy,style,fee,stress,tapes)
        events.append(r)
        if r['reason']=='unresolved':break
    closed=[r for r in events if 'sold'in r];n=len(closed)
    reasons=Counter(r['reason']for r in events)
    unresolved=bool(reasons['unresolved'])
    old=[r for r in closed if r['i']<84];late=[r for r in closed if r['i']>=84]
    net=sum(x['net']for x in closed)
    f=(2*n+int(unresolved))*fee*L
    hold=len(book.existing)*HOLD*L
    price=sum(x['received']-x['amount']for x in closed)*U
    top=max([0]+[x['net']for x in closed])
    if not unresolved:need(net==price-f-hold==book.equity()-SEED_BAL,'conservation')
    peak=SEED_BAL;worst=0
    for x in closed:
        peak=max(peak,x['equity']);worst=max(worst,peak-x['equity'])
    def known(k):return k if not unresolved else None
    def part(z):return dict(n=len(z),net=sum(x['net']for x in z))
    result=dict(quote=quote,plan=policy,route=style,fee=fee,stress=stress,counts=dict(reasons),
        n=n,won=sum(x['net']>0 for x in closed),fees=f,hold=hold,known=not unresolved,
        accounts=sorted(book.existing),available=known(book.equity()),gain=known(net),without_best=known(net-top),
        cash=book.cash,sol=book.sol,trading=known(price-f),drawdown=known(worst),peak_cost=max([0]+[x.get('debit',0)for x in events]),
        halves=[part(old)if len(events)>=84 and (not unresolved or len(events)>84)else None,part(late)if not unresolved else None])
    return dict(summary=result,events=events)
def cases(choices,tapes,quote):
    return [replay(choices,tapes,quote,*p)for p in product(PLANS,ROUTES,FEES,(False,True))]
def compare(allrows):
    table={}
    for r in allrows:
        z=r['summary']
        key=tuple(z[n]for n in ('quote','plan','route','fee','stress'))
        need(key not in table,'duplicate')
        table[key]=z
    need(len(table)==96,'coverage')
    def take(plan='pullback',quote='USDT',stress=False):return table[quote,plan,'direct',50000,stress]
    p=take();one=take('rotation1');two=take('rotation2');extra=take(stress=True);second=take(quote='USDC')
    def full(x):return x['known'] and sum(x['counts'].values())==len(STARTS)and None not in x['halves']and not any(x['counts'].get(k,0)for k in ('missing_entry','missing_signal'))
    def gains(x):return full(x)and all(b['net']>0 for b in x['halves'])
    tests=dict(full=full(p),enough=p['n']>=15,halves=gains(p),
        alternatives=all(full(y)for y in (p,one,two))and all(
            2*p['halves'][j]['net']>one['halves'][j]['net']+two['halves'][j]['net']for j in (0,1)),
        without_best=full(p)and p['without_best']>0,worse=full(extra)and extra['gain']>0,alternative_quote=gains(second))
    return dict(passed=all(tests.values()),tests=tests)
