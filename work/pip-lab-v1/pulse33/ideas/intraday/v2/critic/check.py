"""Synthetic receipts only. Never import the market-data reader."""
from datetime import datetime, timedelta
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
NS=10**9
TICK=Q(1,10**10)


def need(ok,message):
    if not ok:
        raise AssertionError(message)


def amount(v,n=15):
    u=Q(v)*10**n
    need(u.denominator==1,"precision")
    a,b=divmod(abs(u.numerator),10**n)
    return ("-" if u<0 else "")+str(a)+"."+f"{b:0{n}d}"


def pair(fixture,ask="4.997",bid="7.003",first="0.02",second="0.02"):
    data=fixture()
    a,b=Q(ask),Q(bid)
    for receipt,(left,right) in zip(data,((a-Q(first),a),(b,b+Q(second)))):
        need(0<left<right,"synthetic spread")
        row=next(r for r in receipt["rows"] if r["symbol"]=="AAPL")
        bps=round((right-left)*2000000/(right+left))
        row.update(bid=amount(left,10), ask=amount(right,10),
                   spread_bps=f"{bps//100}.{bps%100:02d}")
    return data


def controls(receipts):
    early,late=[next(r for r in p["rows"] if r["symbol"]=="AAPL") for p in receipts]
    b1,a1,b2,a2=(Q(x) for x in [early["bid"],early["ask"],late["bid"],late["ask"]])
    movement=(a2+b2-a1-b1)/2
    crossings=(a1-b1+a2-b2)/2
    gross=b2-a1
    need(gross==movement-crossings,"spread counted twice")
    out={}
    for name,rate,entry,exit_value in (
            ("base",Q(1,2000),a1,b2),
            ("stress",Q(1,500),(3*a1-b1)/2,(3*b2-a2)/2)):
        opening=1+entry*(1+rate)
        recovered=exit_value*(1-rate)-1
        change=exit_value-entry-2-rate*(entry+exit_value)
        need(change==recovered-opening,"cost decomposition")
        out[name]=dict(opening=opening,recovered=recovered,net=change)
    return dict(gross=gross,movement=movement,crossings=crossings,**out)


def at(ns):
    sec,fraction=divmod(ns,NS)
    return ((datetime(2026,12,30,18)+timedelta(seconds=sec)).isoformat()+
            f".{fraction:09d}Z")


