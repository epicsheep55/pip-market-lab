"""A reproducible, no-network sector-basket study. Simulated paths only."""
import csv
import json
from collections import Counter, deque
from datetime import date
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from math import fsum, isfinite
from pathlib import Path

HERE=Path(__file__).resolve().parent
HISTORY=HERE.parents[1]/"multi_asset/Adjusted.csv"
SHA="09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
PLAN="43cd9189fb2c0ba5bec0b2cc3b6638ca2e14eaa13f70939eb2644caeaa931406"
FUNDS="XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()
BASKETS=list(combinations(range(9),4))
WARMUP=252
SCALE=10**12
TERMS={"standard":(1.,.0005,25.),"stress":(1.,.002,25.),"fractional":(0.,.0005,.25)}
RULES=("strategy","equal","spy","cash")


def check(v,message):
    if not v:
        raise ValueError(message)


def data():
    check(sha256((HERE/"Plan.md").read_bytes()).hexdigest()==PLAN,"Changed protocol")
    check(sha256(HISTORY.read_bytes()).hexdigest()==SHA,"Changed panel")
    labels,closes,exact=[],[],[]
    with HISTORY.open(encoding="ascii",newline="") as stream:
        for row in csv.DictReader(stream):
            stamp=row["Date"]
            if stamp>="2026-07-01":
                break
            parsed=date.fromisoformat(stamp)
            check(parsed.isoformat()==stamp and parsed.weekday()<5 and
                  (not labels or stamp>labels[-1]),"Invalid or duplicate session")
            p={s:float(row[s]) for s in FUNDS+["SPY"]}
            check(all(isfinite(x) and x>0 for x in p.values()),"Absent or invalid close")
            labels.append(stamp)
            closes.append(p)
            exact.append([Fraction(row[s]) for s in FUNDS])
    check((labels[0],labels[-1],len(labels))==("2014-12-31","2026-06-30",2890),"Unexpected coverage")
    return labels,closes,exact


def returns(previous,today):
    check(len(previous)==len(today)==9 and all(x>0 for x in previous+today),"Bad input vector")
    return [round((b/a-1)*SCALE) for a,b in zip(previous,today)]


def decisions(labels,exact):
    """Maintain a trailing minimum per basket. Emit each decision before seeing today's return."""
    queues=[deque() for _ in BASKETS]
    history=[]
    for i in range(1,len(labels)):
        current=labels[i][:7]
        if current>="2016-01" and current!=labels[i-1][:7]:
            check(i>=WARMUP+1,"Incomplete lookback")
            # max retains the first tuple in lexicographic order on ties
            best=max(range(len(queues)),key=lambda n:queues[n][0][1])
            selected=[FUNDS[s] for s in BASKETS[best]]
            history.append(dict(month=current,signal_end=labels[i-1],selected=selected))
        change=returns(exact[i-1],exact[i])
        for (a,b,c,d),q in zip(BASKETS,queues):
            v=change[a]+change[b]+change[c]+change[d]
            while q and q[0][0]<=i-WARMUP:
                q.popleft()
            while q and q[-1][1]>=v:
                q.pop()
            q.append((i,v))
    return history


def sessions(labels,prices):
    bymonth={}
    for stamp,price in zip(labels,prices,strict=True):
        if stamp>="2016-01-01":
            bymonth.setdefault(stamp[:7],[]).append((stamp,price))
    check(len(bymonth)==126 and all(len(m)>=4 for m in bymonth.values()),"Incomplete month")
    return bymonth


