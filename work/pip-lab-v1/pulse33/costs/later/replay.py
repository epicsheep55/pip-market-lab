"""PIP-605. Independent decimal retained-account ledger. Immutable local inputs only."""
import csv
from datetime import date, timedelta
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "operator" / "later"
PIN = {
    HERE/"Plan.md":"add37bf6345130f956ca2edac84d25ed312841aacf1909097a80b997b065431e",
    SRC/"Plan.md":"59847e824bd5dd63bfe55716624279df41c5e7090066360e6cfe46dcf4c6de0b",
    HERE.parents[2]/"multi_asset"/"Portfolio.md":"0401acd757b6bacdb3397cc9e33265fca47e966339f667abc42aac55be3bf1ec",
}
MONTHS = ("2026-08","2026-09","2026-10","2026-11")
SECTORS = tuple("XLB XLE XLF XLI XLK XLP XLU XLV XLY".split())
STOCKS = ("GOOGL","NVDA","SPY")
SYMBOLS = STOCKS + SECTORS
RULES = dict(index_trend=("SPY",), ai_growth=STOCKS, sectors_us=SECTORS, defensive=SECTORS,
             spy=("SPY",), equal=SECTORS, fixed_ai=STOCKS, cash=())
FILES = ("calendar.csv","prices.csv","targets.json")
HOLIDAYS = frozenset("""
    2025-07-04 2025-09-01 2025-11-27 2025-12-25
    2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25
    2026-06-19 2026-07-03 2026-09-07 2026-11-26 2026-12-25
""".split())
ZERO,START,TARGET = D(0),D(40_000),D(4_000)
EPS=D("0.000001")
FLOOR=D(25)
NOISE=D("1e-40")


class Hold(ValueError):
    """A path cannot be scored without changing its inputs."""


def need(test, why):
    if not test:
        raise Hold(why)


def calendar():
    first,last=date(2025,7,1),date(2026,12,30)
    days=[first+timedelta(days=n) for n in range((last-first).days+1)]
    return [d.isoformat() for d in days if d.weekday()<5 and d.isoformat() not in HOLIDAYS]


def unique(items):
    need(len(dict(items))==len(items),"duplicate target key")
    return dict(items)


def invalid_number(value):
    raise Hold("nonfinite target")


