"""Aggregate analysis of the operator's historical one-stock paper record."""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import sha256
import json
import math
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / "operator" / "paper" / "history"
PINS = {
    ARCHIVE/"Calendar.json":"f348c222a9edb812286ba355e8f8c87de10c46e82cbfb5ba25a7e791bd370120",
    ARCHIVE/"Plan.md":"f507c3150416fc6ae6a89e634aed4bec29ce1c39cc295a06707a6b6b9cae8955",
    ARCHIVE/"History.json":"18ea6e66c79022ab3debee62fec450cf069d00f89ee211afc7fa815184f574eb",
    HERE/"Plan.md":"bbbbcf793e5cbc881f571705e0573b419b940bf43245fa0fb80188a7f118144c",
    HERE/"Clarification.md":"955a94be2c0dcda454dc7d79c6a0d116ddcd901d76fc49698b842c445fdaac53",
}
SLOTS={"entry":"17:38:10","exit":"17:53:10"}
FEES=(0,5,20)


def insist(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    insist(len(dict(pairs))==len(pairs),"duplicate key")
    return dict(pairs)


def bad_number(text):
    raise ValueError("unsupported number")


def read():
    data={}
    for path,pin in PINS.items():
        raw=path.read_bytes()
        insist(sha256(raw).hexdigest()==pin,"modified "+path.name)
        if path.suffix==".json":
            data[path.name]=json.loads(raw, parse_float=Decimal,parse_constant=bad_number,
                                       object_pairs_hook=unique)
    record=data["History.json"]
    insist(record["calendar"]==PINS[ARCHIVE/"Calendar.json"] and record["plan"]==PINS[ARCHIVE/"Plan.md"]
           and record["symbol"]=="AAPL" and record["currency"]=="USD" and record["feed"]=="sip"
           and record["orders"]==0 and record["research_only"] is True and record["slots"]==list(SLOTS)
           and record["requests"]==len(record["rows"])<=40, "inconsistent source")
    return data["Calendar.json"],record


def sessions(calendar):
    insist(calendar["time_zone"]=="America/New_York" and calendar["stocks"]=="US","unexpected market")
    full,early=[],[]
    for item in calendar["sessions"]:
        day=item["date"]
        insist(date.fromisoformat(day).weekday()<5 and item["open"]=="09:30" and
               item["close"] in ("16:00","13:00"),"session clock")
        (early if item["close"]=="13:00" else full).append(day)
    insist(early==["2026-11-27","2026-12-24"] and len(full)==20 and full==sorted(set(full))
           and full[0]=="2026-11-30" and full[-1]=="2026-12-29","calendar scope")
    return full


def age(day, slot, timestamp):
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?Z",timestamp)
    insist(match and match[1]==day,"wrong date or timestamp")
    seconds=(datetime.strptime(SLOTS[slot],"%H:%M:%S")-datetime.strptime(match[2],"%H:%M:%S")).total_seconds()
    difference=int(seconds)*10**9-int((match[3] or "").ljust(9,"0"))
    insist(0<=difference<=5*10**9,"outside five seconds")
    return difference


def valid(row):
    if not row or row.get("status")!="present":
        return "missing"
    quotes=row.get("data")
    if type(quotes) is not list or len(quotes) not in (1,2):
        return "shape"
    try:
        offsets=[age(row["day"],row["slot"],q["t"]) for q in quotes]
        if len(offsets)>1 and offsets[0]>=offsets[1]:
            return "tie_or_reversal"
        q=quotes[0]
        if not (q["z"]=="C" and q["c"]==["R"] and all(
                type(q[k]) is str and q[k].strip() for k in ("ax","bx"))):
            return "market"
        if not all(type(q[k]) is int and q[k]>0 for k in ("as","bs")):
            return "size"
        if not all(type(q[k]) in (Decimal,int) and q[k]>0 for k in ("ap","bp")):
            return "price"
        ask,bid=F(q["ap"]),F(q["bp"])
        if ask<=bid:
            return "locked" if ask==bid else "crossed"
        if 20_000*(ask-bid)>25*(ask+bid):
            return "spread"
    except (ValueError,KeyError,TypeError,ArithmeticError):
        return "invalid"
    return None


def cover(calendar,rows):
    days=sessions(calendar)
    index, skipped, tickets, matched={},Counter(),[],[]
    for i,r in enumerate(rows):
        key=r["day"],r["slot"]
        insist(key not in index and key[0] in days and key[1] in SLOTS,"duplicate or unplanned slot")
        index[key]=i
    for d in days:
        quotes={}
        for slot in SLOTS:
            n=index.get((d,slot))
            row=None if n is None else rows[n]
            reason=valid(row)
            if reason:
                skipped[slot+"_"+reason]+=1
            else:
                quotes[slot]=row["data"][0]
        if len(quotes)!=2:
            continue
        e,x=quotes["entry"],quotes["exit"]
        qty=1/F(e["ap"])
        if e["as"]<qty or x["bs"]<qty:
            skipped["entry_depth" if e["as"]<qty else "exit_depth"]+=1
            continue
        matched.append((d,index[d,"entry"],index[d,"exit"]))
        tickets.append(dict(day=d,entry_ask=Decimal(e["ap"]),entry_bid=Decimal(e["bp"]),
                            exit_ask=Decimal(x["ap"]),exit_bid=Decimal(x["bp"])))
    return tickets,matched,dict(skipped)


def show(x):
    if x is None:
        return None
    with localcontext() as ctx:
        ctx.prec=70
        return format(Decimal(x.numerator)/Decimal(x.denominator),".12f")


def avg(values):
    return sum(values,F())/len(values) if values else None


def terms(ticket):
    A,B,a,b=(F(ticket[key]) for key in ("entry_ask","entry_bid","exit_ask","exit_bid"))
    q=1/A
    move=q*((a+b)-(A+B))/2
    buy=q*(A-B)/2
    sell=q*(a-b)/2
    exit_value=q*b
    insist(move-buy-sell==exit_value-1,"spread identity")
    return dict(day=ticket["day"],movement=move,entry_half=buy,exit_half=sell,
                gross=exit_value,midpoint_control=(a+b)/(A+B)-1)


def fee_summary(items, bps):
    n=len(items)
    rate=F(bps,10000)
    costs=[rate*(1+i["gross"]) for i in items]
    profits=[i["gross"]-1-f for i,f in zip(items,costs,strict=True)]
    for record,gain in zip(items,profits,strict=True):
        insist(gain==record["movement"]-record["entry_half"]-record["exit_half"]-
               rate-rate*record["gross"],"account identity")
    best=max(range(n),key=profits.__getitem__) if n else None
    other=[p for k,p in enumerate(profits) if k!=best]
    def threshold(tickets):
        gross=sum((i["gross"] for i in tickets),F())
        return 10_000*(gross-len(tickets))/(gross+len(tickets)) if tickets else None
    root=threshold(items)
    whole=None
    if root is not None and root>=0:
        whole=math.floor(root)
        excess=lambda cost:sum(i["gross"]-1-F(cost,10000)*(1+i["gross"]) for i in items)
        insist(excess(whole)>=0>excess(whole+1),"adjacent whole fee")
    positive=sorted([p for p in profits if p>0],reverse=True)
    masses=sum(positive,F())
    return dict(positive=len(positive),negative=sum(p<0 for p in profits),flat=profits.count(0),
                best_day=items[best]["day"] if n else None,
                best_net=show(profits[best]) if n else None,
                mean_net=show(avg(profits)),mean_cost=show(avg(costs)),
                mean_without_best=show(avg(other)),
                break_even_bps=show(root),max_nonnegative_whole_bps=whole,
                break_even_without_best_bps=show(threshold([i for k,i in enumerate(items) if k!=best])),
                wins_lost_to_fee=sum(i["gross"]>1 and p<=0 for i,p in zip(items,profits)),
                top_one_share=show(positive[0]/masses) if masses else None,
                top_three_share=show(sum(positive[:3])/masses) if masses else None,
                net_20=show(sum(profits)) if n==20 else None,
                fees_20=show(sum(costs)) if n==20 else None,
                net_19_without_best=show(sum(other)) if n==20 else None)


def aggregate(tickets):
    terms_list=list(map(terms,tickets))
    result={}
    for key in ("movement","entry_half","exit_half","midpoint_control"):
        vals=[t[key] for t in terms_list]
        result["mean_"+key]=show(avg(vals))
        result[key+"_20"]=show(sum(vals)) if len(vals)==20 else None
    result.update(midpoint_positive=sum(t["movement"]>0 for t in terms_list),
                  wins_lost_to_spread=sum(t["movement"]>0 and t["gross"]<=1 for t in terms_list))
    fees={str(bps):fee_summary(terms_list,bps) for bps in FEES}
    if len(tickets)==20:
        drag=sum(t["entry_half"]+t["exit_half"] for t in terms_list)
        result["spread_20"]=show(drag)
        result["spread_reversed_gain"]=sum(t["movement"] for t in terms_list)>0 and sum(
                                   t["gross"]-1 for t in terms_list)<=0
        result["best_exceeds_spread_20"]={str(b):max(t["gross"]-1-F(b,10000)*(1+t["gross"])
                                          for t in terms_list)>drag for b in FEES}
    return result,fees


def run():
    cal,record=read()
    insist(record["dates"]==sessions(cal),"history calendar differs")
    rows=record["rows"]
    tickets,matched,skipped=cover(cal,rows)
    attribution,fees=aggregate(tickets)
    locks=sum(q.get("ap")==q.get("bp") for r in rows for q in r.get("data",[]))
    return dict(research_only=True,orders=0,symbol="AAPL",currency="USD",
                historical_sha256=PINS[ARCHIVE/"History.json"],sessions=20,expected_slots=40,
                reported_present=sum(r["status"]=="present" for r in rows),
                quoted_records=sum(len(r.get("data",[])) for r in rows),locked_quotes=locks,
                available_pairs=len(matched),unresolved_pairs=20-len(matched),excluded=skipped,
                gross_per_ticket_usd=1,base_8_cap_usd="0.80",base_8_entries=0,actual_commission=None,
                confirmed_fills=0,attribution=attribution,commission_bps_each=fees)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True,allow_nan=False))
