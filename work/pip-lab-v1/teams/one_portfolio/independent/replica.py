"""PIP-240 independent lot and cash replay. No market ingress."""
from __future__ import annotations
from decimal import Decimal as D, getcontext, ROUND_FLOOR, ROUND_HALF_EVEN
from datetime import date, timedelta
from dataclasses import dataclass
from itertools import product
from bisect import bisect_right
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from source import require

getcontext().prec = 50
getcontext().rounding = ROUND_HALF_EVEN
DAYS = timedelta(days=1)
START, CAP = D(40000), D(4000)
ZERO, ONE = D(0), D(1)
CASH = D('.01')
UNIT = D('1e-8')
SYMS = ('SPY','BTC','ETH')
PERIODS = {'Long':(2020,1,78),'Early':(2020,1,48),'Late':(2024,1,30),
           **{str(y):(y,1,12) for y in range(2020,2026)}}
POLICIES = ('Gate','Mix','Index','Cash','GateBTC','GateETH','GateCore')
COSTS = {'Base':(D('.0005'),D('.002')),'Stress':(D('.002'),D('.005'))}
MODES = ('Keep','Draw')
CASES = tuple(product(PERIODS,POLICIES,COSTS,MODES))
MATRIX = ('span','policy','cost','mode','month')
ORDER = MATRIX+tuple('phase asset date units amount fee basis pnl'.split())
MONTH = MATRIX+tuple('gate prior_gross reserve cash open_cost realized fees gross liquid economic change due paid buys sales closures refused'.split())
def cut(x,step=CASH):
    return x.quantize(step,rounding=ROUND_FLOOR)

def shift(d,months):
    y,m = divmod(d.month-1+months,12)
    return date(d.year+y,m+1,1)

class Tape:
    """Extract spot/sessions on the event clock. Closes never forward-fill missing equity rows."""
    def __init__(self,spy,quotes):
        self.spy = spy
        self.times = sorted(spy)
        self.assets = quotes
    def mark(self,cutoff):
        ix=bisect_right(self.times,cutoff)-1
        require(ix>=0 and cutoff-self.times[ix] <= 5*DAYS,'SPY mark is unavailable')
        return (self.spy[self.times[ix]], *(self.assets[a][cutoff][3] for a in SYMS[1:]))
    def quote(self,session):
        # US session close, followed by the next UTC day open.
        return ((self.spy[session], *(self.assets[a][session+DAYS][0] for a in SYMS[1:])),
                (session,session+DAYS,session+DAYS),self.volumes(session-DAYS))
    def volumes(self,day):
        return (None,*(self.assets[a][day][4]*D('.01') for a in SYMS[1:]))
    def calendar(self,month):
        last=shift(month,1)-DAYS
        i0=bisect_right(self.times,month-DAYS)
        i1=bisect_right(self.times,last)-1
        require(i1-i0>=5 and self.times[i0+4]+DAYS<last,'No calendar for rebalance')
        return self.times[i0],self.times[i0+4],self.times[i1],last

def weights(policy,gate):
    if policy=='Index': return (D(1),ZERO,ZERO)
    if policy=='Cash': return (ZERO,ZERO,ZERO)
    require(policy in POLICIES,'policy')
    out=[D('.8')]
    for asset in SYMS[1:]:
        eligible = policy=='Mix' or (gate and policy in ('Gate','Gate'+asset))
        out.append(D('.1') if eligible else ZERO)
    return tuple(out)

@dataclass
class Position:
    count: D=ZERO
    capital: D=ZERO
    def buy(self,qty,spend):
        self.count += qty
        self.capital += spend
    def remove(self,qty):
        require(0<qty<=self.count,'no short sales')
        released = self.capital if qty==self.count else qty*self.capital/self.count
        self.capital -= released
        self.count -= qty
        return released

class CannotExit(ValueError):
    pass

