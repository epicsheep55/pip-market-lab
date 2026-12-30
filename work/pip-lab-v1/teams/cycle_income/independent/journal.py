"""PIP-221 independent model. Monetary units are millionths of USDT."""
from __future__ import annotations
from collections import defaultdict
from datetime import date
from fractions import Fraction as Ratio
from typing import NamedTuple
from tape import BEGIN, CLOCK, COINS, NDAY, SCALE, need

DOLLAR = 1_000_000
CENT = 10_000
FUND = 40_000 * DOLLAR
TARGET = 4_000 * DOLLAR
RATES = (20,50)

ACCOUNT = 'period,bp,case,months,sales,wins,stops,denied,excess,gross,cost,net,paid,end_cash,up,down,hits,full_paid,peak,worst,settled_worst,held_days,lot_days,best_symbol,best_total,best_seq,best_net'.split(',')
SALES = 'period,bp,case,seq,symbol,buy,sell,reason,debit,gross,credit,net,excess'.split(',')
MONTHS = 'period,bp,case,month,sales,net,paid,free,settled,marked,lots'.split(',')

def day(year,month):
    return (date(year,month,1)-BEGIN).days

def windows():
    periods = {'early': (day(2020,1),day(2024,1)), 'later': (day(2024,1),NDAY), 'full':(day(2020,1),NDAY)}
    for yr in range(2020,2026):
        for mo in range(1,13):
            periods[f'{yr}-{mo:02}']=(day(yr,mo),day(yr+1,mo))
    need(len(periods)==75 and max(q for p,q in periods.values())==NDAY)
    return periods

def ranking(p,t):
    need(t>=30,'too short')
    ranks={}
    for k,h in p.items():
        last=h[t-2].close
        old=h[t-30].close
        if last>old:
            ranks[k]=Ratio(last,old)
    return tuple(sorted(ranks,key=lambda k:(-ranks[k],k)))

def build(p):
    return {t:ranking(p,t) for t in range(day(2020,1),NDAY) if CLOCK[t].weekday()==0}

def size(settled):
    return settled*31//(400*CENT)*CENT

def pay(settled,free):
    return max(0,min(free,TARGET,settled-FUND))//CENT*CENT

class Lot(NamedTuple):
    start:int
    debit:int
    price:int
    keep:int  # multiplier numerator over 10,000
    @property
    def units(self):
        return Ratio(self.debit*self.keep*SCALE,DOLLAR*10000*self.price)
    def excess(self,prior_volume,legs):
        return int(self.units*legs*100*SCALE > prior_volume)
    def stopped(self,x):
        return 20*x <= 17*self.price
    def value(self,corresponding_exit):  # None means exact intraday stop
        n,d=(17,20) if corresponding_exit is None else (corresponding_exit,self.price)
        gross_amount=self.debit*n//d
        credit=self.debit*n*self.keep**2//(d*10**8)
        need(0<=credit<=gross_amount)
        return gross_amount-self.debit,credit

class Event(NamedTuple):
    seq:int
    symbol:str
    buy:str
    sell:str
    reason:str
    debit:int
    gross:int
    credit:int
    net:int
    excess:int

class Month(NamedTuple):
    month:str
    sales:int
    net:int
    paid:int
    free:int
    settled:int
    marked:int
    lots:int

class Draw:
    def __init__(self):
        self.top=FUND
        self.when='initial'
        self.loss=0
        self.date=None
        self.peak=None
        self.ratio=Ratio(0)
    def add(self,t,value):
        if value>=self.top:
            self.top,self.when=value,CLOCK[t].isoformat()
        gap=self.top-value
        self.loss=max(self.loss,gap)
        if gap*self.ratio.denominator > self.top*self.ratio.numerator:
            self.ratio=Ratio(gap,self.top)
            self.date=CLOCK[t].isoformat()
            self.peak=self.when

