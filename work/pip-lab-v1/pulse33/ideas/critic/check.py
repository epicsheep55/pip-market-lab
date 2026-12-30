"""Independent private research replay. No external requests or actual orders."""
from datetime import date
from decimal import Decimal as D, localcontext
from fractions import Fraction
from hashlib import sha256
from io import StringIO
from itertools import combinations
from pathlib import Path
import csv
import json


HERE=Path(__file__).resolve().parent
CONTRACT="25eacf66798ad85f5db722012cd1af975622bafc6b4d33a6fc60f839915fe193"
PLAN="43cd9189fb2c0ba5bec0b2cc3b6638ca2e14eaa13f70939eb2644caeaa931406"
ARCHIVE="09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
SECTORS=("XLB","XLE","XLF","XLI","XLK","XLP","XLU","XLV","XLY")
SUBSETS=tuple(combinations(range(9),4))
UNIT=10**12
PRICING={"standard":(D(1),D("0.0005"),D(25)),
         "stress":(D(1),D("0.002"),D(25)),
         "fractional":(D(0),D("0.0005"),D("0.25"))}


def require(test,label):
    if not test:
        raise ValueError(label)


def price(value):
    require(type(value) is str and value.strip()==value and value,"missing price")
    try:
        x=D(value)
    except ArithmeticError:
        raise ValueError("invalid price") from None
    require(x.is_finite() and x>0,"invalid price")
    return x


def invalid(call,*args):
    try:
        call(*args)
    except ValueError:
        return
    raise AssertionError("accepted unavailable input")


def quotes_test():
    for bad in (None,"","-3","0","NaN","Infinity",False," 3","absent"):
        invalid(price,bad)
    require(price("100.25")==D("100.25"),"quote precision")


def one_day(earlier,later):
    return tuple(round(UNIT*(Fraction(later[s])/Fraction(earlier[s])-1)) for s in SECTORS)


def choose(days):
    require(len(days)==252 and all(len(d)==9 for d in days),"short lookback")
    def worst(subset):
        a,b,c,d=subset
        return min(day[a]+day[b]+day[c]+day[d] for day in days)
    # combinations are lexicographic, max returns the first tie.
    return [SECTORS[i] for i in max(SUBSETS,key=worst)]


def make_signals(daily):
    # Append a return only after checking for a new month. In particular
    # the fill date cannot influence its own subset.
    series=[]
    decisions=[]
    groups=[]
    for i,(day,marks) in enumerate(daily):
        if i:
            old,prev=daily[i-1]
            if day[:7]!=old[:7] and day>="2016-01-01":
                decisions.append(dict(month=day[:7],signal_end=old,selected=choose(series[-252:])))
                groups.append([])
            series.append(one_day(prev,marks))
        if day>="2016-01-01":
            groups[-1].append((day,marks))
    return decisions,groups


def ledger(capital,cost,rule,period,decisions,groups):
    fixed,rate,minimum=PRICING[cost]
    cash=D(capital)
    holdings={}
    peak=cash
    dd=D(0)
    previous=None
    history=[]
    totals={"buys":0,"sales":0,"closures":0,"turnover":D(0),"fees":D(0)}

    def trade(gross,purchase):
        nonlocal cash
        require(gross>0,"nonpositive fill")
        fee=fixed+rate*gross
        totals["fees"]+=fee
        totals["turnover"]+=gross
        totals["buys" if purchase else "sales"]+=1
        cash+=(-gross if purchase else gross)-fee
        require(cash>D("-1e-40"),"overdraft")
        if cash<0:
            cash=D(0)

    def sell_all(s):
        trade(holdings.pop(s),False)
        totals["closures"]+=1

    def equivalent():
        return cash+sum(holdings.values())*(1-rate)-fixed*len(holdings)

    def encode(data):
        return {k:format(v.quantize(D("1e-12")),"f") if isinstance(v,D) else v for k,v in data.items()}

    require(len(decisions)==len(groups)>0,"empty or shifted window")
    for i,group in enumerate(groups):
        pick=decisions[i]
        require(len(group)>=4 and pick["month"]==group[0][0][:7] and
                pick["signal_end"]<group[0][0],"entry date")
        names={"strategy":pick["selected"],"equal":SECTORS,"spy":("SPY",),"cash":()}[rule]
        prior=totals.copy()
        buy_idx=0
        for k,(_,mark) in enumerate(group):
            if previous is not None:
                for s in holdings:
                    holdings[s]=holdings[s]*mark[s]/previous[s]
            previous=mark
            if k==0 and holdings:
                target=(cash+sum(holdings.values()))/len(names) if names else D(0)
                for s in sorted(holdings):
                    if s not in names:
                        sell_all(s)
                    elif holdings[s]-target>=minimum:
                        trade(holdings[s]-target,False)
                        holdings[s]=target
                if totals["sales"]>prior["sales"]:
                    buy_idx=3
            if k==buy_idx and names:
                target=(cash+sum(holdings.values()))/len(names)
                need={s:target-holdings.get(s,0) for s in names}
                orders={s:x for s,x in need.items() if x>=minimum}
                gross_limit=(cash-len(orders)*fixed)/(1+rate)
                if orders and gross_limit>0:
                    required=sum(orders.values())
                    for s,x in sorted(orders.items()):
                        gross=x if gross_limit>=required else x*gross_limit/required
                        trade(gross,True)
                        holdings[s]=holdings.get(s,0)+gross
                    if gross_limit<=required:
                        # The constrained allocation exhausts exactly cash less
                        # fixed charges and the proportional fee. Eliminate only
                        # the known rounding residue of this identity.
                        require(abs(cash)<D("1e-40"),"scaled allocation imbalance")
                        cash=D(0)
            net=equivalent()
            if i==len(groups)-1 and k==len(group)-1:
                for s in sorted(holdings):
                    sell_all(s)
                require(abs(net-cash)<D("1e-40"),"final fees")
                net=cash
            peak=max(peak,net)
            dd=max(dd,(peak-net)/peak)
        delta={name:value-prior[name] for name,value in totals.items()}
        history.append(encode(dict(month=pick["month"],closing=net,drawdown=dd,**delta)))
    require(not holdings,"unfinished positions")
    return encode(dict(capital=capital,rule=rule,cost=cost,period=period,cash=cash,drawdown=dd,
                       monthly=history,**totals))


