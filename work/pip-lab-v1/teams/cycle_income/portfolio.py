"""A spot-only daily replay with exact integer accounting."""
from __future__ import annotations
from dataclasses import dataclass
from collections import Counter
from fractions import Fraction
from archive import DAY, CENT, MONEY, GOAL, START, SCALE, require, date, END, SYMS

BP=(20,50)
PRIMARY={"early":(date(2020,1,1),date(2023,12,31)),
         "later":(date(2024,1,1),END),"full":(date(2020,1,1),END)}
FRESH={f"{y}-{m:02}":(date(y,m,1),date(y+1,m,1)-DAY)
       for y in range(2020,2026) for m in range(1,13)}
CASES=("keep","pay","hold","no_asset","no_sale")
PASSIVE=("BTC","ETH","BNB")
PREFIX="period bp case ".split()
HEAD={
    "Accounts":PREFIX+"months sales wins stops denied excess gross cost net paid end_cash up down hits full_paid peak worst settled_worst held_days lot_days best_symbol best_total best_seq best_net".split(),
    "Sales":PREFIX+"seq symbol buy sell reason debit gross credit net excess".split(),
    "Months":PREFIX+"month sales net paid free settled marked lots".split(),
    "Daily":PREFIX+"date active lots cash settled marked paid paid_total peak draw settled_peak settled_draw".split(),
    "Limits":PREFIX+"date name side debit open_e8 lagged_qty_e8 occurrences reason".split(),
    "Votes":PREFIX+"date known rising entry_list held".split(),
    "Details":PREFIX+"reviews min_ticket max_ticket peak_slots peak_from trough recovery marked_ppm settled_ppm draw_marked draw_settled most_paid_streak most_hit_streak mean_net_micro target shortfall first_sale_excess first_sale_excess_day peak_settled worst_month worst_net best_month best_month_net chosen_exclusion chosen_skip end_before_best end_before_asset".split(),
}

@dataclass(frozen=True)
class Lot:
    bought:date
    entry:int
    debit:int

def new_ticket(capital):
    return capital*775//(10_000*CENT)*CENT

def over(lot,rate,vol,times=1):
    # D_micro / 1e6 × (10000−rate)/1e4 × 1e8 / O_e8  vs V_e8 / 1e10.
    return times*lot.debit*(10000-rate)*SCALE>lot.entry*vol

def sold_values(lot,rate,exit_times100):
    # Encoded exit E8 × 100 avoids rounding a stop below the E8 price increment.
    numerator=lot.debit*exit_times100
    denominator=lot.entry*100
    gross=numerator//denominator
    credit=numerator*(10000-rate)**2//(denominator*100_000_000)
    return credit,gross-lot.debit

def payout(cash,capital):
    return max(0,min(GOAL,cash,capital-START))//CENT*CENT

def ranks(data,dt,symbols):
    last=dt-2*DAY
    prior=dt-30*DAY
    scored=[(-Fraction(data[s][last].cl,data[s][prior].cl),s)
            for s in symbols if data[s][last].cl>data[s][prior].cl]
    return [s for _score,s in sorted(scored)]

def streak(flags):
    longest=active=0
    for yes in flags:
        active=active+1 if yes else 0
        longest=max(longest,active)
    return longest

class Watermark:
    def __init__(self):
        self.peak=START
        self.when="start"
        self.draw=0
        self.num=0
        self.base=START
        self.start=self.end=self.recovery=""
    def step(self,stamp,v):
        if v>=self.peak:self.peak=v;self.when=stamp
        dd=self.peak-v
        self.draw=max(dd,self.draw)
        if self.num*self.peak<dd*self.base:
            self.start=self.when;self.end=stamp
            self.num=dd;self.base=self.peak;self.recovery=""
        elif self.num and v>=self.base and not self.recovery:
            self.recovery=stamp
        return self.peak,dd
    @property
    def ppm(self):return self.num*MONEY//self.base

