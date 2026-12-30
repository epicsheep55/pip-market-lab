"""Fixed monthly spot replay, local inputs only. Prints one JSON object; no writes."""
from calendar import monthrange
from collections import Counter, defaultdict
import csv
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_DOWN, ROUND_HALF_EVEN, localcontext
import hashlib
import io
import json
from pathlib import Path
from typing import NamedTuple


HERE = Path(__file__).resolve().parent
ORIGIN = HERE.parents[1] / "three_places"
PIN = "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"
PLAN = "4a6f61d102aadf41a496a45a424dc8f977f34a6e3bb7457553e19bc7d3996023"
SYMBOLS = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
COSTS = {"Base":D(".002"),"Stress":D(".005")}
BUDGETS = (D("8"),D("40000"))
SPANS = {"Long":0,"Late":48}
STRATEGIES = ("Quiet","Loud","Fixed","Hold","Cash")
FIXED = ("BNB","BTC","ETH")
DAY = timedelta(days=1)
FIRST = date(2019,11,1)
LAST = date(2026,11,30)
DAYS = (LAST-FIRST).days+1


class Rule(NamedTuple):
    step:D
    low:D
    high:D
    minimum:D


class Bar(NamedTuple):
    opening:D
    close:D
    volume:D


class Decision(NamedTuple):
    month:str
    signal:date
    entry:date
    exit:date
    quiet:tuple
    loud:tuple


class DataGap(Exception):
    pass


def require(ok,reason):
    if not ok:
        raise DataGap(reason)


def held_file(path,expected):
    blob=path.read_bytes()
    require(hashlib.sha256(blob).hexdigest()==expected,"changed "+path.name)
    return blob


def table(blob,header):
    rows=csv.reader(io.StringIO(blob.decode("ascii"),newline=""),strict=True)
    require(next(rows,None)==header.split(), "unexpected columns")
    return rows


def parse(prices,support,symbol):
    bars={}
    values=table(prices,"date open high low close")
    times=table(support,"open_ms volume close_ms trades")
    epoch=date(1970,1,1)
    for i,(row,ref) in enumerate(zip(values,times,strict=True)):
        day=FIRST+i*DAY
        require(len(row)==5 and len(ref)==4 and row[0]==day.isoformat() and day<=LAST,
                "gap or duplicate "+symbol+" "+str(day))
        ms=(day-epoch).days*86400000
        require(ref[0]==str(ms) and ref[2]==str(ms+86399999) and ref[3].isdecimal() and int(ref[3])>0,
                "bad timestamp or count "+symbol+" "+str(day))
        numbers=tuple(map(D,row[1:]+[ref[1]]))
        require(all(q.is_finite() and q>0 for q in numbers),"invalid observation "+symbol+" "+str(day))
        a,h,l,c,v=numbers
        require(l<=min(a,c)<=max(a,c)<=h,"invalid price range "+symbol+" "+str(day))
        bars[day]=Bar(a,c,v)
    require(len(bars)==DAYS,"incomplete "+symbol)
    return bars


def archive():
    held_file(HERE/"Plan.md",PLAN)
    receipt=json.loads(held_file(ORIGIN/"Source.json",PIN))
    source=receipt["sources"]
    require(receipt["calendar_days"]==DAYS==2587 and receipt["price_rows"]==DAYS*len(SYMBOLS),"coverage")
    def frozen(key):
        return held_file(ORIGIN/key,source[key])
    reference=json.loads(frozen("Reference.json"))["market"]
    rules={}
    for item in reference:
        name=item["symbol"].removesuffix("USDT")
        require(item["symbol"]==name+"USDT" and name not in rules and item["asof"].startswith("2026-12-28 "),"reference")
        lot,=item["size"]
        amount,=item["notional"]
        require(lot["filterType"]=="LOT_SIZE" and amount["filterType"]=="NOTIONAL","reference filters")
        rule=Rule(D(lot["stepSize"]),D(lot["minQty"]),D(lot["maxQty"]),D(amount["minNotional"]))
        require(0<rule.step<=rule.low<=rule.high and rule.minimum==D(receipt["minimum"][item["symbol"]]),"quantity")
        rules[name]=rule
    require(set(rules)==set(SYMBOLS),"reference population")
    panel={s:parse(frozen("prices/"+s+".csv"),frozen("support/"+s+".csv"),s) for s in SYMBOLS}
    return panel,rules


def rank(panel,signal):
    def downside(bars):
        earlier=bars[signal-28*DAY].close
        score=D(0)
        for i in range(27,-1,-1):
            later=bars[signal-i*DAY].close
            if later<earlier:
                score+=(later/earlier-1)**2
            earlier=later
        return score
    scores={name:downside(bars) for name,bars in panel.items()}
    return tuple(sorted(scores,key=lambda s:(scores[s],s))[:3]),tuple(sorted(scores,key=lambda s:(-scores[s],s))[:3])


