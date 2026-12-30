"""Check recorded lots against frozen decisions. No vote, exit path or control account reruns."""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
CALC = HERE / "calculator"
DAILY = HERE.parent / "round10/calculator"
FULL = HERE.parent / "round16/calculator"
INPUT = BASE / "support/Availability-choices.csv"
READER = HERE.parent / "round5/calculator"
PINS = {
    BASE/"continuation/Missing.md":"8fa36790191e05ea0088f06b266dda7048c29ed1330cab5a44b780a0d79eb8ba",
    INPUT:"c203f6d01a71a680ffebd11452f669827948ea3b7f511cb202cc04b47134e360",
    DAILY/"Choices.csv":"44e55f040d6480908039f533724d6a397a27b5c439731638bcad688e62e3cfe9",
    DAILY/"Schedules.csv":"5b5af6c144e8a68547e8c467a3905572dbb27e34d9443aec42540ecb5ebf6787",
    DAILY/"Accounts.csv":"6be476de0e0da8bfec175f19ee0eddaf0f217a434defcc04e33fbf1ca88afb5c",
    FULL/"Sales.csv":"e88463aedbfe1cf8a29404b6b6f512a6a81f45eb30970d0f24073ff5f21d3a73",
    FULL/"Accounts.csv":"09143d0c1fcf91d5979f896ab3b047deccad28da3e018da00bb52d53703dd32c",
    FULL/"extend.py":"699ad3891d3aa1db85682debd94c080f7be0bb9a29d0a5f514b942529b2bee22",
    READER/"replay.py":"0ba543957918903dc316937c9ed66da9c8c4888a21cd5322abf40ecf7b07f063",
    CALC/"Receipt.json":"313c254c1de03fd74106d862e33802ad50d52ea7a81cf52b8bef86635ac078d9",
}
VENUES = {"early":("2024-07-08",1528),"later":("2025-08-01",2056)}
SYMBOLS = ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC")
BLOCKED = SYMBOLS + ("TAO+ZEC",)
FEES = ("0","200")
CASES = set(product(VENUES,BLOCKED,FEES))
HOUR = timedelta(hours=1)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(file):
    with file.open(encoding="utf-8-sig",newline="") as f:
        yield from csv.DictReader(f,strict=True)


def schedules():
    for file,pin in PINS.items():
        assert sha(file)==pin,file
    expected = {}
    for file in (DAILY/"Choices.csv", INPUT):
        table = defaultdict(list)
        for row in read(file):
            period, omitted, decision, symbol = (row[k] for k in ("period","omitted","decision_utc","symbol"))
            if file!=INPUT and omitted=="full":
                continue
            assert omitted in BLOCKED and (not symbol or symbol in SYMBOLS)
            assert symbol not in omitted.split("+")
            series = table[period,omitted]
            t0,n = VENUES[period]
            moment = datetime.fromisoformat(t0) + len(series)*6*HOUR
            assert decision==moment.strftime("%Y-%m-%dT%H:%MZ") and len(series)<n
            series.append((decision,symbol))
        if expected:
            assert table==expected
        expected=table
    assert set(expected)==set(product(VENUES,BLOCKED))
    assert sum(map(len,expected.values()))==28672
    assert sum(bool(s) for group in expected.values() for t,s in group)==12016
    for row in read(DAILY/"Schedules.csv"):
        if row["omitted"]=="full":
            continue
        seq = expected[row["period"],row["omitted"]]
        assert hashlib.sha256(",".join(s for t,s in seq).encode("ascii")).hexdigest()==row["sha256"]
        assert sum(bool(s) for t,s in seq)==int(row["nominations"])
    print("Matched 28,672 slots and 12,016 nonblank choices on 16 archived schedules")
    return expected


def valid(rule,q,price):
    return (rule["minimum"]<=q<=rule["maximum"] and q%rule["step"]==0
            and max(rule["min_funds"],rule["quote_min"])<=q*price<=rule["quote_max"])


def price(rule, raw, side):
    bias, direction = ((D("1.001"),ROUND_CEILING) if side=="buy" else (D(".999"),ROUND_FLOOR))
    return (raw*bias/rule["tick"]).to_integral_value(rounding=direction)*rule["tick"]


def lot(rule,raw,cap,fixed):
    ask = price(rule,raw,"buy")
    step = rule["step"]
    max_steps = ((cap-fixed)/(ask*D("1.001")*step)).to_integral_value(rounding=ROUND_FLOOR)
    q = step*max_steps
    stop = price(rule,ask*D(".85"),"sell")
    if q*ask<D(".42") or not valid(rule,q,ask) or not valid(rule,q,stop):
        return None
    return q,ask,q*ask*D("1.001")+fixed


def boundaries():
    rule = dict(minimum=D(1), maximum=D(100), step=D(1), tick=D(".01"),
                min_funds=D(".01"), quote_min=D(".01"), quote_max=D(50))
    assert lot(rule,D(".41"),D(".62"),D(0))==(D(1),D(".42"),D(".42042"))
    assert lot(rule,D(".40"),D(".62"),D(0)) is None
    assert lot(rule,D(".61"),D(".62"),D(0)) is None
    assert lot(rule,D(".60"),D(".62"),D(0)) is not None
    assert lot(rule,D(".60"),D(".61"),D(0)) is None
    assert lot(dict(rule,min_funds=D(".40")),D(".41"),D(".62"),D(0)) is None
    exact = D(".61061")
    assert lot(rule,D(".60"),exact,D(0)) is not None
    assert lot(rule,D(".60"),exact,D(".0002")) is None


def key(r):
    return r["period"],r["omitted"],r["micro"]


def cache_key(t):
    return (t["period"],t["micro"],t["decision"],t["symbol"],D(t["units"]),D(t["buy"]),
            D(t["debit"]),D(t["cap"]))


