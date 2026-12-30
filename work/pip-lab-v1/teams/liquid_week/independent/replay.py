"""PIP-222 independent, sale-ledger reconstruction using exact rational operations."""
from collections import Counter
import csv,io,json
from math import floor
from fractions import Fraction as Q
from typing import NamedTuple
from archive import D,U,SOURCE,check,raw,date
from rank import select,signals

M = 10**6
INITIAL = 40_000*M
RANGES={'early':(date(2020,1,1),date(2023,12,31)),
        'later':(date(2024,1,1),date(2026,11,30))}
RULES=('liquid','matched','all','mid','hold','drop','skip','low','pay')
KEYS={
    'Weekly.csv':'case,day,certain,screen,target',
    'Sales.csv':'case,bought,sold,name,reason,debit,principal,gross,credit',
    'Daily.csv':'case,day,cash,open_debit,marked,paid,held',
    'Summary.csv':'case,sales,ordinary,wins,cost,net,cash,distributed,denials,excluded,skipped'
}

def limits():
    minimum = json.loads(raw(SOURCE/'Source.json'))['minimum']
    return {c:Q(minimum[c+'USDT'])*M for c in U}

def pack(header,rows):
    fd=io.StringIO(newline='')
    w=csv.writer(fd,lineterminator='\n')
    w.writerow(header.split(','))
    w.writerows(rows)
    return fd.getvalue().encode('ascii')

class Lot(NamedTuple):
    day:date
    price:Q
    budget:int
    basis:int

def debit_index(net_balance, rate):
    # Whole cents available for a ticket, inclusive of costs, then micro-USD principal.
    ticket = floor(Q(net_balance,M)*100*Q(31,400))*10_000
    return ticket,floor(ticket/(1+rate))

def sale_price(lot,rate,p):
    gross=floor(lot.basis*p/lot.price)
    return gross,floor(gross*(1-rate))

class Receipt(NamedTuple):
    case:str
    bought:date
    sold:date
    ticker:str
    kind:str
    spend:int
    principal:int
    gross:int
    credit:int

    @property
    def pnl(self):
        return self.credit-self.spend

    @property
    def cost(self):
        return self.spend-self.principal + self.gross-self.credit

class FrozenExit(Exception):
    pass

