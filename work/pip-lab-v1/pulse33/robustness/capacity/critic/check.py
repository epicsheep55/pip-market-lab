"""Capacity audit. Reader and rank primitives retained from my prior independent check."""
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
from fractions import Fraction as F
from pathlib import Path
from typing import NamedTuple


HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1]
LAB = HERE.parents[3]
ARCHIVE = LAB / "three_places"
FROM = date(2019,11,1)
TO = date(2026,11,30)
DAY = timedelta(days=1)
SYMBOLS = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
UNIT = 10**8
DOLLAR = UNIT*UNIT*1000
CENT = DOLLAR//100


class Bar(NamedTuple):
    op: int | D
    hi: int | D
    lo: int | D
    cl: int | D
    volume: int | D


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def pinned(location,digest):
    data = location.read_bytes()
    require(hashlib.sha256(data).hexdigest()==digest,location.name)
    return data.decode("utf-8-sig")


def parse(day,row,support):
    require(row["date"]==day.isoformat(),"duplicate, missing or disordered bar")
    offset = (day-date(1970,1,1)).days * 86_400_000
    require(int(support["open_ms"])==offset and int(support["close_ms"])==offset+86_399_999,
            "wrong UTC interval")
    bar = Bar(*(D(row[k]) for k in ("open","high","low","close")),D(support["volume"]))
    require(all(v.is_finite() and v>0 for v in bar) and int(support["trades"])>0,"unsupported bar")
    require(bar.lo<=min(bar.op,bar.cl)<=max(bar.op,bar.cl)<=bar.hi,"OHLC mismatch")
    return bar


def market():
    pinned(HERE.parent/"Plan.md","2952fbc4453559db71d105c9d10faa68bab5207afe6e02810f3a46be82caea80")
    pinned(OLD.parent/"Contract.md","25eacf66798ad85f5db722012cd1af975622bafc6b4d33a6fc60f839915fe193")
    pinned(OLD/"Plan.md","4a6f61d102aadf41a496a45a424dc8f977f34a6e3bb7457553e19bc7d3996023")
    manifest = json.loads(pinned(ARCHIVE/"Source.json",
        "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"))
    require((TO-FROM).days+1==manifest["calendar_days"]==2587,"archive length")
    prices = {}
    for name in SYMBOLS:
        files = [f"{kind}/{name}.csv" for kind in ("prices","support")]
        rows,metadata = [csv.DictReader(io.StringIO(pinned(ARCHIVE/f,manifest["sources"][f]))) for f in files]
        bars = {}
        day = FROM
        for row,meta in zip(rows,metadata,strict=True):
            value = parse(day,row,meta)
            bars[day] = Bar(*(units(v) for v in value))
            day += DAY
        require(day==TO+DAY,"archive incomplete")
        prices[name] = bars
    require(sum(map(len,prices.values()))==manifest["price_rows"]==31044,"wrong observation count")
    rules = {}
    reference = json.loads(pinned(ARCHIVE/"Reference.json",manifest["sources"]["Reference.json"]))
    for row in reference["market"]:
        symbol = row["symbol"].removesuffix("USDT")
        size, = row["size"]
        value, = row["notional"]
        require(symbol not in rules and size["filterType"]=="LOT_SIZE","ambiguous reference")
        require(value["minNotional"]==manifest["minimum"][row["symbol"]],"inconsistent minimum")
        rules[symbol] = (units(D(size["minQty"])),units(D(size["maxQty"])),
                         units(D(size["stepSize"])),units(D(value["minNotional"]))*UNIT)
    require(set(rules)==set(SYMBOLS),"missing reference market")
    return prices,rules


def units(value):
    n = value*UNIT
    require(n==int(n),"unexpected data precision")
    return int(n)


def money(amount,scale=DOLLAR):
    with localcontext() as context:
        context.prec,context.rounding = 50,ROUND_HALF_EVEN
        return format(D(amount)/D(scale),".2f")