class Account:
    def __init__(self,capital,cost):
        self.cash=float(capital)
        self.flat,self.rate,self.minimum=TERMS[cost]
        self.peak=capital
        self.dd=0.
        self.units={}
        self.opening=capital

    def value(self,p):
        return fsum(q*p[s] for s,q in self.units.items())

    def liquidation(self,p):
        return self.cash+self.value(p)*(1-self.rate)-self.flat*len(self.units)

    def charge(self,gross):
        fee=self.flat+gross*self.rate
        self.fees+=fee
        self.traded+=gross
        return fee

    def sell(self,p,weights):
        before=self.cash+self.value(p)
        for s in sorted(self.units):
            old=self.units[s]*p[s]
            target=weights.get(s,0)*before
            gross=old-target
            if target>0 and gross<self.minimum:
                continue
            if target<=0:
                self.closed+=1
                del self.units[s]
            else:
                self.units[s]=target/p[s]
            check(gross>0,"No positive sale")
            self.cash+=gross-self.charge(gross)
            self.sales+=1
        check(self.cash>=-1e-7,"Unfunded sale")

    def buy(self,p,weights):
        before=self.cash+self.value(p)
        requests=[]
        for s in sorted(weights):
            delta=weights[s]*before-self.units.get(s,0.)*p[s]
            if delta>=self.minimum:
                requests.append((s,delta))
            elif delta>1e-7:
                self.small+=1
        if not requests:
            return
        available=self.cash-self.flat*len(requests)
        if available<=0:
            self.unfunded+=len(requests)
            return
        factor=min(1.,available/((1+self.rate)*fsum(d for _,d in requests)))
        for s,delta in requests:
            gross=delta*factor
            self.units[s]=self.units.get(s,0.)+gross/p[s]
            self.cash-=gross+self.charge(gross)
            self.buys+=1
        check(self.cash>=-1e-7,"Unfunded purchase")
        if abs(self.cash)<1e-9:
            self.cash=0.

    def month(self,days,weights,final):
        check(fsum(weights.values())<=1.00000000001,"Overweight")
        self.traded=self.fees=0.
        self.sales=self.buys=self.closed=self.small=self.unfunded=0
        self.sell(days[0][1],weights)
        adjust=3 if self.sales else 0
        for i,(stamp,p) in enumerate(days):
            if i==adjust:
                self.buy(p,weights)
            if final and i==len(days)-1:
                expected=self.liquidation(p)
                self.sell(p,{})
                check(abs(self.cash-expected)<1e-6 and not self.units,"Final liquidation")
            level=self.liquidation(p)
            check(isfinite(level) and level>=0,"Invalid liquidation")
            self.peak=max(level,self.peak)
            self.dd=max(self.dd,1-level/self.peak)
        out=dict(month=stamp[:7],closing=level,fees=self.fees,buys=self.buys,
                 sales=self.sales,closures=self.closed,turnover=self.traded,drawdown=self.dd,
                 net=level-self.opening,small=self.small,unfunded=self.unfunded,
                 delayed=bool(adjust),inactive=not (self.sales or self.buys))
        self.opening=level
        return out


def simulate(capital,cost,period,rule,schedule,calendar):
    if period=="early":
        schedule=schedule[:60]
    elif period=="late":
        schedule=schedule[60:]
    account=Account(capital,cost)
    out=[]
    for j,record in enumerate(schedule):
        weights={"strategy":dict.fromkeys(record["selected"],.25),"equal":dict.fromkeys(FUNDS,1/9),
                 "spy":{"SPY":1.},"cash":{}}[rule]
        days=calendar[record["month"]]
        check(record["signal_end"]<days[0][0],"Decision not in prior month")
        out.append(account.month(days,weights,j==len(schedule)-1))
    check(abs(capital+fsum(m["net"] for m in out)-account.cash)<1e-6,"Capital mismatch")
    totals={k:sum(m[k] for m in out) for k in ("fees","turnover","buys","sales","closures")}
    return dict(capital=capital,cost=cost,period=period,rule=rule,cash=account.cash,
                drawdown=account.dd,monthly=out,**totals)


def run():
    labels,prices,exact=data()
    schedule=decisions(labels,exact)
    calendar=sessions(labels,prices)
    check([t["month"] for t in schedule]==list(calendar),"Decision or calendar mismatch")
    rows=[]
    for capital in (40000,8):
        for cost in TERMS:
            if cost=="fractional" and capital!=8:
                continue
            for period in (("full","early","late") if cost=="standard" else ("full",)):
                for rule in RULES:
                    rows.append(simulate(capital,cost,period,rule,schedule,calendar))
    check(len(rows)==36,"Case count mismatch")
    return dict(cases=rows,decisions=schedule)