def schedule(panel):
    result=[]
    for i in range(83):
        day=date(2020+i//12,1+i%12,1)
        end=day.replace(day=monthrange(day.year,day.month)[1])
        signal=day-DAY
        low,high=rank(panel,signal)
        result.append(Decision(day.isoformat()[:7],signal,day+DAY,end,low,high))
    require(result[-1].exit==LAST and result[48].month=="2024-01","time range")
    return result


def cash(x):
    return format(x,".2f")


def refusal(quantity,price,rule,volume):
    if quantity*price<rule.minimum:
        return "notional"
    if not rule.low<=quantity<=rule.high or quantity%rule.step:
        return "quantity"
    if quantity>volume/100:
        return "volume"
    return None


def units(budget,price,rate,rule):
    return (budget/(price*(1+rate)*rule.step)).to_integral_value(rounding=ROUND_DOWN)*rule.step


def picks(strategy,cycle,initial):
    if strategy=="Quiet":
        return cycle.quiet
    if strategy=="Loud":
        return cycle.loud
    if strategy=="Fixed" or (strategy=="Hold" and initial):
        return FIXED
    return ()

def run_case(panel,rules,calendar,span,cost,budget,strategy,omit=None):
    rate=COSTS[cost]
    steps=calendar[SPANS[span]:]
    amounts=defaultdict(D)
    charges=D(0)
    balance=last=peak=budget
    high_at=steps[0].signal
    draw=D(0)
    draw_from=draw_to=None
    buys=sales=0
    skips=Counter()
    held={}
    months=[]
    trades=[]
    for i,step in enumerate(steps):
        previous=balance
        allocation=(balance/D(10)).quantize(D(".01"),rounding=ROUND_DOWN)
        selected=picks(strategy,step,i==0)
        for day_idx in range((step.exit-step.signal).days):
            day=step.signal+(day_idx+1)*DAY
            if day==step.entry:
                for name in sorted(selected):
                    if name==omit:
                        continue
                    asset=panel[name]
                    px=asset[day].opening
                    q=units(allocation,px,rate,rules[name])
                    why=refusal(q,px,rules[name],asset[day-DAY].volume)
                    if why:
                        skips[why]+=1
                        continue
                    gross=q*px
                    fee=gross*rate
                    debit=gross+fee
                    require(name not in held and 0<debit<=allocation<=balance,"funding")
                    balance-=debit
                    held[name]=(day,q,debit,fee)
                    charges+=fee
                    buys+=1
            if day==step.exit and (strategy!="Hold" or day==LAST):
                for name in sorted(held):
                    entry,q,debit,entry_charge=held[name]
                    px=panel[name][day].close
                    why=refusal(q,px,rules[name],panel[name][day-DAY].volume)
                    if why:
                        raise DataGap("unsupported sale "+name+" "+str(day)+" "+why)
                    credit=q*px*(1-rate)
                    balance+=credit
                    fee=q*px*rate
                    charges+=fee
                    amounts[name]+=credit-debit
                    sales+=1
                    trades.append(dict(entry=str(entry),exit=str(day),name=name,units=f"{q:.8f}",
                                  debit=f"{debit:.12f}",credit=f"{credit:.12f}",
                                  fees=f"{entry_charge+fee:.12f}",net=f"{credit-debit:.12f}"))
                held.clear()
            liquid=balance+sum(q*panel[n][day].close*(1-rate) for n,(_,q,_,_) in held.items())
            require(liquid>=0 and balance>=0,"borrowing")
            if liquid>peak:
                peak,high_at=liquid,day
            decline=(peak-liquid)/peak
            if decline>draw:
                draw,draw_from,draw_to=decline,str(high_at),str(day)
        months.append(dict(month=step.month,liquid=liquid,change=liquid-last,cash=balance,
                           open_count=len(held),settled=balance-previous))
        last=liquid
    require(not held and sales==buys and abs(balance-budget-sum(amounts.values()))<D("1e-24"),"ledger")
    lead=min(amounts,key=lambda n:(-amounts[n],n)) if amounts else None
    worst=min(months,key=lambda t:t["change"])
    best=max(months,key=lambda t:t["change"])
    n=len(months)
    total=balance-budget
    first=months[11]["liquid"]-budget
    status="settled" if sales else "cash_only" if strategy=="Cash" else "unfunded"
    result=dict(strategy=strategy,span=span,budget_usd=cash(budget),cost=cost,months=n,status=status,
                end_usd=cash(balance),net_usd=cash(total),monthly_net_usd=cash(total/n),
                first12_net_usd=cash(first),first12_open_positions=months[11]["open_count"],
                later_monthly_net_usd=cash((total-first)/(n-12)),fees_usd=cash(charges),
                simulated_fills=buys+sales,completed_sales=sales,refused=sum(skips.values()),
                refusal_reasons=dict(skips),loss_months=sum(m["change"]<0 for m in months),
                worst_month=worst["month"] if worst["change"]<0 else None,
                worst_month_usd=cash(worst["change"]),drawdown_pct=cash(draw*100),
                drawdown_from=draw_from,drawdown_to=draw_to,
                reached_4000_months=sum(m["change"]>=4000 for m in months),
                biggest_contributor=lead,biggest_contribution_usd=cash(amounts[lead]) if lead else None,
                mean_goal_met=(total>=n*4000) if budget>=40000 else None,
                first_year_goal_met=first>=48000 if budget>=40000 else None)
    return result,months,trades,amounts


def lines(rows):
    buffer=io.StringIO(newline="")
    writer=csv.DictWriter(buffer,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def schedules(calendar):
    return lines([dict(month=s.month,signal=s.signal,entry=s.entry,exit=s.exit,
                       quiet="+".join(s.quiet),loud="+".join(s.loud)) for s in calendar])


def all_cases(panel,rules,calendar):
    all_paths={}
    for span in SPANS:
        for budget in BUDGETS:
            for cost in COSTS:
                for strategy in STRATEGIES:
                    key=(span,cost,budget,strategy)
                    all_paths[key]=run_case(panel,rules,calendar,*key)
    return all_paths