class Book:
    def __init__(self,p,bp,kind):
        self.p=p
        self.bp=bp
        self.hold=kind=='hold'
        self.distribute=kind=='pay'
        self.lots={}
        self.rows=[]
        self.months=[]
        self.realized=self.paid=self.denied=0
        self.activity=self.days=self.month_pos=self.month_net=0
        self.mark_draw=Draw()
        self.closed_draw=Draw()
        self.check_cash=FUND
        self.most=0
    @property
    def capital(self):
        return FUND+self.realized-self.paid
    @property
    def cash(self):
        return self.capital-sum(a.debit for a in self.lots.values())
    def buy(self,t,k):
        need(k not in self.lots and len(self.lots)<3)
        d=size(self.capital)
        old=self.p[k][t-2]
        lot=Lot(t,d,self.p[k][t].open,10000-self.bp)
        if d<=0 or d>self.cash or lot.excess(old.volume,1):
            self.denied+=1
            return
        self.lots[k]=lot
        self.check_cash-=d
        need(self.cash==self.check_cash>=0)
    def sell(self,t,k,why):
        a=self.lots.pop(k)
        gross,credit=a.value(None if why=='stop' else self.p[k][t].close if why=='end' else self.p[k][t].open)
        excess=a.excess(self.p[k][t-2].volume,1+(a.start==t))
        trade=Event(len(self.rows)+1,k,CLOCK[a.start].isoformat(),CLOCK[t].isoformat(),why,a.debit,gross,credit,credit-a.debit,excess)
        self.rows.append(trade)
        self.check_cash+=credit
        self.realized+=trade.net
        need(self.cash==self.check_cash>=0)
    def opening(self,t,positives,excluded,skipped):
        barred={k for k,a in self.lots.items() if a.stopped(self.p[k][t].open)}
        for k in sorted(barred):
            self.sell(t,k,'gap')
        if positives is None:
            return
        eligible=[k for k in positives if k!=excluded]
        for k in sorted(set(self.lots).difference(eligible[:5])):
            self.sell(t,k,'rank')
            barred.add(k)
        if len(eligible)<6:
            return
        for k in eligible[:3]:
            if len(self.lots)>=3:
                break
            if k in barred or k in self.lots or (CLOCK[t].isoformat(),k)==skipped:
                continue
            self.buy(t,k)
    def close(self,t,final,month_end):
        self.days+=bool(self.lots)
        self.activity+=len(self.lots)
        self.most=max(self.most,len(self.lots))
        if not self.hold:
            for k in sorted(self.lots):
                if self.lots[k].stopped(self.p[k][t].low):
                    self.sell(t,k,'stop')
        if final:
            for k in sorted(self.lots):
                self.sell(t,k,'end')
        transfer=pay(self.capital,self.cash) if month_end and self.distribute else 0
        self.paid+=transfer
        self.check_cash-=transfer
        need(self.cash==self.check_cash>=0 and (not transfer or self.capital>=FUND))
        marked=self.cash+sum(a.value(self.p[k][t].close)[1] for k,a in self.lots.items())
        self.mark_draw.add(t,marked+self.paid)
        self.closed_draw.add(t,self.capital+self.paid)
        if month_end:
            self.months.append(Month(CLOCK[t].strftime('%Y-%m'),len(self.rows)-self.month_pos,self.realized-self.month_net,transfer,self.cash,self.capital,marked,len(self.lots)))
            self.month_pos=len(self.rows)
            self.month_net=self.realized
    def top(self):
        by_asset=defaultdict(int)
        for e in self.rows:
            by_asset[e.symbol]+=e.net
        if not by_asset:
            return '',0,None
        top=min(by_asset,key=lambda k:(-by_asset[k],k))
        return top,by_asset[top],max(self.rows,key=lambda e:e.net)
    def account(self):
        gross=sum(e.gross for e in self.rows)
        k,total,w=self.top()
        return (len(self.months),len(self.rows),sum(e.net>0 for e in self.rows),sum(e.reason in ('gap','stop') for e in self.rows),
                self.denied,sum(e.excess for e in self.rows),gross,gross-self.realized,self.realized,self.paid,self.cash,
                sum(m.net>0 for m in self.months),sum(m.net<0 for m in self.months),sum(m.net>=TARGET for m in self.months),
                sum(m.paid==TARGET for m in self.months),self.mark_draw.top,self.mark_draw.loss,self.closed_draw.loss,
                self.days,self.activity,k,total,w.seq if w else 0,w.net if w else 0)

def replay(p,jobs,bp,case,dates,excluded=None,skipped=None):
    a,b=dates
    need(a+7<=b<=NDAY)
    book=Book(p,bp,case)
    first_monday=a+(-CLOCK[a].weekday())%7
    for t in range(a,b):
        if not book.hold:
            book.opening(t,jobs.get(t) if t+7<=b else None,excluded,skipped)
        elif t==first_monday:
            for k in ('BTC','ETH','BNB'):
                book.buy(t,k)
        end=t==b-1
        book.close(t,end,end or CLOCK[t+1].month!=CLOCK[t].month)
    need(not book.lots and book.most<=3)
    need(book.cash+book.paid==FUND+sum(e.net for e in book.rows)==FUND+sum(m.net for m in book.months))
    need(book.paid==sum(m.paid for m in book.months))
    need(len(book.rows)==sum(m.sales for m in book.months))
    return book

def trials(p,jobs,bp,dates):
    keep=replay(p,jobs,bp,'keep',dates)
    top,_,sale=keep.top()
    yield 'keep',keep
    yield 'pay',replay(p,jobs,bp,'pay',dates)
    yield 'hold',replay(p,jobs,bp,'hold',dates)
    yield 'no_asset',replay(p,jobs,bp,'no_asset',dates,excluded=top or None)
    yield 'no_sale',replay(p,jobs,bp,'no_sale',dates,skipped=(sale.buy,sale.symbol) if sale else None)