def exit_info(t):
    return (t["entry"],t["exit"],t["reason"],D(t["sell"]),D(t["credit"]),D(t["net"]),
            int(t["extended"]),int(t["attempts"]),int(t["duration"]))


def audit(case,seq,summary,sales,tapes,specs,cache):
    p,omitted,micro = case
    block = set(omitted.split("+"))
    f = D(micro)/1000000
    available = D(8)
    last = -1
    end = 168 + len(seq)*6
    chosen = {row["decision"]:row for row in sales}
    assert len(chosen)==len(sales) and list(chosen)==sorted(chosen)
    assert summary["missing"]==summary["unresolved"]=="0" and D(summary["outstanding_debit"])==0
    counts = Counter()
    for i,(dt,s) in enumerate(seq):
        h = 168+i*6
        if not s or h<=last or h+25>=end:
            status = "blank" if not s else "busy" if h<=last else "late"
            counts[status] += 1
            assert dt not in chosen
            continue
        assert s not in block
        rule = specs[s]
        tape = tapes[s]
        cap = min(D(".62"), available/10)
        if not lot(rule,tape[h-1].close,cap,f):
            counts["failed_close"] += 1
            assert dt not in chosen
            continue
        order = lot(rule,tape[h+1].opening,cap,f)
        if order is None:
            counts["failed_open"] += 1
            assert dt not in chosen
            continue
        trade = chosen.pop(dt)
        assert trade["symbol"]==s and D(trade["cap"])==cap
        assert order==tuple(D(trade[k]) for k in ("units","buy","debit"))
        units,buy,debit = order
        decision = datetime.fromisoformat(dt)
        assert datetime.fromisoformat(trade["entry"])==decision+HOUR
        elapsed = datetime.fromisoformat(trade["exit"]) - decision
        assert elapsed % HOUR == timedelta(0)
        last = h + elapsed//HOUR
        assert h+1<=last<end and int(trade["duration"])==last-h-1
        exit_bar = tape[last]
        raw_exit = exit_bar.opening
        due = h+25+24*int(trade["extended"])
        if trade["reason"]=="stop":
            assert last<due and exit_bar.low<=buy*D(".85")
            raw_exit = min(raw_exit,buy*D(".85"))
        else:
            assert trade["reason"]=="time" and last==due
        bid = price(rule,raw_exit,"sell")
        assert D(trade["sell"])==bid and valid(rule,units,bid)
        credit = units*bid*D(".999")-f
        assert credit==D(trade["credit"]) and credit-debit==D(trade["net"])
        assert D(trade["fees"])==units*(buy+bid)*D(".001")+2*f
        available += credit-debit
        assert available==D(trade["settled"])
        ck = cache_key(trade)
        assert cache.setdefault(ck,exit_info(trade))==exit_info(trade)
        counts["sales"] += 1
    assert not chosen and sum(counts.values()) == len(seq)
    for field in ("sales","blank","busy","late","failed_close","failed_open"):
        assert counts[field]==int(summary[field]),(case,field,counts[field],summary[field])
    assert available==D(summary["cash"])
    return counts


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    boundaries()
    seq=schedules()
    receipt=json.loads((CALC/"Receipt.json").read_bytes())
    assert sha(CALC/"reuse.py")==receipt["source_sha256"]
    for name,folder in (("inputs",BASE),("outputs",CALC)):
        for f,pin in receipt[name].items():
            assert sha(folder/f)==pin,f
    assert receipt["missing"]==receipt["unresolved"]==0 and not receipt["failures"]
    accounts = list(read(CALC/"Accounts.csv"))
    summaries = {key(r):r for r in accounts}
    assert len(summaries)==len(accounts)==32 and set(summaries)==CASES
    trades=defaultdict(list)
    for r in read(CALC/"Sales.csv"):
        trades[key(r)].append(r)
    assert set(trades)==CASES
    daily={key(r):r for r in read(DAILY/"Accounts.csv")}
    full={(r["period"],r["micro"]):r for r in read(FULL/"Accounts.csv")}
    # Prior controls contribute their stored prices only. No control replay.
    cache={cache_key(t):exit_info(t) for t in read(FULL/"Sales.csv")
           if t["period"] in VENUES and t["micro"] in FEES}
    initial=len(cache)
    used={cache_key(t) for v in trades.values() for t in v}
    origins=Counter(t["exit_source"] for v in trades.values() for t in v)
    assert len(used)==1123 and len(used & cache.keys())==546
    assert len(used-cache.keys())==origins["new"]
    assert all(receipt["usage"]["exit_"+k]==v for k,v in origins.items())
    sys.path.insert(0,str(READER))
    import replay
    specs,archives = replay.get_inputs()
    total=Counter()
    for case in sorted(CASES):
        p,removed,fee=case
        r=summaries[case]
        assert D(r["daily"])==D(daily[case]["cash"])
        assert D(r["full"])==D(full[p,fee]["cash"])
        assert D(r["passive"])==D(full[p,fee]["passive"])
        assert replay.PERIODS[p]==(168,168+6*len(seq[p,removed]))
        total.update(audit(case,seq[p,removed],r,trades[case],archives[p],specs,cache))
    assert sum(total.values())==57344
    assert total["sales"]==receipt["sales"]==sum(origins.values())
    assert len(cache)-initial==receipt["usage"]["exit_new"]
    print("32 ledgers matched. Decision counts",dict(total))
    print("New unique eligible lots",len(cache)-initial,"repeated prices",total["sales"]-(len(cache)-initial))
    for file in ("Accounts.csv","Sales.csv"):
        print(file,sha(CALC/file))


if __name__=="__main__":
    main()