class Book:
    def __init__(self,panel,calendar,requirements,key,drop='',skip=()):
        win,bp,self.mode = key.split('/')
        self.key=key
        self.panel=panel
        self.start,self.end=RANGES[win]
        self.grid=calendar
        self.minimum=requirements
        self.drop=drop
        self.skip=skip
        self.rate=Q(int(bp),10_000)
        self.settled=INITIAL
        self.outside=0
        self.holdings={}
        self.history=[]
        self.triggers=[]
        self.sales=[]
        self.denials=[]
        self.buys=[]
        self.passive_started=False

    def free(self):
        return self.settled-sum(t.budget for t in self.holdings.values())

    def max_ticket(self,c):
        prev=self.panel[self.today-2*D][c]
        return floor(prev.volume*prev.low*M/100)

    def admitted(self,c,amount):
        return self.minimum[c]<=amount and amount+self.ordered[c]<=self.max_ticket(c)

    def buy(self,c):
        if self.skip==(self.today,c) or c in self.sold or c in self.holdings or len(self.holdings)==3:
            return
        cost,gross=debit_index(self.settled,self.rate)
        if self.free()<cost or not self.admitted(c,gross):
            self.denials.append((self.today,c))
            return
        self.ordered[c]+=gross
        self.holdings[c]=Lot(self.today,self.panel[self.today][c].open,cost,gross)
        self.buys.append((self.today,c,cost))

    def close(self,c,price,why):
        lot=self.holdings[c]
        gross,proceeds=sale_price(lot,self.rate,price)
        if not self.admitted(c,gross):
            raise FrozenExit(self.key,self.today.isoformat(),c,why,gross,self.ordered[c],self.max_ticket(c))
        event=Receipt(self.key,lot.day,self.today,c,why,lot.budget,lot.basis,gross,proceeds)
        self.settled += event.pnl
        self.ordered[c]+=gross
        self.sales.append(event)
        del self.holdings[c]
        self.sold.add(c)

    def stops(self,opening):
        for coin in sorted(self.holdings):
            obs=self.panel[self.today][coin]
            threshold=self.holdings[coin].price*Q(17,20)
            if opening:
                if obs.open<=threshold:
                    self.close(coin,obs.open,'gap')
            elif obs.low<=threshold:
                self.close(coin,obs.low if self.mode=='low' else threshold,'stop')

    def monday(self):
        if self.mode=='hold':
            if not self.passive_started:
                for c in ('BNB','BTC','ETH'):
                    self.buy(c)
                self.passive_started=True
            return
        rank=self.grid(self.today,self.drop)
        chosen=select(rank,self.mode)
        six=rank.midpoint if self.mode=='mid' else rank.conservative
        self.triggers.append((self.key,self.today,int(rank.certified),' '.join(six),
                               '-' if chosen is None else ' '.join(chosen)))
        if chosen is None:
            return
        for c in sorted(set(self.holdings).difference(chosen)):
            self.close(c,self.panel[self.today][c].open,'rotate')
        for c in chosen:
            self.buy(c)

    def eod(self):
        request=self.mode=='pay' and (self.today+D).month!=self.today.month
        take=min(max(0,self.settled-INITIAL),4_000*M,self.free()) if request else 0
        take -= take % 10_000
        self.settled-=take
        self.outside+=take
        check(0<=self.free()<=self.settled,'negative available cash')
        check(len(self.holdings)<=3 and set(self.holdings).isdisjoint(self.sold),'slot conflict')
        mark=self.free()+sum(sale_price(lot,self.rate,self.panel[self.today][c].close)[1]
                             for c,lot in self.holdings.items())
        self.history.append((self.key,self.today,self.free(),self.settled-self.free(),
                            mark,take,' '.join(sorted(self.holdings))))

    def advance(self,day):
        self.today=day
        self.ordered=Counter()
        self.sold=set()
        if self.mode!='hold':
            self.stops(True)
        if day.isoweekday()==1 and self.end-day>=6*D:
            self.monday()
        if self.mode!='hold':
            self.stops(False)
        if self.end==day:
            for coin in sorted(self.holdings):
                self.close(coin,self.panel[day][coin].close,'final')
        self.eod()

    def run(self):
        for i in range((self.end-self.start).days+1):
            self.advance(self.start+i*D)
        pnl=sum(r.pnl for r in self.sales)
        check(len(self.sales)==len(self.buys) and not self.holdings,'missing sale')
        check(self.free()==INITIAL+pnl-self.outside,'final cash')
        self.summary=(self.key,len(self.sales),sum(r.kind!='final' for r in self.sales),
                      sum(r.pnl>0 for r in self.sales),sum(r.cost for r in self.sales),pnl,
                      self.free(),self.outside,len(self.denials),self.drop,' '.join(map(str,self.skip)))
        return self

    def omissions(self):
        net=Counter()
        for r in self.sales:
            net[r.ticker]+=r.pnl
        top=min(net,key=lambda c:(-net[c],c))
        best=min(self.sales,key=lambda r:(-r.pnl,r.bought,r.ticker))
        return top,(best.bought,best.ticker)

def run_all(panel):
    grid=signals(panel)
    minimum=limits()
    output={k:[] for k in KEYS}
    books=[]
    for win in RANGES:
        for bp in (20,50):
            for strategy in RULES:
                code=f'{win}/{bp}/{strategy}'
                current=Book(panel,grid,minimum,code,drop if strategy=='drop' else '',
                             skip if strategy=='skip' else ()).run()
                if strategy=='liquid':
                    drop,skip=current.omissions()
                output['Weekly.csv'].extend(current.triggers)
                output['Daily.csv'].extend(current.history)
                output['Sales.csv'].extend(current.sales)
                output['Summary.csv'].append(current.summary)
                books.append(current)
    return books,{k:pack(KEYS[k],rows) for k,rows in output.items()}
