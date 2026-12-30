"""Deterministic daily replay using known opens, stops and scheduled closes."""
from collections import Counter
from typing import NamedTuple
from datetime import date
from market import (require,DOLLAR,START,TARGET,CENT,NAMES,DAY,weekly,approved,choices,WINDOWS)

class Lot(NamedTuple):
    bought:date
    name:str
    entry:int
    debit:int
    principal:int

class Sale(NamedTuple):
    case:str
    bought:date
    sold:date
    name:str
    reason:str
    debit:int
    principal:int
    gross:int
    credit:int

    @property
    def net(self):return self.credit-self.debit
    @property
    def cost(self):return self.debit-self.principal+self.gross-self.credit

class Daily(NamedTuple):
    case:str
    day:date
    cash:int
    open_debit:int
    marked:int
    paid:int
    held:str

    @property
    def settled(self):return self.cash+self.open_debit

class Weekly(NamedTuple):
    case:str
    day:date
    certain:int
    screen:str
    target:str

class Summary(NamedTuple):
    case:str
    sales:int
    ordinary:int
    wins:int
    cost:int
    net:int
    cash:int
    distributed:int
    denials:int
    excluded:str
    skipped:str

class Denied(NamedTuple):
    case:str
    day:date
    name:str
    reason:str

class Blocked(Exception):
    def __init__(self,case,day,name,reason):
        self.spec=(case,day,name,reason)
        super().__init__(case,day,name,reason)

def entry(settled,bp):
    debit=(settled*775//(10000*CENT))*CENT
    return debit,debit*10000//(10000+bp)

def sale(lot,bp,px):
    gross=(lot.principal*px//lot.entry if px is not None else lot.principal*85//100)
    return gross,gross*(10000-bp)//10000

def distribution(cash,open_debit):
    return max(0,min(TARGET,cash,cash+open_debit-START)//CENT*CENT)

class Book:
    def __init__(self,case,market,minimum,reviews,excluded='',skipped=''):
        self.case=case
        self.window,cost,self.mode=case.split('/')
        self.bp=int(cost)
        self.prices,self.minimum,self.reviews=market,minimum,reviews
        self.lots={}
        self.funds=START
        self.accum=0
        self.paid=0
        self.days=[]
        self.schedule=[]
        self.sales=[]
        self.denied=[]
        self.drop=excluded
        self.skip=skipped
        self.weekly_days=tuple(weekly(*WINDOWS[self.window]))
        self.passive=self.mode=='hold'

    def debit(self):return sum(o.debit for o in self.lots.values())

    def buy(self,n):
        require(n not in self.lots and n not in self.sold and len(self.lots)<3,'slot')
        if self.skip==str(self.day)+' '+n:return
        debit,principal=entry(self.funds+self.debit(),self.bp)
        reason=('cash' if debit>self.funds else
                approved(principal,n,self.prices[n][self.day-2*DAY],self.minimum))
        if reason:
            self.denied.append(Denied(self.case,self.day,n,reason))
            return
        self.lots[n]=Lot(self.day,n,self.prices[n][self.day].o,debit,principal)
        self.funds-=debit
        require(self.funds>=0,'loan')

    def sell(self,n,why,price):
        lot=self.lots[n]
        gross,credit=sale(lot,self.bp,price)
        fault=approved(gross,n,self.prices[n][self.day-2*DAY],self.minimum,
                       lot.principal if self.day==lot.bought else 0)
        if fault:raise Blocked(self.case,self.day,n,fault)
        require(n not in self.sold,'extra sale')
        del self.lots[n]
        self.sold.add(n)
        self.funds+=credit
        row=Sale(self.case,lot.bought,self.day,n,why,lot.debit,lot.principal,gross,credit)
        self.sales.append(row)
        self.accum+=row.net

    def review(self):
        obs=self.reviews[self.day]
        safe,top,targets=choices(obs,self.mode,self.drop)
        orders='-' if targets is None else ' '.join(targets)
        self.schedule.append(Weekly(self.case,self.day,int(safe),' '.join(top),orders))
        if targets is None:return
        for n in sorted(set(self.lots)-set(targets)):
            self.sell(n,'rotate',self.prices[n][self.day].o)
        for n in targets:
            if n not in self.sold and n not in self.lots:self.buy(n)

    def today(self,d,review,last,first):
        self.day=d
        self.sold=set()
        if self.passive:
            if first:
                for n in ('BNB','BTC','ETH'):self.buy(n)
        else:
            for n in sorted(self.lots):
                px=self.prices[n][d].o
                if px*100<=self.lots[n].entry*85:self.sell(n,'gap',px)
            if review:self.review()
            for n in sorted(self.lots):
                low=self.prices[n][d].l
                if low*100<=self.lots[n].entry*85:self.sell(n,'stop',low if self.mode=='low'else None)
        if last:
            for n in sorted(self.lots):
                self.sell(n,'final',self.prices[n][d].c)
        onbook=self.debit()
        payment=0
        if self.mode=='pay' and (d+DAY).day==1:
            payment=distribution(self.funds,onbook)
            self.funds-=payment
            self.paid+=payment
        marked=self.funds+sum(sale(self.lots[n],self.bp,self.prices[n][d].c)[1]for n in self.lots)
        self.days.append(Daily(self.case,d,self.funds,onbook,marked,payment,' '.join(sorted(self.lots))))
        require(self.funds+onbook==START+self.accum-self.paid and
                self.funds>=0 and self.drop not in self.lots and len(self.lots)<=3,'funding')

    def run(self):
        d,end=WINDOWS[self.window]
        weekly_set=set(self.weekly_days)
        while d<=end:
            self.today(d,d in weekly_set,d==end,d==self.weekly_days[0])
            d+=DAY
        require(not self.lots and self.funds+self.paid==START+sum(t.net for t in self.sales),'liquidation')
        if self.skip:
            require(all(str(t.bought)+' '+t.name!=self.skip for t in self.sales),'skip')
        self.summary=Summary(self.case,len(self.sales),sum(t.reason!='final'for t in self.sales),
                             sum(t.net>0 for t in self.sales),sum(t.cost for t in self.sales),self.accum,
                             self.funds,self.paid,len(self.denied),self.drop,self.skip)
        return self

def removals(book):
    totals=Counter({n:0 for n in NAMES})
    for t in book.sales:totals[t.name]+=t.net
    winner=min(totals,key=lambda n:(-totals[n],n))
    strongest=min(book.sales,key=lambda x:(-x.net,x.bought,x.name))
    return winner,str(strongest.bought)+' '+strongest.name