def clocks(receipts,ages=(0,0),elapsed=900*NS,mono=900*NS):
    for i,(r,age) in enumerate(zip(receipts,ages)):
        r["observed_utc"]=at(i*elapsed)
        if mono is not None:
            r["monotonic_ns"]=100*NS+i*mono
        q=next(x for x in r["rows"] if x["symbol"]=="AAPL")
        q.update(source_utc=at(i*elapsed-age),age_ms=age//10**6)
    return receipts


def edge_cases(fixture):
    for side in (-1,0,1):
        yield ("base_sign_"+str(side),pair(fixture,bid=Q("7.003")+side*TICK))
        yield ("stress_sign_"+str(side),pair(fixture,ask="4.978",bid=Q("7.022")+side*TICK))
    for index,ask in enumerate(("6.9965017491","6.9965017492","39979.0104947526","39979.0104947527")):
        yield ("affordability_"+str(index),pair(fixture,ask,"9.60"))
    for index,bid in enumerate(("1.0005002501","1.0005002502","1.0120040080","1.0120040081")):
        yield ("nonnegative_"+str(index),pair(fixture,"5",bid))
    yield "positive_both",pair(fixture,"5","8")
    yield "different_spreads",pair(fixture,"4.900001","8.0002","0.02100001","0.4400009")
    yield "flat_mid",pair(fixture,"6.01","5.96","0.02","0.08")
    for cap in (8,40000):
        last_ask=(((cap-1)/Q("1.002")-Q(".01"))//TICK)*TICK
        for n in (0,1):
            yield f"stress_budget_{cap}_{n}",pair(fixture,last_ask+n*TICK,cap+5)


def money(v):
    return amount(v).rstrip("0").rstrip(".")


def item(report):
    need(report["orders"]==report["verified_fills"]==0 and report["research_only"] is True
         and report["eligible"] is False and report["indicative_only"] is True,"scope")
    rows=report["rows"]
    need(len(rows)==len({r["symbol"] for r in rows})==report["summary"]["requested"]==18,"retained")
    need(not {"TEVA","SPY","VNQ"}.intersection(x["symbol"] for x in rows),"outside scope")
    need(not any(r["descriptive"] or r["supported"] for r in rows if r["symbol"]!="AAPL"),
         "missing case priced")
    need(all(r["eligible"] is False for r in rows),"unsupported promotion")
    for key in ("8","40000"):
        summary=report["summary"]["by_budget"][key]
        measured=[r for r in rows if r["budgets"][key]["supported"]]
        sign=[Q(r["net"]) for r in measured]
        need(summary["supported"]==len(measured) and summary["unknown_or_unsupported"]==18-len(measured),
             "budget denominator")
        need((summary["positive"],summary["flat"],summary["negative"])==
             (sum(n>0 for n in sign),sum(n==0 for n in sign),sum(n<0 for n in sign)),
             "misclassified after display rounding")
        need(summary["resilient"]==sum(r["budgets"][key]["resilient"] for r in measured),
             "unsupported resilience")
    return next(r for r in rows if r["symbol"]=="AAPL")


def verify_amounts(label,row,exact,supported=True,tighter=True):
    base,stress=exact["base"],exact["stress"]
    fields=dict(net=base["net"],stress_net=stress["net"],entry_cost=base["opening"],
                stress_entry_cost=stress["opening"],price_change=exact["gross"],
                midpoint_change=exact["movement"],half_spreads=exact["crossings"],
                fees=exact["gross"]-base["net"],proceeds=base["recovered"],
                stress_proceeds=stress["recovered"])
    for key,val in fields.items():
        need(row[key]==money(val),(label,key,row[key],money(val)))
    for limit in (8,40000):
        feasible=base["opening"]<=limit
        stress_feasible=stress["opening"]<=limit
        backed=supported and feasible and base["recovered"]>=0
        resilient=backed and tighter and stress_feasible and min(base["net"],stress["net"])>0
        states=dict(affordable=feasible,stress_affordable=stress_feasible,
                    supported=backed,resilient=resilient)
        for field,expected in states.items():
            actual=row["budgets"][str(limit)][field]
            need(actual is expected,(label,limit,field,actual,expected))


def timings():
    normal=900*NS
    yield "no_monotonic",(0,0),normal,None
    yield "monotonic_short",(0,0),normal,normal-1
    yield "forward_tolerance",(0,0),normal,normal+NS
    yield "forward_excess",(0,0),normal,normal+NS+1
    yield "reverse_tolerance",(0,0),normal+NS,normal
    yield "reverse_excess",(0,0),normal+NS+1,normal
    yield "source_short",(0,1),normal,normal
    yield "receipt_short",(1,0),normal-1,normal
    yield "first_stale",(30*NS+1,0),normal,normal
    yield "second_stale",(0,30*NS+1),normal+31*NS,normal+31*NS
    for age in (0,10*NS-1,10*NS,10*NS+1,30*NS-1,30*NS,30*NS+1):
        yield "both_"+str(age),(age,age),normal,normal


def attack(analyze,fixture):
    money_results,timing_results,malformed={},{},{}
    for label,data in edge_cases(fixture):
        clocks(data)
        exact=controls(data)
        row=item(analyze(*data))
        need(all(row[k] is True for k in ("matched","descriptive","supported","tighter")),label)
        verify_amounts(label,row,exact)
        money_results[label]=[row["net"],row["stress_net"]]
    for label,ages,gap,mono in timings():
        data=clocks(pair(fixture,"5","8"),ages,gap,mono)
        expected=controls(data)
        result=analyze(*data)
        row=item(result)
        delta=gap+ages[0]-ages[1]
        descriptive=max(ages)<=30*NS and min(gap,delta)>=900*NS
        support=descriptive and mono is not None and mono>=900*NS and abs(gap-mono)<=NS
        tight=support and max(ages)<=10*NS
        need((result["receipt_gap_ns"],result["monotonic_gap_ns"])==(gap,mono),label)
        need(row["source_gap_ns"]==delta and row["age_ns"]==list(ages),(label,"clock precision"))
        need((row["descriptive"],row["supported"],row["tighter"])==(descriptive,support,tight),
             (label,"levels"))
        if descriptive:
            verify_amounts(label,row,expected,support,tight)
        else:
            need(not any(b["supported"] or b["resilient"] for b in row["budgets"].values()),
                 (label,"unexpected support"))
            need(all(b["affordable"] is None and b["stress_affordable"] is None
                     for b in row["budgets"].values()),(label,"pricing without timing"))
        timing_results[label]=[descriptive,support,tight]
    for label,side,field,value in (
            ("zero_entry_size",0,"ask_round_lots",0),
            ("zero_exit_size",1,"bid_round_lots",0),
            ("bool_lots",0,"ask_round_lots",True),
            ("unknown_depth",1,"bid_round_lots",None),
            ("size_range",1,"bid_round_lots",1000000001),
            ("spread_changed",1,"spread_bps","0.00"),
            ("locked",0,"bid","5.0000000000"),
            ("wrong_currency",0,"currency","ILS"),
            ("wrong_listing",1,"primary","XNYS"),
            ("wrong_feed",0,"venue","OTHER"),
            ("claims_eligibility",1,"eligible",True),
            ("inconsistent_age",0,"age_ms",1),
            ("future",0,"source_utc",at(1))):
        data=clocks(pair(fixture,"5","8"))
        r=next(z for z in data[side]["rows"] if z["symbol"]=="AAPL")
        r[field]=value
        try:
            invalid=item(analyze(*data))
        except ValueError:
            malformed[label]="invalid"
        else:
            need(not invalid["supported"] and not invalid["descriptive"],(label,"accepted"))
            malformed[label]="held"
    return dict(synthetic=True,orders=0,pair_columns=["net","stress_net"],
                timing_columns=["descriptive","supported","tighter"],
                monetary=money_results,timing=timing_results,invalid=malformed)


def boundaries(analyze,fixture):
    answers={}
    floor=-46*60*NS
    stop=3*3600*NS
    for label,start,age,eligible in (
            ("exact_freeze",floor,0,False),
            ("source_at_freeze",floor+1,1,False),
            ("first_nanosecond",floor+1,0,True),
            ("just_before_bell",stop-900*NS-1,0,True),
            ("closing_bell",stop-900*NS,0,False)):
        data=clocks(pair(fixture,"5","8"))
        for i,r in enumerate(data):
            receipt=start+900*NS*i
            r["observed_utc"]=at(receipt)
            row=next(y for y in r["rows"] if y["symbol"]=="AAPL")
            row.update(source_utc=at(receipt-age),age_ms=age//1000000)
        try:
            focus=item(analyze(*data))
            need(focus["descriptive"] is eligible and focus["supported"] is eligible,label)
            answers[label]=focus["supported"]
        except ValueError:
            need(not eligible,label)
            answers[label]="invalid"
    for label in ("missing_one_monotonic","bool_monotonic","unpaired_symbol","same_symbol_twice"):
        data=clocks(pair(fixture,"5","8"))
        if label=="missing_one_monotonic":
            del data[0]["monotonic_ns"]
        elif label=="bool_monotonic":
            data[1]["monotonic_ns"]=True
        elif label=="unpaired_symbol":
            data[0]["rows"].pop()
        else:
            data[1]["rows"][-1]=data[1]["rows"][0].copy()
        try:
            focus=item(analyze(*data))
            need(not focus["supported"] and not any(x["resilient"] for x in focus["budgets"].values()),label)
            answers[label]="held"
        except ValueError:
            answers[label]="invalid"
    return answers


def extreme_spread(analyze,fixture):
    out={}
    for change in (-1,0,1):
        # Same $8 exit bid, with an adjusted bid of -1 tick, zero or +1 tick.
        spread=16-2*change*TICK
        records=clocks(pair(fixture,"5","8",second=spread))
        r=item(analyze(*records))
        need(r["supported"] and r["net"]=="0.9935","unaffected base leg")
        need(all(x["supported"] and not x["resilient"] for x in r["budgets"].values()),
             "unsupported stress gain")
        if change<=0:
            need(r["stress_proceeds"] is None and r["stress_net"] is None,"unusable stressed bid")
        else:
            verify_amounts("near_zero_bid",r,controls(records))
        out[str(change)]=[r["stress_proceeds"],r["stress_net"]]
    return out


def check():
    plan=HERE.parent/"Plan.md"
    source=HERE.parent/"analyze.py"
    fixtures=HERE.parent/"residual/fixture.py"
    pins={p.name:sha256(p.read_bytes()).hexdigest() for p in (plan,source,fixtures)}
    need(pins["Plan.md"]=="9bfdbb4b254036adf8bd5bf8c29107f2533526534e43f5e1a9e9b447178b6605","plan")
    need(pins["fixture.py"]=="b15bc4faff5aa3b79c57705804d6fc169e5e5546f539c2cded397979864def1c","fixtures")
    need(pins["analyze.py"]=="5b78f32309cfa0d02f6b58926c61804e9ece9a19feaba6405ff06a2556152296","analyzer")
    analyze=run_path(str(source))["analyze"]
    fixture=run_path(str(fixtures))["fixture"]
    return dict(pins=pins,results=attack(analyze,fixture),boundaries=boundaries(analyze,fixture),
                stressed_bid_ticks=extreme_spread(analyze,fixture))


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True,indent=2))