def table(raw, columns):
    reader=csv.reader(StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    need(next(reader,None)==list(columns),"wrong CSV fields")
    rows=list(reader)
    need(all(len(row)==len(columns) for row in rows),"invalid CSV width")
    dates=[r[0] for r in rows]
    need(dates==sorted(set(dates)),"duplicate or unordered session")
    return rows


def parse(data):
    expected=calendar()
    schedule=table(data["calendar.csv"],("Date","Open","Close"))
    need([r[0] for r in schedule]==expected,"session calendar disagreement")
    need(all(r[1].strip() and r[2].strip() and r[1]!=r[2] for r in schedule),
         "missing or identical calendar clocks")
    wanted=[day for day in expected if day<"2026-12"]
    raw=table(data["prices.csv"],("Date",)+SYMBOLS)
    need(set(row[0] for row in raw)<=set(wanted),"unexpected price session")
    data_by_day={r[0]:r[1:] for r in raw}
    marks={d:{} for d in wanted}
    gaps={s:[] for s in SYMBOLS}
    for d in wanted:
        for name,word in zip(SYMBOLS,data_by_day.get(d,[""]*len(SYMBOLS)),strict=True):
            if re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",word):
                value=D(word)
                if value.is_finite() and value>0:
                    marks[d][name]=value
                    continue
            gaps[name].append(d)
    target=json.loads(data["targets.json"].decode("utf-8-sig"), parse_float=D,parse_int=D,
                      parse_constant=invalid_number,object_pairs_hook=unique)
    need(type(target) is dict and target.keys()==RULES.keys(),"rule keys")
    return expected,marks,{s:d for s,d in gaps.items() if d},target


def validate(rule, raw):
    need(type(raw) is dict and set(raw)==set(MONTHS),"required month omitted or added")
    out={}
    for period in MONTHS:
        weights=raw[period]
        need(type(weights) is dict and set(weights)<=set(SYMBOLS),"ticker key")
        need(all(type(w) is D and w.is_finite() and 0<=w<=1 for w in weights.values()),"weight range")
        need(all(w==0 or key in RULES[rule] for key,w in weights.items()),"outside rule universe")
        need(sum(weights.values(),ZERO)<=D("1.000000000000001"),"excess total weight")
        out[period]={k:weights[k] for k in sorted(weights) if weights[k]>0}
    return out


def fmt(value):
    if type(value) is D:
        text=format(value,".12f").rstrip("0").rstrip(".")
        return "0" if text=="-0" else text
    if type(value) is list:
        return [fmt(v) for v in value]
    if type(value) is dict:
        return {k:fmt(v) for k,v in value.items()}
    return value


def total(items):
    return sum(items,ZERO)


def drawdown(high, low):
    return (high-low)/high


class Ledger:
    """Mark each holding in dollars rather than using the operator's trade engine."""
    def __init__(self,bps):
        need(bps in (5,20),"fee case")
        self.rate=D(bps)/10_000
        self.cash=START
        self.pending=ZERO
        self.held={}
        self.events=[]

    def charge(self,value):
        return D(1)+self.rate*value

    def equity(self):
        return self.cash+self.pending+total(self.held.values())

    def liquidation(self):
        return self.equity()-total(self.charge(v) for v in self.held.values())

    def move(self,old,new):
        for ticker in self.held:
            self.held[ticker]=self.held[ticker]*new[ticker]/old[ticker]

    def receipt(self,day,side,ticker,amount,closed=False):
        charge=self.charge(amount)
        self.events.append(dict(date=day,side=side,ticker=ticker,gross=amount,
                                fee=charge,full_closure=closed))
        return charge

    def sell(self,day,weights,final=False):
        need(self.pending==0,"unsettled prior-month proceeds")
        basis=self.equity()
        sale_count=0
        for ticker in sorted(tuple(self.held)):
            value=self.held[ticker]
            target=weights.get(ticker,ZERO)
            reduction=value if not target else value-basis*target
            if target and reduction<FLOOR:
                continue
            if reduction<=0:
                continue
            close=value-reduction<EPS
            if close:
                reduction=self.held.pop(ticker)
            else:
                self.held[ticker]-=reduction
            net=reduction-self.receipt(day,"sell",ticker,reduction,close)
            if net<0:
                need(self.cash+net>=-NOISE,"unfunded sale cost")
                self.cash=max(ZERO,self.cash+net)
            elif final:
                self.cash+=net
            else:
                self.pending+=net
            sale_count+=1
        return sale_count

    def buy(self,day,weights):
        self.cash+=self.pending
        self.pending=ZERO
        wealth=self.equity()
        wants={s:w*wealth-self.held.get(s,ZERO) for s,w in weights.items()}
        wants={s:gap for s,gap in wants.items() if gap>=FLOOR}
        if not wants or self.cash<=len(wants):
            return
        factor=min(D(1),(self.cash-len(wants))/((1+self.rate)*total(wants.values())))
        for ticker in sorted(wants):
            fill=wants[ticker]*factor
            self.held[ticker]=self.held.get(ticker,ZERO)+fill
            self.cash-=fill+self.receipt(day,"buy",ticker,fill)
        need(self.cash>=-NOISE,"purchase overdraft")
        if abs(self.cash)<=NOISE:
            self.cash=ZERO


def reconcile(events):
    buys=[e for e in events if e["side"]=="buy"]
    sales=[e for e in events if e["side"]=="sell"]
    return dict(buys=len(buys),sales=len(sales),closures=sum(e["full_closure"] for e in sales),
                trades=len(events),purchased=total(e["gross"] for e in buys),
                sold=total(e["gross"] for e in sales),turnover=total(e["gross"] for e in events),
                fees=total(e["fee"] for e in events))


def account(prices,targets,bps):
    ledger=Ledger(bps)
    previous=None
    last_value=peak=START
    peak_day="opening"
    largest=ZERO
    peak_record=trough_record=None
    monthly=[]
    for period in MONTHS:
        days=[d for d in prices if d[:7]==period]
        need(len(days)>=4,"insufficient month")
        boundary=len(ledger.events)
        opening=last_value
        month_decline=ZERO
        buy_step=0
        for ix,day in enumerate(days):
            if previous is not None:
                ledger.move(previous,prices[day])
            previous=prices[day]
            if ix==0:
                if ledger.sell(day,targets[period]):
                    buy_step=3
            if ix==buy_step:
                ledger.buy(day,targets[period])
            mark=ledger.liquidation()
            if period==MONTHS[-1] and ix==len(days)-1:
                ledger.sell(day,{},final=True)
                need(abs(mark-ledger.cash)<=NOISE,"final fee counted incorrectly")
                mark=ledger.cash
            last_value=mark
            if mark>peak:
                peak,peak_day=mark,day
            dip=drawdown(peak,mark)
            month_decline=max(month_decline,dip)
            if dip>largest:
                largest,peak_record,trough_record=dip,peak_day,day
        need(ledger.pending==0,"unreleased proceeds")
        monthly.append(dict(month=period,sessions=len(days),opening=opening,closing=last_value,
                            gain=last_value-opening,first_close=days[0],buy_close=days[buy_step],
                            last_close=days[-1],month_drawdown=month_decline,
                            running_drawdown=largest,**reconcile(ledger.events[boundary:])))
    summary=reconcile(ledger.events)
    need(not ledger.held and ledger.cash==last_value,"open final holding")
    gain=ledger.cash-START
    need(abs(gain-total(m["gain"] for m in monthly))<=NOISE,"monthly identity")
    need(abs(gain-(summary["sold"]-summary["purchased"]-summary["fees"]))<=NOISE,
         "ticket cash identity")
    strongest=max(monthly,key=lambda m:m["gain"])
    return dict(status="scored",fee_bps=bps,initial=START,final=ledger.cash,gain=gain,
                average=gain/4,months_above_or_equal_4000=sum(m["gain"]>=TARGET for m in monthly),
                losing_months=sum(m["gain"]<0 for m in monthly),reached_56000=ledger.cash>=56_000,
                strongest_month=strongest["month"],gain_without_strongest=gain-strongest["gain"],
                drawdown=largest,drawdown_percent=100*largest,peak_date=peak_record,trough_date=trough_record,
                months=monthly,events=ledger.events,**summary)


def compute(blobs):
    with localcontext() as context:
        context.prec=64
        expected,prices,gaps,raw=parse(blobs)
        output={}
        for rule,symbols in RULES.items():
            output[rule]={}
            try:
                bad=[s for s in symbols if s in gaps]
                need(not bad,"missing or invalid prices: "+",".join(bad))
                weights=validate(rule,raw[rule])
            except Hold as e:
                output[rule]={str(rate):dict(status="hold",reason=str(e)) for rate in (5,20)}
                continue
            for rate in (5,20):
                try:
                    output[rule][str(rate)]=account(prices,weights,rate)
                except Hold as e:
                    output[rule][str(rate)]={"status":"hold","reason":str(e)}
        good=sum(x["status"]=="scored" for variants in output.values() for x in variants.values())
        return fmt(dict(status="complete" if good==16 else "partial" if good else "hold",
                        accounts=output,scored_accounts=good,calendar_sessions=len(expected),
                        price_sessions=len(prices),scored_sessions=sum(k[:7] in MONTHS for k in prices),
                        missing=gaps))


def run():
    base=dict(research_only=True,orders=0,accepted_sales=0)
    for path,pin in PIN.items():
        need(sha256(path.read_bytes()).hexdigest()==pin,"changed design "+path.name)
    files={name:(SRC/name).read_bytes() for name in FILES if (SRC/name).is_file()}
    base["input_sha256"]={name:sha256(raw).hexdigest() for name,raw in files.items()}
    missing=[n for n in FILES if n not in files]
    if missing:
        return dict(base,status="hold",missing_files=missing,accounts={},scored_accounts=0)
    try:
        return dict(base,**compute(files))
    except (ValueError,csv.Error,ArithmeticError) as e:
        return dict(base,status="hold",reason=str(e),accounts={},scored_accounts=0)


if __name__=="__main__":
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and
         sys.flags.no_site and sys.flags.utf8_mode,"Use Python 3.12 -X utf8 -B -I -S")
    print(json.dumps(run(),sort_keys=True,allow_nan=False))
