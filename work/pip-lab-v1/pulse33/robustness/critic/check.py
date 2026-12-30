"""Independent archive and timeline checks. Offline and read-only."""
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
LAB = HERE.parents[2]
ARCHIVE = LAB / "three_places"
FROM = date(2019,11,1)
TO = date(2026,11,30)
DAY = timedelta(days=1)
SYMBOLS = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
UNIT = 10**8
DOLLAR = UNIT*UNIT*1000
CENT = DOLLAR//100
TRIO = ("BNB","BTC","ETH")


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
    pinned(HERE.parents[1]/"Contract.md","25eacf66798ad85f5db722012cd1af975622bafc6b4d33a6fc60f839915fe193")
    pinned(HERE.parent/"Plan.md","4a6f61d102aadf41a496a45a424dc8f977f34a6e3bb7457553e19bc7d3996023")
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


def replay(prices,rules,picks,span,strategy,budget,cost,skip=None,ledger=None):
    start = 0 if span=="Long" else 48
    rate = 2 if cost=="Base" else 5
    initial = budget*DOLLAR
    cash = high = previous = initial
    max_draw = F(0)
    fills = sales = refused = charges = 0
    positions = {}
    flow = Counter()
    changes = []
    entered = {}
    rejected = []
    peak = begin(start)
    peak_day = trough_day = None
    first_year_open = None
    report = dict(span=span,strategy=strategy,budget_usd=money(initial),cost=cost,months=83-start)
    for month in range(start,83):
        first = begin(month)
        last = begin(month+1)-DAY
        if strategy in ("Quiet","Loud"):
            selection = picks[month][strategy]
        elif strategy=="Fixed" or (strategy=="Hold" and month==start):
            selection = TRIO
        else:
            selection = ()
        # A single account. Set one batch limit from the free balance before the first debit.
        ticket = (cash//(10*CENT))*CENT
        for i in range(last.day):
            day = first+i*DAY
            if i==1:
                for s in selection:
                    if s==skip:
                        continue
                    op = prices[s][day].op
                    qty = size(ticket,op,rate,rules[s][2])
                    if not valid(qty,op,prices[s][first].volume,rules[s]):
                        reason = "notional" if qty*op<rules[s][-1] else "volume"
                        rejected.append(dict(month=first.isoformat()[:7],asset=s,reason=reason))
                        refused+=1
                        continue
                    gross = qty*op
                    debit = gross*(1000+rate)
                    require(0<debit<=ticket<=cash and s not in positions,"unfunded or overlapping buy")
                    cash -= debit
                    flow[s] -= debit
                    positions[s] = qty
                    entered[s] = day,debit,gross*rate
                    charges += gross*rate
                    fills += 1
            liquidate = day==last and (strategy!="Hold" or last==TO)
            wealth = cash
            for s,qty in sorted(positions.items()):
                px = prices[s][day].cl
                gross = qty*px
                credit = gross*(1000-rate)
                wealth += credit
                if liquidate:
                    available = prices[s][day-DAY].volume
                    if not valid(qty,px,available,rules[s]):
                        # This frozen archive has only volume failures. Fail closed for other reasons.
                        require(qty*100>available and valid(qty,px,qty*100,rules[s]),"other exit failure")
                        require(fills==2*sales+len(positions),"missing open lots")
                        report.update(status="withheld",blocked_exit=day.isoformat(),blocked_asset=s,
                            blocked_reason="volume",simulated_fills=fills,completed_sales=sales,
                            refused=refused,open_positions=len(positions),completed_months=len(changes),
                            end_usd=None,net_usd=None,monthly_net_usd=None,first12_net_usd=None,
                            fees_usd=None,worst_month_usd=None,drawdown_pct=None,loss_months=None)
                        report.update(first12_open_positions=None,later_monthly_net_usd=None,
                            worst_month=None,drawdown_from=None,drawdown_to=None,reached_4000_months=None,
                            biggest_contributor=None,biggest_contribution_usd=None,mean_goal_met=None,
                            first_year_goal_met=None,open_assets=sorted(positions),
                            blocked_units=format(D(qty)/UNIT,".8f"),
                            required_share_pct=format(D(qty)*100/available,".8f"),
                            denied_buys=rejected,refusal_reasons=dict(Counter(r["reason"] for r in rejected)))
                        return report,None,changes
                    acquired,debit,entry_fee = entered.pop(s)
                    if ledger is not None:
                        settled = dict(span=span,cost=cost,budget_usd=report["budget_usd"],strategy=strategy,
                                       entry=acquired.isoformat(),exit=day.isoformat(),name=s,
                                       units=format(D(qty)/UNIT,".8f"))
                        for field,amount in (("debit",debit),("credit",credit),("fees",entry_fee+gross*rate),
                                             ("net",credit-debit)):
                            settled[field]=format(D(amount)/DOLLAR,".12f")
                        ledger.append(settled)
                    cash += credit
                    flow[s] += credit
                    charges += gross*rate
                    sales += 1
                    fills += 1
            if liquidate:
                require(wealth==cash,"sale does not balance")
                positions.clear()
            if wealth>high:
                peak,high=day,wealth
            if (high-wealth)*max_draw.denominator>high*max_draw.numerator:
                max_draw = F(high-wealth,high)
                peak_day,trough_day = peak.isoformat(),day.isoformat()
        changes.append(wealth-previous)
        previous = wealth
        if len(changes)==12:
            first_year_open = len(positions)
    require(not positions and fills==2*sales,"unresolved sale")
    require(sum(changes)==sum(flow.values())==cash-initial,"cash mismatch")
    state = "settled" if sales else ("cash_only" if strategy=="Cash" else "unfunded")
    leader = min(flow,key=lambda s:(-flow[s],s)) if flow else None
    loss_day = begin(start+changes.index(min(changes))).isoformat()[:7] if min(changes)<0 else None
    report.update(first12_open_positions=first_year_open,
            later_monthly_net_usd=money(sum(changes[12:]),DOLLAR*(len(changes)-12)),
            refusal_reasons=dict(Counter(r["reason"] for r in rejected)),worst_month=loss_day,
            drawdown_from=peak_day,drawdown_to=trough_day,
            reached_4000_months=sum(c>=4000*DOLLAR for c in changes),
            biggest_contributor=leader,biggest_contribution_usd=money(flow[leader]) if leader else None,
            first_year_goal_met=(sum(changes[:12])>=48000*DOLLAR) if budget==40000 else None,
            mean_goal_met=(sum(changes)>=4000*DOLLAR*len(changes)) if budget==40000 else None)
    report.update(completed_months=len(changes),open_positions=0,
        status=state,end_usd=money(cash),net_usd=money(cash-initial),
        monthly_net_usd=money(cash-initial,DOLLAR*len(changes)),first12_net_usd=money(sum(changes[:12])),
        fees_usd=money(charges),worst_month_usd=money(min(changes)),
        drawdown_pct=money(max_draw.numerator*100,max_draw.denominator),
        simulated_fills=fills,completed_sales=sales,refused=refused,loss_months=sum(v<0 for v in changes))
    return report,flow,changes


def calculate(ledger=None):
    prices,rules = market()
    picks = [decisions(prices,begin(n)) for n in range(83)]
    runs = {}
    for span in ("Long","Late"):
        for strategy in ("Quiet","Loud","Fixed","Hold","Cash"):
            for budget in (8,40_000):
                for cost in ("Base","Stress"):
                    key = span,strategy,budget,cost
                    runs[key] = replay(prices,rules,picks,*key,ledger=ledger)
    return runs,(prices,rules,picks)


def omissions(runs,inputs):
    out = []
    for cost in ("Base","Stress"):
        key = "Late","Quiet",40000,cost
        row,profits,changes = runs[key]
        require(row["status"]=="settled","unsupported omission")
        strongest = min(profits,key=lambda s:(-profits[s],s))
        require(profits[strongest]>0,"no positive contributor")
        revised,flow,monthly = replay(*inputs,*key,skip=strongest)
        require(revised["status"]=="settled" and strongest not in flow,"omission incomplete")
        original = (sum(changes)-max(0,max(changes)))
        peers = {}
        for strategy in ("Fixed","Loud","Hold"):
            peer = runs["Late",strategy,40000,cost]
            require(peer[0]["status"]=="settled","unsupported comparison")
            peers[strategy]=money(sum(monthly)-sum(peer[2]))
        record = dict(span="Late",cost=cost,omitted=strongest,contribution_usd=money(profits[strongest]),
                      end_usd=revised["end_usd"],net_less_best_month_usd=money(original))
        record.update(completed_sales=revised["completed_sales"],net_usd=money(sum(monthly)),
            omitted_minus_usd=peers,best_month=begin(48+changes.index(max(changes))).isoformat()[:7],
            best_month_net_usd=money(max(changes)),
            calendar_net_usd={str(2024+i//12):money(sum(changes[i:i+12])) for i in range(0,len(changes),12)})
        out.append((record,peers))
    return out


def independent_rank_check(inputs):
    prices,rules,picks = inputs
    with localcontext() as ctx:
        ctx.prec,ctx.rounding = 50,ROUND_HALF_EVEN
        for n,chosen in enumerate(picks):
            end = begin(n)-DAY
            amounts = {}
            for symbol in SYMBOLS:
                daily = prices[symbol]
                penalty = D(0)
                for offset in range(27,-1,-1):
                    current = end-offset*DAY
                    delta = D(daily[current].cl)/D(daily[current-DAY].cl)-1
                    if delta<0:
                        penalty+=delta*delta
                amounts[symbol]=penalty
            for rule,rev in (("Quiet",False),("Loud",True)):
                selected = sorted(SYMBOLS,key=amounts.get,reverse=rev)[:3]
                require(chosen[rule]==tuple(sorted(selected)),"decimal and exact rankings differ")
    return len(picks)*2


def timeline_controls():
    require(losses([10]*27+[5,10])==F(1,4),"loss squared")
    require(losses(list(range(1,30)))==0,"positive observations penalized")
    first = begin(48)
    bars = {first-i*DAY:Bar(1,1,1,1,100) for i in range(1,30)}
    all_equal = {s:bars for s in reversed(SYMBOLS)}
    tied = decisions(all_equal,first)
    require(tied==dict(Quiet=SYMBOLS[:3],Loud=SYMBOLS[:3]),"alphabetical tie")
    # Any pre-signal lookback wider than 29 or leaking a future day raises KeyError above.
    bars[first]=Bar(1,1,1,100_000,1)
    bars[first+DAY]=Bar(1,1,1,0,1)
    require(decisions(all_equal,first)==tied,"lookahead")
    require(valid(5,2,500,(5,10,5,10)) and valid(10,1,1000,(5,10,5,10)),"inclusive cutoffs")
    require(not any(valid(q,px,v,(5,10,5,10))
                    for q,px,v in [(5,2,499),(5,1,500),(6,2,600),(15,2,1500),(4,10,400)]),
            "quantity, notional or support")
    require(size(1002*7*5,7,2,5)==5 and size(1002*7*5-1,7,2,5)==0,"size steps")
    # A single batch at 100. Fees leave room for 39 whole units per name.
    # A 10% allowance recalculated after each purchase would underfill the second and third.
    px=100*UNIT
    days = {first+i*DAY:Bar(px,px,px,px,3900*UNIT) for i in range((TO-first).days+1)}
    rule = (UNIT,10_000*UNIT,UNIT,UNIT*UNIT)
    prices={s:days for s in TRIO}
    limits={s:rule for s in TRIO}
    def hold():
        return replay(prices,limits,None,"Late","Hold",40_000,"Base")[0]
    healthy = hold()
    require(healthy["end_usd"]=="39953.20" and healthy["fees_usd"]=="46.80"
            and healthy["simulated_fills"]==6 and healthy["completed_sales"]==3,"batch or cost mismatch")
    days[TO]=Bar(px,px,px,px,1)
    require(hold()==healthy,"same-day volume leaked")
    days[TO-DAY]=Bar(px,px,px,px,3900*UNIT-1)
    failed = hold()
    require(failed["status"]=="withheld" and failed["open_positions"]==3
            and failed["end_usd"] is None and failed["completed_sales"]==0,"failed sale invented")
    days[first]=Bar(px,px,px,px,3900*UNIT-1)
    empty = hold()
    require(empty["status"]=="unfunded" and empty["refused"]==3
            and empty["simulated_fills"]==0,"unsupported purchases")


def audit():
    failures = input_controls()
    timeline_controls()
    ledger = []
    runs,inputs = calculate(ledger)
    ranks = independent_rank_check(inputs)
    tests = omissions(runs,inputs)
    return runs,tests,ledger,dict(invalid_bars=failures,rank_checks=ranks)


def unique(items):
    obj = dict(items)
    require(len(items)==len(obj),"duplicate field")
    return obj


def compare(actual,expected,keys):
    require(type(actual) is list and len(actual)==len(expected),"wrong result length")
    identifiers = {tuple(r[k] for k in keys):r for r in expected}
    require(len(identifiers)==len(expected),"independent duplicate")
    fields = 0
    for row in actual:
        key = tuple(row[k] for k in keys)
        require(key in identifiers,("unmatched case",key))
        wanted = identifiers.pop(key)
        for name,value in wanted.items():
            require(name in row and type(row[name]) is type(value) and row[name]==value,
                    (key,name,"reported",row.get(name),"expected",value))
            fields += 1
    require(not identifiers,"omitted case")
    return fields


def run():
    pinned(HERE/"initial.py","3e5f570d802633e986aa4baff3d2bbe5dbd9b1e8418440b114fe18724c44eff7")
    runs,tests,ledger,checks = audit()
    results = json.loads(pinned(HERE.parent/"Result.json",
        "db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af"),object_pairs_hook=unique)
    require(results["research_only"] is True and type(results["orders"]) is int and results["orders"]==0,
            "research boundary")
    primary = [v for v,p,c in runs.values()]
    followup = [v for v,peers in tests]
    checks["fields"] = compare(results["cases"],primary,("strategy","span","cost","budget_usd"))
    checks["followup_fields"] = compare(results["followup"],followup,("span","cost"))
    settled = list(csv.DictReader(io.StringIO(pinned(HERE.parent/"Settled.csv",
        "988506593e0e9035ea928bb848fe13c9fc6ce45489bdf46e15f854a813c117e6"))))
    checks["settled_fields"] = compare(settled,ledger,("strategy","span","cost","budget_usd","entry","name"))
    contrasts = []
    for span in ("Long","Late"):
        for cost in ("Base","Stress"):
            record,_,changes = runs[span,"Quiet",40000,cost]
            item = dict(span=span,cost=cost,status=record["status"],beats_both=None)
            if record["status"]=="settled":
                peer = {s:runs[span,s,40000,cost] for s in ("Loud","Fixed","Hold","Cash")}
                item["quiet_minus_usd"] = {s:money(sum(changes)-sum(row[2])) for s,row in peer.items()}
                item["beats_both"] = all(sum(changes)>sum(peer[s][2]) and
                   D(record["drawdown_pct"])<D(peer[s][0]["drawdown_pct"]) for s in ("Loud","Fixed"))
            contrasts.append(item)
    require(results["comparison"]==contrasts, "contrast discrepancy")
    require(results["simulated_fills"]==sum(r["simulated_fills"] for r in primary),
            "summary discrepancy")
    checks["comparisons"]=len(contrasts)
    return dict(cases=len(primary),followup=len(followup),checks=checks,
                statuses=dict(sorted(Counter(r["status"] for r in primary).items())),
                simulated_fills=sum(r["simulated_fills"] for r in primary),
                completed_sales=sum(r["completed_sales"] for r in primary),
                refused=sum(r["refused"] for r in primary),
                omission_minus_control={r["cost"]:peers for r,peers in tests})


def input_controls():
    stamp = date(1970,1,2)
    raw = dict(date="1970-01-02",open="1",low="1",high="3",close="3")
    meta = dict(open_ms="86400000",close_ms="172799999",volume="1",trades="1")
    require(parse(stamp,raw,meta)==Bar(D(1),D(3),D(1),D(3),D(1)),"valid endpoints")
    cases = 0
    for obj,field,bad in ((raw,"date","1970-01-03"),(raw,"open","0"),(raw,"close","NaN"),
                          (raw,"low","1.00001"),(raw,"high","2.99999"),(meta,"trades","0"),
                          (meta,"volume","0"),(meta,"open_ms","86399999"),(meta,"close_ms","172800000")):
        r,s = raw.copy(),meta.copy()
        (r if obj is raw else s)[field]=bad
        try:
            parse(stamp,r,s)
        except ValueError:
            cases+=1
        else:
            raise AssertionError("bad bar accepted")
    return cases


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