class Book:
    def __init__(self,case):
        self.case = case
        _,self.policy,level,mode=case
        self.draw = mode=='Draw'
        fund,coin=COSTS[level]
        self.rates=(fund,coin,coin)
        self.flat=(ONE,ZERO,ZERO)
        self.pos=[Position()for _ in SYMS]
        self.cash=START
        self.unsettled=self.paid=self.profit=self.fees=ZERO
        self.orders=[]
        self.months=[]
        self.fail=None
    def gross(self,marks):
        return self.cash+self.unsettled+sum(p.count*m for p,m in zip(self.pos,marks,strict=True))
    def charge(self,i,turn):
        return ZERO if turn==0 else self.flat[i]+turn*self.rates[i]
    def net(self,marks):
        return self.gross(marks) - sum(self.charge(i,p.count*marks[i]) for i,p in enumerate(self.pos))
    def check(self):
        require(self.cash>=0 and self.unsettled>=0 and all(p.count>=0 and p.capital>=0 for p in self.pos),'No credit')
        for p in self.pos:
            require((p.count==0)==(p.capital==0),'residual basis')
        a=self.cash+self.unsettled+self.paid+sum(p.capital for p in self.pos)
        b=START+self.profit
        require(abs(a-b)<D('1e-23'),'Cash and basis identity failed')
    def release(self):
        self.cash+=self.unsettled
        self.unsettled=ZERO
        self.check()
    def payment(self,reserve,marks):
        require(self.unsettled==0,'Unsettled cash')
        if not self.draw:return ZERO
        amount=cut(max(ZERO,min(reserve,self.cash,self.net(marks)-START,self.profit-self.paid)))
        self.cash-=amount
        self.paid+=amount
        if amount>0:require(self.net(marks)>=START and self.paid<=self.profit,'Payment exceeds eligible surplus')
        self.check()
        return amount
    def goal(self,marks,gate,reserve):
        available = self.gross(marks)-reserve
        sells,buys=[],[]
        for p,w,m in zip(self.pos,weights(self.policy,gate),marks,strict=True):
            target=w*available
            gap=target-p.count*m
            sells.append(p.count if target==0 else (cut(-gap/m,UNIT) if gap<=-10 else ZERO))
            buys.append(gap if gap>=10 else ZERO)
        return sells,buys
    def event(self,phase,i,when,qty,value,fee,basis,gain):
        row=self.monthkey+(phase,SYMS[i],str(when),qty,value,fee,basis,gain)
        self.orders.append(dict(zip(ORDER,row,strict=True)))
        self.fees+=fee
        self.profit+=gain
        self.check()
    def sell(self,phase,quantities,book):
        prices,dates,limits=book
        for i,q in enumerate(quantities):
            if q==0:continue
            gross=q*prices[i]
            fee=self.charge(i,gross)
            credit=gross-fee
            if credit<=0 or i and (gross<5 or q>limits[i]):
                self.fail=dict(zip(MATRIX,self.monthkey))
                self.fail.update(phase=phase,asset=SYMS[i],date=str(dates[i]),gross=gross,
                    quantity=q,capacity=limits[i],fee=fee,cash=self.cash,pending=self.unsettled,
                    realized=self.profit,paid=self.paid,spend=sum(t.capital for t in self.pos),
                    quantities=[p.count for p in self.pos],basis=[p.capital for p in self.pos])
                raise CannotExit('Sale cannot be priced within limits')
            released=self.pos[i].remove(q)
            self.unsettled+=credit
            self.sales+=1
            self.closed+=int(not self.pos[i].count)
            self.event(phase,i,dates[i],q,gross,fee,released,credit-released)
    def buy(self,budgets,book):
        require(self.unsettled==0,'Purchasing with prior unsettled sale')
        prices,dates,limits=book
        cap=None
        for i,want in enumerate(budgets):
            if i==1:
                cap=D('.1')*self.gross(prices)
            room=min(want,self.cash)
            if i:
                room=min(room,cap-prices[i]*self.pos[i].count)
            spend=cut(max(ZERO,room))
            if spend<10:continue
            qty=cut((spend-self.flat[i])/((ONE+self.rates[i])*prices[i]),UNIT)
            gross=qty*prices[i]
            if i and (gross<5 or qty>limits[i]):
                self.refused+=1
                continue
            require(qty>0,'Cannot size')
            fee=self.charge(i,gross)
            cost=gross+fee
            require(cost<=spend and cost<=want,'Budget exceeded')
            if i:require(cost+self.pos[i].count*prices[i]<=cap,'Coin ceiling')
            self.cash-=cost
            self.pos[i].buy(qty,cost)
            self.buys+=1
            self.event('Buy',i,dates[i],qty,gross,fee,cost,ZERO)
    def one_month(self,tape,first,initial,terminal):
        self.buys=self.sales=self.closed=self.refused=0
        self.monthkey=self.case+(first.strftime('%Y-%m'),)
        older=tape.mark(shift(first,-1)-DAYS)
        start=tape.mark(first-DAYS)
        gate=int(all(x>y for x,y in zip(start,older,strict=True)))
        value=self.gross(start)
        reserved=cut(min(CAP,max(ZERO,self.net(start)-START))) if not initial and self.draw else ZERO
        previous=self.net(start)+self.paid
        if not initial:require(previous==self.months[-1]['economic'],'Revaluation')
        sells,buys=self.goal(start,gate,reserved)
        firsttrade,buydate,terminalspy,end=tape.calendar(first)
        if initial:buydate=firsttrade
        self.sell('Sell',sells,tape.quote(firsttrade))
        self.release()
        earned=self.payment(reserved,tape.mark(buydate-DAYS))
        if not initial:self.months[-1]['due']=earned
        self.buy(buys,tape.quote(buydate))
        close=tape.mark(end)
        due=ZERO
        if terminal:
            last=(close,(terminalspy,end,end),tape.volumes(end-DAYS))
            self.sell('End',[p.count for p in self.pos],last)
            self.release()
            due=self.payment(CAP,close)
        before=self.gross(close)
        after=self.net(close)
        wealth=after+self.paid
        row=self.monthkey+(gate,value,reserved,self.cash,sum(p.capital for p in self.pos),self.profit,
            self.fees,before,after,wealth,wealth-previous,due,self.paid,self.buys,self.sales,self.closed,self.refused)
        self.months.append(dict(zip(MONTH,row,strict=True)))
    def run(self,tape):
        year,month,n=PERIODS[self.case[0]]
        for i in range(n):
            when=shift(date(year,month,1),i)
            try:self.one_month(tape,when,i==0,i==n-1)
            except CannotExit:return False
        require(self.paid==sum(x['due'] for x in self.months),'Payments missing')
        require(not any(p.count for p in self.pos) and self.unsettled==0,'Open holdings')
        require(abs(self.cash+self.paid-START-self.profit)<D('1e-23'),'Terminal settlement')
        return True
