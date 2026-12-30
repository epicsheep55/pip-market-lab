"""Independent calculations on a single hypothetical dollar balance."""
from collections import defaultdict
import csv
from datetime import date
from decimal import Decimal as D, localcontext, ROUND_FLOOR
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2]/"multi_asset/Adjusted.csv"
ARCHIVE = "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
PLAN = "6ca1379ce40ebc8d818a4c7c8907d8c15c4ec626ea0596cbf0b1e49259d17d64"
FIRMS = ("COST","GOOGL","JNJ","JPM","KO","NVDA","WMT","XOM")
INITIAL = D("40000")


def require(ok, label):
    if not ok:
        raise AssertionError(label)


def quote(s):
    price = D(s)
    require(price.is_finite() and price>0,"missing adjusted value")
    return price


def calendar(symbols):
    require(sha256(SOURCE.read_bytes()).hexdigest()==ARCHIVE,"source changed")
    monthly = defaultdict(list)
    previous = None
    with SOURCE.open(encoding="ascii",newline="") as rows:
        for record in csv.DictReader(rows):
            day = date.fromisoformat(record["Date"])
            if day >= date(2026,7,1):
                break
            require(day.weekday()<5 and (previous is None or day>previous),"calendar")
            monthly[record["Date"][:7]].append((record["Date"],{k:quote(record[k]) for k in symbols}))
            previous = day
    labels = list(monthly)
    require(labels[0]=="2014-12" and labels[-1]=="2026-06" and len(labels)==139,"months")
    for i,label in enumerate(labels):
        require(label==f"{2014+(11+i)//12}-{(11+i)%12+1:02d}", "month sequence")
    return list(monthly.values())


def shock(base, group):
    """Use exact rational price relatives. The two minus-ones cancel."""
    maximum = dict.fromkeys(FIRMS,Fraction())
    previous = base
    for _,mark in group:
        benchmark = Fraction(mark["SPY"])/Fraction(previous["SPY"])
        for symbol in FIRMS:
            gap = abs(Fraction(mark[symbol])/Fraction(previous[symbol])-benchmark)
            maximum[symbol]=max(maximum[symbol],gap)
        previous=mark
    return maximum


def omissions(scores):
    require(len(scores)==12,"need twelve complete months")
    return [x for x in FIRMS if all(scores[-1][x]>month[x] for month in scores[:-1])]


def decisions(months):
    # Never supply a return from the transaction month to the rule.
    scores=[]
    result=[]
    for t in range(1,len(months)-1):
        scores.append(shock(months[t-1][-1][1],months[t]))
        if len(scores)>=12:
            result.append(dict(month=months[t+1][0][0][:7],first_base=months[t-12][-1][0],
                               signal_end=months[t][-1][0],out=omissions(scores[-12:])))
    return result


def targets(rule, omit):
    rule,_,removed=rule.partition("_minus_")
    if rule=="cash":
        return {}
    if rule=="spy":
        return {"SPY":D(1)}
    require(rule in ("equal","filter"),"unknown comparator")
    result = {k:D("0.025") for k in FIRMS if k!=removed and (rule=="equal" or k not in omit)}
    result["SPY"]=D("0.8")
    return result


def money(v):
    return format(v.quantize(D("0.000000000001")),"f")


class Account:
    def __init__(self,basis):
        self.cash=INITIAL
        self.paid=D(0)
        self.units={}
        self.rate=D(basis)/10000
        self.fixed=D("0.35") if basis==1 else D(1)
        self.high=INITIAL
        self.maxdrop=D(0)
        self.close=INITIAL
        self.illiquid=False
        self.totals=dict(buys=0,sales=0,closures=0,fees=D(0),turnover=D(0))

    def equity(self,mark):
        return self.cash+sum((q*mark[s] for s,q in self.units.items()),D(0))

    def liquidation(self,mark):
        return self.cash + sum((q*mark[s]*(1-self.rate)-self.fixed for s,q in self.units.items()),D(0))

    def ticket(self,side,gross):
        require(gross>0,"nonpositive order")
        fee=self.fixed+self.rate*gross
        self.cash+=gross-fee if side=="sales" else -gross-fee
        self.totals["fees"]+=fee
        self.totals["turnover"]+=gross
        self.totals[side]+=1
        require(self.cash>=D("-1e-40"),"borrowed funds")
        if self.cash<0:
            self.cash=D(0)

    def sell(self,mark,w):
        before=self.totals["sales"]
        basis=self.equity(mark)
        for s in sorted(self.units):
            gross=mark[s]*self.units[s]
            if s not in w:
                self.ticket("sales",gross)
                del self.units[s]
                self.totals["closures"]+=1
            else:
                goal=basis*w[s]
                if gross-goal>=25:
                    self.ticket("sales",gross-goal)
                    self.units[s]=goal/mark[s]
        return self.totals["sales"]>before

    def buy(self,mark,w):
        basis=self.equity(mark)
        demand={s:basis*x-mark[s]*self.units.get(s,0) for s,x in w.items()}
        qualified={s:v for s,v in demand.items() if v>=25}
        spendable=(self.cash-self.fixed*len(qualified))/(1+self.rate)
        if not qualified or spendable<=0:
            return
        intended=sum(qualified.values())
        for s,v in sorted(qualified.items()):
            gross=v if spendable>=intended else v*spendable/intended
            self.ticket("buys",gross)
            self.units[s]=self.units.get(s,0)+gross/mark[s]

    def step(self,days,w,pay,last):
        before=self.totals.copy()
        paid=self.paid
        opening=self.close
        require(len(days)>=4,"incomplete month")
        sold=self.sell(days[0][1],w)
        purchase=3 if sold or self.illiquid else 0
        self.illiquid=False
        for i,(_,mark) in enumerate(days):
            if i==purchase:
                self.buy(mark,w)
            available=self.liquidation(mark)
            if i==len(days)-1 and (pay or last):
                self.illiquid=self.sell(mark,{})
                require(abs(self.cash-available)<D("1e-40"),"exit fee booked twice")
                if pay:
                    payout=min(D(4000),max(D(0),self.cash-INITIAL))
                    payout=payout.quantize(D("0.01"),rounding=ROUND_FLOOR)
                    self.paid+=payout
                    self.cash-=payout
                available=self.cash
            economic=available+self.paid
            self.high=max(self.high,economic)
            self.maxdrop=max(self.maxdrop,(self.high-economic)/self.high)
            self.close=available
        delta={k:v-before[k] for k,v in self.totals.items()}
        return dict(month=days[0][0][:7],opening=opening,closing=self.close,payout=self.paid-paid,
                    gain=self.close-opening+self.paid-paid,drawdown=self.maxdrop,**delta)


