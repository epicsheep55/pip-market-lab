"""Point-in-time filter arithmetic. Previously examined archive, no live inputs."""
from collections import defaultdict
import csv
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
NAMES = "COST GOOGL JNJ JPM KO NVDA WMT XOM".split()
RULES = ["filter","equal","spy","cash"]
COSTS = {1:"lower",5:"standard",20:"stress"}
FIXED = dict(SPY=.8,**dict.fromkeys(NAMES,.025))
PINS = {
    "desks33/stock_trial/Plan.md":"6ca1379ce40ebc8d818a4c7c8907d8c15c4ec626ea0596cbf0b1e49259d17d64",
    "multi_asset/Lock.json":"c3810abb8d0ad46a6abb8193e8edc2527f8957100e0d327be19ff9678b564475",
    "teams/stock_selection/results/Months.csv":"b76c8d1bd8dad04dc7a1d8e6f09f3d9411b8fc06681c5a41fc0d2ba4bbb7fc72",
    "teams/stock_selection/results/Accounts.csv":"497e5d5f9d0039b9afcf541673552311bd0a45f1c5f7863fa27ebbe6567b3a4a",
}


def load():
    if not __debug__:
        raise RuntimeError("Assertions required")
    for rel, pin in PINS.items():
        assert sha256((LAB/rel).read_bytes()).hexdigest()==pin,rel
    for rel, pin in json.loads((LAB/"multi_asset/Lock.json").read_bytes())["files"].items():
        assert sha256((LAB/rel).read_bytes()).hexdigest()==pin,rel
    return run_path(str(LAB/"multi_asset/engine.py"))


def monthly_spreads():
    by_month = defaultdict(dict)
    prev=None
    with (LAB/"multi_asset/Adjusted.csv").open(encoding="ascii",newline="") as f:
        for raw in csv.DictReader(f):
            if raw["Date"]>="2026-07-01":
                break
            values={s:Fraction(raw[s]) for s in FIXED}
            assert all(p>0 for p in values.values())
            if prev:
                index = values["SPY"]/prev["SPY"]
                peaks = by_month[raw["Date"][:7]]
                for s in NAMES:
                    diff = abs(values[s]/prev[s]-index)
                    peaks[s]=max(peaks.get(s,0),diff)
            prev=values
    return by_month


def decide(twelve):
    assert len(twelve)==12 and all(set(row)==set(NAMES) for row in twelve)
    withheld=[s for s in NAMES if twelve[-1][s]>max(r[s] for r in twelve[:-1])]
    return withheld,{s:w for s,w in FIXED.items() if s not in withheld}


def proposals(spans):
    data=monthly_spreads()
    assert list(data)==[m[0][0][:7] for m in spans[1:]]
    decisions, plans = [], {"filter":[],"equal":[]}
    for j in range(13,len(spans)):
        cutoff = spans[j-1][-1][0]
        first = spans[j-13][-1][0]
        month = spans[j][0][0][:7]
        interval=[m[0][0][:7] for m in spans[j-12:j]]
        assert first<interval[0] and interval[-1]==cutoff[:7] and cutoff<spans[j][0][0]
        excluded,w = decide([data[m] for m in interval])
        decisions.append(dict(month=month,first_base=first,signal_end=cutoff,out=excluded))
        plans["filter"].append(w)
        plans["equal"].append(FIXED.copy())
    assert len(decisions)==126 and any(r["out"] for r in decisions)
    for rule in ("filter","equal"):
        for s in NAMES:
            plans[rule+"_minus_"+s]=[{a:v for a,v in target.items() if a!=s} for target in plans[rule]]
    return decisions,plans


def historical_rows():
    book = run_path(str(HERE/"residual/controls.py"))["controls"]()
    assert len(book)==363
    months=defaultdict(list)
    with (LAB/"teams/stock_selection/results/Months.csv").open(encoding="utf8",newline="") as f:
        for row in csv.DictReader(f):
            if row["strategy"] in ("spy","cash","equal"):
                months[(row["strategy"],row["cost"],row["mode"])].append(row)
    return book,months


def suite(decisions):
    for key in RULES:
        for bp in COSTS:
            yield key,"full","retain",bp,0,126
        yield key,"full","pay",5,0,126
        yield key,"early","retain",5,0,60
        yield key,"late","retain",5,60,66
        for j in range(115):
            yield key,decisions[j]["month"],"retain",5,j,12
    for key in ("filter","equal"):
        for symbol in NAMES:
            yield key+"_minus_"+symbol,"full","retain",5,0,126


def cast(source):
    out={k:float(source[k]) for k in ("turnover","fees","drawdown")}
    out.update(payout=float(source["paid"]),gain=float(source["net"]))
    out.update({k:int(source[k]) for k in ("buys","sales","closures")})
    if "month" in source:
        out.update(month=source["month"],opening=float(source["opening"]),closing=float(source["closing"]))
    else:
        out.update(cash=float(source["cash"]))
    return out


def compute():
    engine=load()
    _,spans,_=engine["price_history"]()
    decisions, plans = proposals(spans)
    months = spans[13:]
    plans["cash"]=[{} for _ in months]
    plans["spy"]=[{"SPY":1.} for _ in months]
    book,logs=historical_rows()
    cases=[]
    reused=0
    for key,period,mode,bp,start,count in suite(decisions):
        cost=COSTS[bp]
        stamp=decisions[start]["month"]
        if key in ("spy","cash","equal"):
            account=book[(key,cost,mode,stamp,count)]
            assert account["end"]==decisions[start+count-1]["month"]
            monthly=logs[(key,cost,mode)] if period=="full" else []
            if period in ("early","late"):
                # The prior file stores endpoints only for the two fresh slices.
                replay,monthly=engine["run"](months,plans,key,cost,mode,start,count)
                assert abs(replay["cash"]-float(account["cash"]))<1e-6
            reused+=1
        else:
            account,monthly=engine["run"](months,plans,key,cost,mode,start,count)
        row=dict(rule=key,period=period,mode=mode,basis=bp,**cast(account))
        if period in ("full","early","late") and key in RULES:
            assert len(monthly)==count
            row["months"]=[cast(m) for m in monthly]
            for j,m in enumerate(row["months"]):
                assert m["month"]==decisions[start+j]["month"]
                assert abs(m["closing"]+m["payout"]-m["opening"]-m["gain"])<1e-6
                assert m["closing"]>=0 and m["fees"]>=0
            for metric in ("payout","gain","turnover","fees","buys","sales","closures"):
                assert abs(sum(m[metric] for m in row["months"])-row[metric])<1e-5,metric
        assert abs(row["cash"]+row["payout"]-40000-row["gain"])<1e-5
        cases.append(row)
    assert reused==363 and len(cases)==500
    return dict(decisions=decisions,runs=cases)


def probes():
    equal = {s:Fraction(1,100) for s in NAMES}
    test = [equal.copy() for _ in range(12)]
    assert decide(test)==([],FIXED)
    test[-1]["COST"]+=Fraction(1,10**28)
    names,weights=decide(test)
    assert names==["COST"] and "COST" not in weights and weights["SPY"]==.8
    assert all(weights[s]==.025 for s in NAMES[1:])
    del test[0]["COST"]
    try:
        decide(test)
    except AssertionError:
        return True
    raise AssertionError("Missing name accepted")