def begin(n):
    return date(2020+n//12,n%12+1,1)


def losses(closes):
    require(len(closes)==29,"unexpected signal span")
    return sum((F(a-b,a)**2 for a,b in zip(closes,closes[1:]) if a>b),F(0))


def decisions(prices, first):
    risk = {s:losses([bars[first-i*DAY].cl for i in range(29,0,-1)]) for s,bars in prices.items()}
    return {policy:tuple(sorted(sorted(risk,key=lambda s:(sign*risk[s],s))[:3]))
            for policy,sign in (("Quiet",1),("Loud",-1))}


def valid(quantity,price,volume,rule):
    minimum,maximum,step,notional = rule
    return (minimum<=quantity<=maximum and quantity%step==0
            and quantity*price>=notional and quantity*100<=volume)


def size(ticket,op,rate,step):
    return ticket//(op*(1000+rate)*step)*step


def cap_cents(history,first):
    # Convert one percent of a base-volume times close product to cents.
    # Only the final 28 observations used for the 28 returns enter this calculation.
    entries = [history[first-DAY*i] for i in range(1,29)]
    return min(bar.volume*bar.cl for bar in entries)//(UNIT*UNIT)


def boundaries():
    first = date(2024,3,1)
    def artificial(volume,close):
        return Bar(0,0,0,units(D(close)),units(D(volume)))
    bars = {first-i*DAY:artificial("100","10") for i in range(1,29)}
    require(cap_cents(bars,first)==1000,"decimal scale")
    bars[first-DAY*28] = artificial("6.123","200")
    bars[first-DAY] = artificial("450","1.999")
    require(cap_cents(bars,first)==899,"product minima or calendar boundary")
    bars[first-DAY*28] = artificial("1.001","2")
    require(cap_cents(bars,first)==2,"left boundary")
    for offset in (-29,0,1,30):
        bars[first+DAY*offset] = artificial("0.001","0.001")
    require(cap_cents(bars,first)==2,"outside observation leaked")
    bars[first-DAY*28] = artificial("0.99999999","2")
    require(cap_cents(bars,first)==1,"rounding increased ticket")
    del bars[first-DAY*14]
    try:
        cap_cents(bars,first)
    except KeyError:
        pass
    else:
        raise AssertionError("gap silently bridged")
    require(peak_date({"2025-02":2,"2025-01":2})=="2025-01","earliest tie")
    require(peak_date({"2025-02":-2,"2025-01":0}) is None,"no positive candidate")
    key = ("Late","Base","40000.00")
    a = {"2025-01":5*DOLLAR,"2025-02":-2*DOLLAR}
    b = {"2025-01":4*DOLLAR,"2025-02":-7*DOLLAR}
    stress = remove_months(key,a,{key+("Hold",):b})
    require(stress["best_month"]=="2025-01" and stress["best_relative_month"]=="2025-02"
            and stress["excess_less_best_usd"]=="5.00" and stress["excess_less_relative_usd"]=="1.00",
            "benefit removal must be paired")


def nomination(market):
    schedule = pinned(OLD/"Schedule.csv","2336afac96758c0294fdd8da2f86c5cfd66f904bbbfbd1344442985c99136664")
    outcomes = {}
    for n,r in enumerate(csv.DictReader(io.StringIO(schedule))):
        first = begin(n)
        require((r["month"],r["signal"],r["entry"],r["exit"])==
                (first.isoformat()[:7],(first-DAY).isoformat(),(first+DAY).isoformat(),
                 (begin(n+1)-DAY).isoformat()),"wrong archived execution clock")
        risk = {s:losses([price[first-j*DAY].cl for j in range(29,0,-1)])
                for s,price in market.items()}
        quiet = sorted(risk,key=lambda s:(risk[s],s))[:3]
        require(quiet==r["quiet"].split("+"),"archived rank conflict")
        # Store the raw dollar-volume product separately from the signal and execution terms.
        outcomes[n] = {s:min(market[s][first-j*DAY].volume*market[s][first-j*DAY].cl
                              for j in range(1,29)) for s in sorted(quiet)}
        require(all(v//(UNIT*UNIT)==cap_cents(market[s],first) for s,v in outcomes[n].items()),
                "cent conversion conflict")
    require(len(outcomes)==83,"short archive")
    return outcomes


def amount(s):
    x = D(s)*DOLLAR
    require(x==int(x),"unsupported cash precision")
    return int(x)


def old_controls():
    old = json.loads(pinned(OLD/"Result.json","db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af"))
    keys = ("span","cost","budget_usd","strategy")
    def key(row):
        return tuple(row[k] for k in keys)
    cases = {key(r):r for r in old["cases"] if r["strategy"] in ("Quiet","Fixed","Hold","Cash")}
    require(len(cases)==32,"missing controls")
    marks = pinned(OLD/"Months.csv","6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71")
    paths = {k:{} for k in cases}
    for r in csv.DictReader(io.StringIO(marks)):
        if key(r) in cases:
            path = paths[key(r)]
            require(r["month"] not in path,"duplicate month")
            path[r["month"]] = amount(r["change_usd"])
    sales = pinned(OLD/"Settled.csv","988506593e0e9035ea928bb848fe13c9fc6ce45489bdf46e15f854a813c117e6")
    exits = Counter()
    net = Counter()
    for r in csv.DictReader(io.StringIO(sales)):
        k = key(r)
        if k not in cases:
            continue
        require(r["entry"]<r["exit"],"noncausal trade")
        if cases[k]["status"]=="withheld":
            require(r["exit"]<cases[k]["blocked_exit"],"spurious exit after halt")
        exits[k]+=1
        net[k]+=amount(r["credit"])-amount(r["debit"])
    for k,r in cases.items():
        require(exits[k]==r["completed_sales"],"control exits")
        if r["status"]=="withheld":
            require(k[0]=="Long" and k[2:]==("40000.00","Quiet") and r["end_usd"] is None
                    and r["blocked_asset"]=="DOGE" and r["blocked_exit"]=="2020-06-30"
                    and r["open_positions"]==3 and r["completed_months"]==5
                    and exits[k]==12 and not paths[k],"unexpected withheld control")
            continue
        offset = 0 if k[0]=="Long" else 48
        require(sorted(paths[k])==[begin(n).isoformat()[:7] for n in range(offset,83)],"control dates")
        require(money(sum(paths[k].values())+amount(k[2]))==r["end_usd"]
                ==money(net[k]+amount(k[2])),"control ledger reconciliation")
    return cases,paths


def account(prices,rules,picks,span,cost,capital):
    start = 0 if span=="Long" else 48
    rate = {"Base":2,"Stress":5}[cost]
    free = capital*DOLLAR
    peak = free
    deepest = F(0)
    stats = Counter()
    reasons = Counter()
    changes = {}
    entry_cash = {}
    base = dict(strategy="Capped",span=span,cost=cost,budget_usd=money(free),months=83-start)
    for n in range(start,83):
        first = begin(n)
        entry = first+DAY
        end = begin(n+1)-DAY
        label = first.isoformat()[:7]
        initial = free
        cap_count = 0
        open_lots = {}
        for s,product in picks[n].items():
            # Integer cash units are 10^-19 USD. One percent of the 10^-16
            # USD daily proxy is the product times ten at this scale.
            limit = min(initial//10,product*10)
            ticket = limit//CENT*CENT
            require(ticket==min(initial//(10*CENT),cap_cents(prices[s],first))*CENT,"floor conflict")
            cap_count += int(100*product<initial)
            stats["reduced"] += int(ticket < initial//(10*CENT)*CENT)
            stats["ceiling_cut"]+=initial//(10*CENT)*CENT-ticket
            op = prices[s][entry].op
            qty = size(ticket,op,rate,rules[s][2])
            if not valid(qty,op,prices[s][first].volume,rules[s]):
                stats["refused"]+=1
                reasons["notional" if qty*op<rules[s][-1] else "volume"]+=1
                continue
            debit = qty*op*(1000+rate)
            require(0<debit<=ticket<=free,"overspend")
            free-=debit
            stats["fee"]+=qty*op*rate
            stats["buys"]+=1
            open_lots[s]=qty
            entry_cash[label,s]=debit
        stats["capped_slots"]+=cap_count
        stats["cap_months"]+=int(cap_count>0)
        for i in range(end.day-1):
            day = entry+i*DAY
            wealth = free + sum(qty*prices[s][day].cl*(1000-rate) for s,qty in open_lots.items())
            peak=max(wealth,peak)
            deepest=max(deepest,F(peak-wealth,peak))
        for s,qty in sorted(open_lots.items()):
            closing = prices[s][end].cl
            if not valid(qty,closing,prices[s][end-DAY].volume,rules[s]):
                base.update(status="withheld",blocked_asset=s,blocked_exit=end.isoformat(),
                    open_positions=stats["buys"]-stats["sales"],completed_months=len(changes),
                    end_usd=None,net_usd=None,monthly_net_usd=None,first12_net_usd=None,
                    drawdown_pct=None,worst_month_usd=None,loss_months=None,fees_usd=None)
                break
            gross=qty*closing
            free+=gross*(1000-rate)
            stats["fee"]+=gross*rate
            stats["sales"]+=1
        if base.get("status")=="withheld":
            break
        require(free==wealth,"liquidation discrepancy")
        changes[label]=free-initial
    else:
        count = len(changes)
        net = free-capital*DOLLAR
        months = list(changes.values())
        require(sum(months)==net and stats["buys"]==stats["sales"],"cash identity")
        base.update(status="settled" if stats["sales"] else "unfunded",open_positions=0,
                    completed_months=count,end_usd=money(free),net_usd=money(net),
                    monthly_net_usd=money(net,count*DOLLAR),first12_net_usd=money(sum(months[:12])),
                    fees_usd=money(stats["fee"]),worst_month_usd=money(min(months)),
                    loss_months=sum(v<0 for v in months),drawdown_pct=money(100*deepest.numerator,deepest.denominator))
        base.update(first_year_goal_met=sum(months[:12])>=48000*DOLLAR if capital==40000 else None,
                    mean_goal_met=net>=4000*count*DOLLAR if capital==40000 else None,
                    worst_month=min(changes,key=changes.get) if min(months)<0 else None,
                    later_monthly_net_usd=money(sum(months[12:]),(count-12)*DOLLAR))
    base.update(simulated_fills=stats["buys"]+stats["sales"],completed_sales=stats["sales"],
                refused=stats["refused"],capped_slots=stats["capped_slots"],capped_months=stats["cap_months"],
                attempted_slots=stats["buys"]+stats["refused"],
                unattempted_slots=3*(83-start)-stats["buys"]-stats["refused"],
                reduced_budgets=stats["reduced"],ceiling_reduction_usd=money(stats["ceiling_cut"]),
                refusal_reasons=dict(reasons))
    return base,changes,stats,entry_cash


def replay():
    boundaries()
    prices,rules=market()
    picks=nomination(prices)
    controls,paths=old_controls()
    runs={}
    for span in ("Long","Late"):
        for cost in ("Base","Stress"):
            for budget in (8,40_000):
                result=account(prices,rules,picks,span,cost,budget)
                row,changes,stats,entry_cash=result
                key=span,cost,row["budget_usd"]
                row["controls"]={s:controls[key+(s,)]["end_usd"] for s in ("Quiet","Hold","Fixed","Cash")}
                row["control_status"]={s:controls[key+(s,)]["status"] for s in row["controls"]}
                for s in ("Hold","Quiet","Fixed"):
                    endpoint=row["controls"][s]
                    row["excess_"+s.lower()+"_usd"]=None if row["end_usd"] is None or endpoint is None else money(
                        sum(changes.values())+budget*DOLLAR-amount(endpoint))
                runs[key]=result
    return runs,paths


def peak_date(values):
    gains = [d for d in values if values[d]>0]
    return min(gains,key=lambda d:(-values[d],d)) if gains else None


def remove_months(key,changes,paths):
    span,cost,_=key
    passive=paths[key+("Hold",)]
    require(changes.keys()==passive.keys(),"misaligned benchmark")
    diff={m:changes[m]-passive[m] for m in changes}
    best=peak_date(changes)
    strongest=peak_date(diff)
    def except_date(values,date_key):
        return sum(v for m,v in values.items() if m!=date_key)
    out=dict(span=span,cost=cost,budget_usd=key[2],best_month=best,best_gain_usd=money(changes.get(best,0)),
             net_less_best_usd=money(except_date(changes,best)),
             paired_excess_usd=money(sum(diff.values())),
             passive_change_on_best_usd=money(passive.get(best,0)),
             excess_less_best_usd=money(except_date(changes,best)-except_date(passive,best)),
             best_relative_month=strongest,best_relative_usd=money(diff.get(strongest,0)),
             excess_less_relative_usd=money(except_date(diff,strongest)))
    require(except_date(diff,best)==except_date(changes,best)-except_date(passive,best),
            "one-sided removal")
    return out


def results():
    runs,paths=replay()
    follow=[]
    proof=Counter(controls=len(paths),prior_withheld=sum(not p for p in paths.values()))
    for key,(row,changes,stats,entry_cash) in runs.items():
        if row["status"]=="settled" and key[2]=="40000.00":
            follow.append(remove_months(key,changes,paths))
            proof["verified_hold_months"]+=len(changes)
            if not row["capped_slots"]:
                previous=paths[key+("Quiet",)]
                require(previous.keys()==changes.keys() and all(abs(changes[m]-previous[m])<=DOLLAR//(2*10**12)
                        for m in previous),"unaffected path changed")
                if key[0]=="Late":
                    proof["unchanged_late_months"]+=len(changes)
    return runs,follow,proof


def checked_rows(source,expected,keys):
    by_key={tuple(r[k] for k in keys):r for r in expected}
    require(len(source)==len(expected)==len(by_key),"wrong row count")
    inspected=0
    for actual in source:
        identity=tuple(actual.get(k) for k in keys)
        require(identity in by_key,"missing or duplicate result")
        for field,value in by_key.pop(identity).items():
            require(field in actual,(identity,field,"missing"))
            got=actual[field]
            if value=="-0.00" and got=="0.00":
                value="0.00"
            require(type(got) is type(value) and got==value,(identity,field,got,value))
            inspected+=1
    require(not by_key,"absent path")
    return inspected


def run():
    cases,follow,proof=results()
    expected=[data[0] for data in cases.values()]
    committed=json.loads(pinned(HERE.parent/"Primary.json",
        "23c834b9f6a040a199dd1addc348299d2d1337a811f9350dd97e5376f9da6f25"))
    prior=checked_rows(committed,expected,("span","cost","budget_usd"))
    observed=json.loads(pinned(HERE.parent/"Result.json",
        "cb13b9b1bfcba4dd16925e222175eeb7f166c0f4b49a180122b23177962fe208"))
    require(observed["research_only"] is True and type(observed["orders"]) is int
            and observed["orders"]==0,"research-only boundary")
    primary=checked_rows(observed["cases"],expected,("span","cost","budget_usd"))
    require(primary==prior,"lost a primary field")
    sensitivity=checked_rows(observed["followup"],follow,("span","cost"))
    require(observed["simulated_fills"]==sum(r["simulated_fills"] for r in expected),"fill mismatch")
    spread={}
    for f in follow:
        case=cases[f["span"],f["cost"],f["budget_usd"]][0]
        delta=amount(case["excess_hold_usd"])-amount(f["paired_excess_usd"])
        if delta:
            spread[f["span"],f["cost"]]=delta
    require(spread=={("Late","Base"):CENT,("Long","Stress"):CENT},"rounding discrepancy")
    return dict(cases=len(expected),case_fields=primary,followup=len(follow),followup_fields=sensitivity,
                completed_sales=sum(r["completed_sales"] for r in expected),
                capped_slots=sum(r["capped_slots"] for r in expected),
                capped_months=sum(stats["cap_months"] for row,changes,stats,entries in cases.values()),
                reduced_slots=sum(stats["reduced"] for row,changes,stats,entries in cases.values()),
                refused=sum(r["refused"] for r in expected),**proof)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