def encode(row):
    return {k:money(v) if isinstance(v,D) else v for k,v in row.items()}


def simulate(rule,period,mode,basis,dates,schedule,detail):
    require(dates and len(dates)==len(schedule),"window length")
    account=Account(basis)
    rows=[]
    for k,(group,decision) in enumerate(zip(dates,schedule)):
        require(group[0][0][:7]==decision["month"] and decision["signal_end"]<group[0][0],"clock")
        w=targets(rule,decision["out"])
        require(sum(w.values())<=1,"overweight")
        rows.append(account.step(group,w,mode=="pay",k==len(dates)-1))
    total=account.cash+account.paid-INITIAL
    require(not account.units and abs(sum(m["gain"] for m in rows)-total)<D("1e-40"),"cash bridge")
    require(account.totals["closures"]<=account.totals["sales"],"closures")
    return dict(**encode(dict(rule=rule,period=period,mode=mode,basis=basis,cash=account.cash,
                        payout=account.paid,gain=total,drawdown=account.maxdrop,**account.totals)),
                months=[encode(r) for r in rows] if detail else [])


def synthetic():
    base=dict.fromkeys(FIRMS+("SPY",),D(100))
    moved=dict(base,SPY=D(101),COST=D(98))
    score=shock(base,[("first",moved),("second",moved)])
    require(score["COST"]==Fraction(3,100),"first close included")
    historical=dict.fromkeys(FIRMS,Fraction(1,100))
    require(omissions([historical]*11+[score])==["COST"],"strict inequality")
    require(omissions([score]+[historical]*10+[score])==[],"tie")
    require(sum(targets("filter_minus_COST",["XOM"]).values())==D(".95"),"cash retained")
    account=Account(5)
    account.cash=D("11")
    account.buy(base,{"COST":D("0.025")})
    require(not account.units,"minimum applies before scaling")
    account.units["SPY"]=D("399.89")
    account.buy(base,{"COST":D("0.025")})
    require(account.units["COST"]*100<25 and account.totals["fees"]>1,"small scaled ticket")
    account.sell(base,{})
    require(not account.units and account.totals["closures"]==2,"full small exit")
    days = [(f"2018-01-0{i}",base) for i in (2,3,4,5)]
    for bp in (1,5,20):
        account=Account(bp)
        account.step(days,{"SPY":D(1)},False,True)
        closed=(INITIAL-account.fixed)*(1-account.rate)/(1+account.rate)-account.fixed
        require(abs(closed-account.cash)<D("1e-40"),"round trip charges")


def check():
    require(sha256((HERE.parent/"Plan.md").read_bytes()).hexdigest()==PLAN,"plan changed")
    with localcontext() as context:
        context.prec=72
        synthetic()
        all_groups=calendar(FIRMS+("SPY",))
        dates=all_groups[13:]
        schedule=decisions(all_groups)
        require(len(dates)==len(schedule)==126,"decision count")
        require(schedule[0]["first_base"]=="2014-12-31" and schedule[0]["signal_end"]=="2015-12-31"
                and dates[0][0][0]=="2016-01-04","first window")
        require(decisions(all_groups[:14])==schedule[:1],"first window lookahead")
        runs=[]
        for rule in ("filter","equal","spy","cash"):
            for bp in (1,5,20):
                runs.append(simulate(rule,"full","retain",bp,dates,schedule,True))
            runs.append(simulate(rule,"full","pay",5,dates,schedule,True))
            for period,i,j in (("early",0,60),("late",60,126)):
                runs.append(simulate(rule,period,"retain",5,dates[i:j],schedule[i:j],True))
            for i in range(115):
                runs.append(simulate(rule,schedule[i]["month"],"retain",5,dates[i:i+12],schedule[i:i+12],False))
            if rule in ("filter","equal"):
                for name in FIRMS:
                    runs.append(simulate(rule+"_minus_"+name,"full","retain",5,dates,schedule,False))
        require(len(runs)==500,"account count")
        return dict(decisions=schedule,runs=runs)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