def account(row):
    months=row["monthly"]
    first=months[:12]
    rest=months[12:]
    money=lambda x:round(x,6)
    low=min(months,key=lambda r:r["net"])
    return dict(cash=money(row["cash"]),net=money(row["cash"]-row["capital"]),
                fees=money(row["fees"]),turnover=money(row["turnover"]),
                drawdown_pct=round(100*row["drawdown"],6),
                simulated_fills=row["buys"]+row["sales"],buys=row["buys"],
                sales=row["sales"],full_closures=row["closures"],
                increases_below_minimum=sum(m["small"] for m in months),
                increases_unfunded=sum(m["unfunded"] for m in months),
                months=len(months),inactive_months=sum(m["inactive"] for m in months),
                losing_months=sum(m["net"] < -1e-8 for m in months),
                worst_month=low["month"],worst_month_net=money(low["net"]),
                first_12_net=money(fsum(m["net"] for m in first)),
                subsequent_net=money(fsum(m["net"] for m in rest)),
                average_monthly_net=money((row["cash"]-row["capital"])/len(months)),
                months_at_least_4000=sum(m["net"]>=4000 for m in months) if row["capital"]==40000 else None)


def report(raw):
    cases={(r["capital"],r["cost"],r["period"],r["rule"]):r for r in raw["cases"]}
    receipts={}
    for (capital,cost,period,rule),row in cases.items():
        tag=cost if period=="full" else cost+"_"+period
        receipts.setdefault(str(capital),{}).setdefault(tag,{})[rule]=account(row)
    gates={}
    for cost,period in (("standard","full"),("stress","full"),("standard","early"),("standard","late")):
        group={r:cases[40000,cost,period,r] for r in RULES}
        gates[cost+"_"+period+"_growth"]=all(group["strategy"]["cash"]>group[r]["cash"]
                                                for r in ("equal","spy","cash"))
        if period=="full":
            gates[cost+"_drawdown"]=all(group["strategy"]["drawdown"]<group[r]["drawdown"]
                                          for r in ("equal","spy"))
    main=cases[40000,"standard","full","strategy"]
    participation=Counter(s for record in raw["decisions"] for s in record["selected"])
    return dict(research_only=True,orders=0,mode="historical_adjusted_US_sector_funds",
                source=dict(archive="multi_asset/Adjusted.csv",sha256=SHA,untouched_dates=0,
                            missing_required_closes=0,real_fills_verified=False),
                window=dict(start="2016-01-04",end="2026-06-30",months=126,
                            lookback_sessions=252,early_end="2020-12-31",late_start="2021-01-04"),
                hypothesis="Choose four of nine sectors monthly to limit the worst same-day loss over the previous 252 sessions.",
                assumptions=dict(currency="USD",withdrawals=0,borrowed=0,
                                 fractional_access_confirmed=False,
                                 fractional_case="Artificial fee and minimum sensitivity at $8 only",
                                 charges={k:dict(fixed=f,rate_bp=round(b*10000),minimum=m)
                                          for k,(f,b,m) in TERMS.items()}),
                accounts=receipts,
                checks=dict(cases=len(cases),decisions=len(raw["decisions"]),
                            selections_by_sector={s:participation[s] for s in FUNDS},
                            full_closures_at_least_100=main["closures"]>=100,
                            average_at_least_4000=(main["cash"]-40000)>=126*4000,
                            primary_threshold_blocks_eight=receipts["8"]["standard"]["strategy"]["buys"]==0,
                            passes=all(gates.values()),criteria=gates))


if __name__=="__main__":
    print(json.dumps(report(run()),sort_keys=True,allow_nan=False,separators=(",",":")))