def synthetic():
    quotes_test()
    base=dict.fromkeys(SECTORS+("SPY",),D(1))
    half=dict(base,XLB=D("1.0000000000005"),XLE=D("1.0000000000015"),
              XLF=D(".9999999999995"),XLI=D(".9999999999985"))
    require(one_day(base,half)[:4]==(0,2,0,-2),"ties to even")
    blank=[(0,)*9]*252
    require(choose(blank)==list(SECTORS[:4]),"alphabetic tie")
    invalid(choose,blank[1:])
    require(choose([(-1,)*5+(0,)*4]+blank[1:])==list(SECTORS[-4:]),"oldest day")
    days1=[("2016-01-0"+str(i),base) for i in (4,5,6,7)]
    days2=[("2016-02-0"+str(i),base) for i in (1,2,3,4)]
    signals=[dict(month="2016-01",signal_end="2015-12-31",selected=SECTORS[:4]),
             dict(month="2016-02",signal_end="2016-01-29",selected=SECTORS[-4:])]
    invalid(ledger,40000,"standard","strategy","full",
            [dict(signals[0],signal_end="2016-01-04")],[days1])
    for capital,cost in ((40000,"standard"),(40000,"stress"),(8,"fractional"),(8,"standard")):
        res=ledger(capital,cost,"strategy","full",signals[:1],[days1])
        fixed,rate,minimum=PRICING[cost]
        expected=D(capital)
        if capital/4>=minimum:
            expected=(capital-4*fixed)*(1-rate)/(1+rate)-4*fixed
        require(abs(D(res["cash"])-expected)<D("1e-12"),"round-trip fees")
        require(abs(D(res["cash"])+D(res["fees"])-capital)<D("1e-11"),"fee accrual")
    shifted=[(day,dict.fromkeys(base,D(2)) if i else base) for i,(day,_) in enumerate(days2)]
    flat=ledger(40000,"standard","strategy","full",signals,[days1,days2])
    changed=ledger(40000,"standard","strategy","full",signals,[days1,shifted])
    require(flat==changed,"second day move captured during settlement")


def read_panel(raw):
    require(sha256(raw).hexdigest()==ARCHIVE,"calendar or input changed")
    days=[]
    for r in csv.DictReader(StringIO(raw.decode("ascii"))):
        day=r["Date"]
        if day>="2026-07-01":
            break
        require(date.fromisoformat(day).weekday()<5 and (not days or days[-1][0]<day),"date order")
        days.append((day,{s:price(r.get(s)) for s in SECTORS+("SPY",)}))
    require(days[0][0]=="2014-12-31" and days[-1][0]=="2026-06-30","range")
    return days


def check():
    require(sha256((HERE.parents[1]/"Contract.md").read_bytes()).hexdigest()==CONTRACT,"contract")
    require(sha256((HERE.parent/"Plan.md").read_bytes()).hexdigest()==PLAN,"plan")
    with localcontext() as ctx:
        ctx.prec=72
        synthetic()
        invalid(read_panel,b"truncated")
        all_days=read_panel((HERE.parents[2]/"multi_asset/Adjusted.csv").read_bytes())
        picks,groups=make_signals(all_days)
        require(len(picks)==len(groups)==126,"months")
        require(groups[0][0][0]=="2016-01-04" and picks[0]["signal_end"]=="2015-12-31","first fill")
        k=next(i for i,(d,_) in enumerate(all_days) if d=="2016-01-04")
        earlier=all_days[k-253:k]
        prior=[one_day(a[1],b[1]) for a,b in zip(earlier,earlier[1:])]
        require(choose(prior)==picks[0]["selected"],"first trailing window")
        cases=[]
        for capital in (8,40000):
            for rule in ("strategy","equal","spy","cash"):
                for cost in ("standard","stress","fractional"):
                    if capital>8 and cost=="fractional":
                        continue
                    cases.append(ledger(capital,cost,rule,"full",picks,groups))
                for period,start,stop in (("early",0,60),("late",60,126)):
                    cases.append(ledger(capital,"standard",rule,period,picks[start:stop],groups[start:stop]))
        require(len(cases)==36 and sum(len(c["monthly"]) for c in cases)==3528,"case count")
        return dict(decisions=picks,cases=cases)
