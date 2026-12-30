"""Offline selector expectations, timing and matching-sale attribution for PIP-176."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
import csv
import hashlib
import json

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ARCHIVE = LAB/"three_places"
MONEY = 8_000_000
BASES = ("Keep","Replace","Reset","Hold","BTC")
DATES = {"early":(date(2020,1,1),date(2023,12,31)), "later":(date(2024,1,1),date(2026,11,30))}
FEES = {"standard":6200,"stress":12400}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def key(r):
    return r["window"]+"/"+r["cost"]+"/"+r["mode"]


def group(name):
    groups=defaultdict(list)
    with (ARCHIVE/name).open(encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            if not r["excluded"]:
                groups[key(r)].append(r)
    return groups


def identity(r):
    return tuple(r[k] for k in ("ticker","entry","exit","reason","stake","gross"))


def inspect(status, sales, declines, decisions, daily):
    window, cost, mode = key(status).split("/")
    start,end = DATES[window]
    days = [start+timedelta(days=i) for i in range((end-start).days+1)]
    eligible = [d for d in days if d.weekday()==0 and (end-d).days>=6]
    dates = [d.isoformat() for d in days]
    first, last = daily[0],daily[-1]
    assert [r["date"] for r in daily]==dates
    if mode in ("Keep","Replace","Reset"):
        assert [date.fromisoformat(r["date"]) for r in decisions] == eligible
        for r in decisions:
            assert date.fromisoformat(r["date"]) - date.fromisoformat(r["known_close"]) == timedelta(days=2)
            slots = r["open_after"].split()
            assert len(slots)<=3 and len(slots)==len(set(slots))
    else:
        assert not decisions
    ledger=Counter()
    for seq,r in enumerate(sales,1):
        buy, sell=map(date.fromisoformat,[r["entry"],r["exit"]])
        assert buy in eligible and buy<=sell<=end and int(r["sequence"])==seq
        assert (sell-buy).days==int(r["elapsed"])
        assert int(r["stake"])==(1_860_000 if mode=="BTC" else 620_000)
        assert int(r["fixed"])==FEES[cost]
        assert int(r["gross"])-int(r["net"])==int(r["costs"])
        ledger[r["exit"]]+=int(r["net"])
    running=MONEY
    for r in daily:
        running+=ledger[r["date"]]
        assert running==int(r["settled"])
        count=int(r["positions"])
        reserve=(1_860_000 if mode=="BTC" else 620_000)+FEES[cost]
        assert int(r["cash"])+count*reserve==running
        if count==0:
            assert int(r["equity"])==running
    assert running==status["final"]==int(last["equity"])==int(last["cash"])
    assert len(sales)==status["sales"] and len(declines)==status["rejected"]
    assert len({(r["ticker"],r["date"]) for r in declines})==len(declines)
    for row in declines:
        assert date.fromisoformat(row["date"]) in eligible
        assert int(row["required"])==620_000+FEES[cost]
        assert int(row["limit"])<int(row["required"])
        assert int(row["limit"])==min(820_000,int(row["free"]),int(row["settled"])//10)
    picked = {r["entry"] for r in sales}
    last_sale=sales[-1]["exit"]
    return dict(
        first=first["date"],last=last["date"],first_equity=int(first["equity"]),daily_closes=len(daily),
        final=running,net=running-MONEY,fees=status["fees"],sales=len(sales),wins=status["wins"],
        gross=status["gross"],drawdown_pct=status["drawdown_pct"],without_best_net=status["without_best"],
        first_entry=min(picked),last_sale=last_sale,number_entry_dates=len(picked),review_mondays=len(decisions),
        days_after_last_sale=(end-date.fromisoformat(last_sale)).days,declined_tickets=len(declines),
        declined_mondays=len({r["date"] for r in declines}),first_declined=declines[0] if declines else None,
        last_declined=declines[-1]["date"] if declines else None)


def paired(sales,window,mode):
    low,high=[sales[f"{window}/{c}/{mode}"] for c in FEES]
    assert len(low)>=len(high)
    assert list(map(identity,low[:len(high)]))==list(map(identity,high))
    total=lambda group:sum(int(r["net"]) for r in group)
    count=len(high)
    joint,remaining=low[:count],low[count:]
    drag=total(joint)-total(high)
    assert drag+total(remaining)==total(low)-total(high)
    if remaining:
        assert remaining[0]["entry"]>=high[-1]["exit"]
    return dict(common=count, through=high[-1]["exit"], standard_on_common=MONEY+total(joint),
                stress_on_common=MONEY+total(high), common_cost_difference=drag,
                standard_only_sales=len(remaining),standard_only_net=total(remaining),
                ending_difference=total(low)-total(high))


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    seal=json.loads((ARCHIVE/"Computed.json").read_bytes())
    assert seal==json.loads((ARCHIVE/"Match.json").read_bytes())["operator"]
    for filename,signature in seal.items():
        assert digest(ARCHIVE/filename)==signature
    accounts={key(a):a for a in json.loads((ARCHIVE/"Accounts.json").read_bytes())
              if not a["excluded"] and a["mode"] in BASES}
    sales,declines,decisions,daily=map(group,("Sales.csv","Declined.csv","Decisions.csv","Daily.csv"))
    assert set(accounts)=={"/".join([w,c,m]) for w in DATES for c in FEES for m in BASES}
    states={k:inspect(a,sales[k],declines[k],decisions[k],daily[k]) for k,a in accounts.items()}
    assert sum(r["daily_closes"] for r in states.values())==25_260
    pairs={w+"/"+m:paired(sales,w,m) for w in DATES for m in BASES}
    result={"units":"integer millionths of a dollar, UTC, separate independent starts",
            "plan":digest(HERE/"Plan.md"),"reader":digest(Path(__file__)),"study_inputs":seal,
            "states":states,"matched_sales":pairs}
    data=(json.dumps(result,indent=2)+"\n").encode()
    saved=HERE/"Schedules.json"
    if saved.exists():
        assert saved.read_bytes()==data, "Keep the first result and start a separate review"
    else:
        with saved.open("xb") as f:
            f.write(data)
    print(len(states),"states",len(pairs),"pairs",pairs["later/Keep"])


if __name__=="__main__":
    main()