class Book:
    def __init__(self,data,period,bp,case,window,exclude="",suppress=None):
        self.data=data
        self.key=[period,bp,case]
        self.period,self.bp,self.case=self.key
        self.hold=case=="hold";self.pay=case=="pay"
        self.start,self.end=window
        self.symbols=[s for s in SYMS if s!=exclude]
        self.exclude,self.suppress=exclude,suppress
        require(not (exclude and suppress),"one independent removal")
        self.free=START;self.cap=START;self.paid=0
        self.total_gain=0;self.total_gross=0
        self.held=0;self.lotdays=0;self.peak_slots=0
        self.amounts=[]
        self.sales=[];self.months=[];self.daily=[];self.votes=[];self.alerts=[]
        self.lots={}
        self.by_asset=Counter()
        self.month_count=self.monthly=0
        self.wins=self.stops=self.denied=self.excess=0
        self.mark=Watermark();self.closed=Watermark()
        self.first_bad_seq=0
        self.first_bad_day=""
        self.code=case

    def flag(self,s,lot,vol,side,occurrences,why):
        self.alerts.append(self.key+[self.day,s,side,lot.debit,lot.entry,vol,occurrences,why])

    def buy(self,s):
        require(len(self.lots)<3 and s not in self.lots and s not in self.finished,"purchase order")
        if self.suppress==(self.day,s):return
        debit=new_ticket(self.cap)
        lot=Lot(self.day,self.data[s][self.day].op,debit)
        vol=self.data[s][self.day-2*DAY].vol
        reason="cash" if not 0<debit<=self.free else "volume" if over(lot,self.bp,vol) else None
        if reason:
            self.denied+=1
            self.flag(s,lot,vol,"buy",1,reason)
            return
        self.amounts.append(debit);self.lots[s]=lot;self.free-=debit
    def sell(self,s,px100,reason):
        lot=self.lots.pop(s)
        require(s not in self.finished,"repeat sale")
        self.finished.add(s)
        vol=self.data[s][self.day-2*DAY].vol
        times=1+int(self.day==lot.bought)
        bad=int(over(lot,self.bp,vol,times))
        seq=len(self.sales)+1
        if bad:
            if not self.excess:self.first_bad_seq,self.first_bad_day=seq,self.day
            self.excess+=1;self.flag(s,lot,vol,"sell",times,"volume")
        credit,gross=sold_values(lot,self.bp,px100)
        net=credit-lot.debit
        require(gross>=net and credit>=0,"sale proceeds")
        self.sales.append(self.key+[seq,s,lot.bought,self.day,reason,lot.debit,gross,credit,net,bad])
        self.by_asset[s]+=net
        self.free+=credit;self.cap+=net;self.total_gain+=net;self.total_gross+=gross
        self.wins+=net>0;self.stops+=reason in ("gap","stop")
        self.monthly+=net;self.month_count+=1

    def active_open(self):
        d=self.day
        for s in sorted(self.lots):
            price=self.data[s][d].op
            if 100*price<=85*self.lots[s].entry:self.sell(s,100*price,"gap")
        if d.weekday()!=0 or (self.end-d).days<6:return
        rising=ranks(self.data,d,self.symbols)
        for s in sorted(self.lots):
            if s not in rising[:5]:self.sell(s,100*self.data[s][d].op,"rank")
        if len(rising)>=6:
            for s in rising[:3]:
                if len(self.lots)==3:break
                if s not in self.lots and s not in self.finished:self.buy(s)
        self.votes.append(self.key+[d,d-2*DAY,len(rising)," ".join(rising[:3])," ".join(sorted(self.lots))])

    def action(self,d):
        self.day=d;self.finished=set()
        if not self.hold:self.active_open()
        elif d.weekday()==0 and (d-self.start).days<7:
            for s in PASSIVE:self.buy(s)
        count=len(self.lots)
        self.held+=count>0;self.lotdays+=count;self.peak_slots=max(self.peak_slots,count)
        if not self.hold:
            for s in sorted(self.lots):
                threshold=85*self.lots[s].entry
                if 100*self.data[s][d].low<=threshold:self.sell(s,threshold,"stop")
        if d==self.end:
            for s in sorted(self.lots):self.sell(s,100*self.data[s][d].cl,"end")
        close=(d+DAY).day==1
        cashout=payout(self.free,self.cap) if self.pay and close else 0
        self.free-=cashout;self.cap-=cashout;self.paid+=cashout
        require(self.free>=0 and self.cap==self.free+sum(l.debit for l in self.lots.values()),"wallet identity")
        require(self.cap+self.paid==START+self.total_gain,"paid identity")
        if cashout:require(self.cap>=START and cashout<=GOAL and cashout%CENT==0,"payout boundary")
        marked=self.free+sum(sold_values(l,self.bp,100*self.data[s][d].cl)[0]for s,l in self.lots.items())
        peak,dd=self.mark.step(d,marked+self.paid)
        p2,d2=self.closed.step(d,self.cap+self.paid)
        if self.period in PRIMARY:
            self.daily.append(self.key+[d,count,len(self.lots),self.free,self.cap,marked,cashout,self.paid,peak,dd,p2,d2])
        if close:
            self.months.append(self.key+[d.isoformat()[:7],self.month_count,self.monthly,cashout,self.free,self.cap,marked,len(self.lots)])
            self.month_count=self.monthly=0

    def finish(self):
        require(not self.lots and len(self.sales)==len(self.amounts) and self.cap==self.free,"unsettled")
        require(self.total_gain==sum(self.by_asset.values())==sum(m[5]for m in self.months),"settlement dates")
        require(self.paid==sum(m[6]for m in self.months),"payment dates")
        self.best_asset=min(self.by_asset,key=lambda k:(-self.by_asset[k],k),default="")
        best_total=self.by_asset[self.best_asset]
        best=max(self.sales,key=lambda s:s[11],default=None)
        self.skip=(best[5],best[4]) if best else None
        high=best[11] if best else 0
        seq=best[3]if best else 0
        up=sum(m[5]>0 for m in self.months)
        down=sum(m[5]<0 for m in self.months)
        hits=sum(m[5]>=GOAL for m in self.months)
        paid=sum(m[6]==GOAL for m in self.months)
        self.account=self.key+[len(self.months),len(self.sales),self.wins,self.stops,self.denied,self.excess,
           self.total_gross,self.total_gross-self.total_gain,self.total_gain,self.paid,self.free,up,down,hits,paid,
           self.mark.peak,self.mark.draw,self.closed.draw,self.held,self.lotdays,self.best_asset,best_total,seq,high]
        top=max(self.months,key=lambda m:m[5])
        low=min(self.months,key=lambda m:m[5])
        target=len(self.months)*GOAL
        self.info=self.key+[len(self.votes),min(self.amounts,default=0),max(self.amounts,default=0),self.peak_slots,
          self.mark.start,self.mark.end,self.mark.recovery,self.mark.ppm,self.closed.ppm,self.mark.num,self.closed.num,
          streak(m[6]==GOAL for m in self.months),streak(m[5]>=GOAL for m in self.months),
          self.total_gain//len(self.months),target,target-self.total_gain,self.first_bad_seq,self.first_bad_day,
          self.closed.peak,low[3],low[5],top[3],top[5],self.exclude,
          "" if self.suppress is None else str(self.suppress[0])+" "+self.suppress[1],
          self.cap+self.paid-max(high,0),self.cap+self.paid-max(best_total,0)]
        return self

    def calculate(self):
        d=self.start
        while d<=self.end:
            self.action(d)
            d+=DAY
        return self.finish()
