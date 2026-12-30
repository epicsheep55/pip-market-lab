"""Reconcile archived cash flows at every boundary where a 72-hour result can change."""
from bisect import bisect_right
from csv import DictReader
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path

HERE=Path(__file__).resolve()
HISTORY=HERE.parents[5]/"progress50/ideas/round59"
FIXED=HERE.parents[3]
WIDTH=timedelta(hours=72)
at=datetime.fromisoformat


def read(path,digest):
    raw=path.read_bytes()
    if sha256(raw).hexdigest()!=digest:
        raise ValueError(f"changed source {path.name}")
    return raw.decode("utf-8-sig")


def facts():
    if not __debug__:
        raise ValueError("run without -O")
    summary=json.loads(read(FIXED/"ideas/three_days/Result.json","5d825913153f4741a8ba3774d6f939d2880871575a89698a6a02040475f4cff4"))
    robust=json.loads(read(FIXED/"robustness/three_days/Result.json","7992e4a39a9cbd845c78692217765fda4b7de8e3904a352f2a5dfea2255dfb57"))
    other={f"{a['window']}|{a['feed']}|{a['micro']}":a for a in robust["accounts"]}
    assert set(other)==set(summary)
    assert robust["independent"]["meet_target"]==robust["independent"]["balance_at_least_11"]==0
    report=read(HISTORY/"Review.md","ca9c95bf69378026644524e36dc5c383c8f01d86d72d68040bfb77cc11520fd3")
    agree=json.loads(read(HISTORY/"Agreement.json","8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"))
    assert agree["study"]=="PIP-426" and agree["hold_hours"]==72 and "**Rejected.**" in report
    assert not agree["passed"] and not agree["accepted_for_live_use"] and not agree["new_market_evidence"]
    def table(file):
        return list(DictReader(read(HISTORY/file,agree["files"][file]).splitlines()))
    def case(r):
        return "|".join(r[k] for k in ("window","feed","micro"))
    trades=table("Sales.csv")
    accounts=table("Accounts.csv")
    assert set(summary)==set(map(case,accounts))==set(map(case,trades)) and len(summary)==len(accounts)==8
    assert len(trades)==420 and D(11)/D(8)-1==D(".375")
    for account in accounts:
        key=case(account)
        a=summary[key]
        full=account["window"]=="full"
        start=at("2025-08-01T00:00Z" if full else "2026-08-01T00:00Z")
        end=at("2026-12-01T00:00Z")
        assert (end-start).days==a["days"] and a["days"]==(487 if full else 122)
        rows=[r for r in trades if case(r)==key]
        exits=[at(r["exit"]) for r in rows]
        assert exits==sorted(exits) and start<exits[0]<exits[-1]<end
        assert len(rows)==a["sales"]==int(account["sales"])
        values=[D(r["credit"])-D(r["debit"]) for r in rows]
        assert values==[D(r["net"]) for r in rows]
        balance=list(accumulate(values,initial=D(8)))
        assert balance[1:]==[D(r["settled"]) for r in rows]
        assert balance[-1]==D(account["cash"])==D(a["close"])
        assert max(balance)==D(a["peak"])<11 and exits[balance.index(max(balance))-1]==at(a["peak_at"])
        assert sum((v for v,r in zip(values,rows) if r["symbol"]!="ZEC"),D(8))==D(account["no_zec"])
        first=start+WIDTH
        assert bisect_right(exits,first)==a["first"]["sales"]==0 and D(a["first"]["net"])==0
        pending=sum((D(r["debit"]) for r in rows if at(r["entry"])<=first<at(r["exit"])),D(0))
        assert D(a["first"]["end"]["free_cash"])==8-pending
        assert pending==(0 if full else D(".58970912" if account["micro"]=="0" else ".58990912"))
        if full:
            assert at(rows[0]["entry"])==first+timedelta(hours=1)
            assert len(rows)==(91 if account["feed"]=="kucoin" else 89)<100
        if account["feed"]=="binance":
            assert D(account["no_zec"])<8 and (balance[-1]>8)==full
        # The left endpoint excludes a sale exactly 72 hours old.
        ends={first,end}|{x for t in exits for x in (t,t+WIDTH) if first<=x<=end}
        def gain(t):
            return balance[bisect_right(exits,t)]-balance[bisect_right(exits,t-WIDTH)]
        best=max(sorted(ends),key=gain)
        assert gain(best)==D(a["best"]["net"])<3 and best==at(a["best"]["end"]["time"])
        assert gain(best)==D(other[key]["best_net"]) and best==at(other[key]["closed_right"])
        assert balance[-1]==D(other[key]["final"]) and max(balance)==D(other[key]["high_water"])
        assert D(other[key]["first_72"])==0 and D(other[key]["gap_to_3"])==3-gain(best)
        assert not a["gained_3_in_72h"] and not a["reached_11"]
    winner=summary["full|kucoin|0"]
    for metric in ("close","peak"):
        assert max(D(x[metric]) for x in summary.values())==D(winner[metric])
    assert max(D(x["best"]["net"]) for x in summary.values())==D(".6214865176")
    best=winner["best"]
    assert best["symbols"]==["ZEC"] and best["sales"]==1
    [sale]=[r for r in trades if case(r)=="full|kucoin|0" and r["exit"]==best["end"]["time"]]
    assert sale["entry"]==best["start"]["time"] and D(sale["credit"])-D(sale["debit"])==D(best["net"])
    return summary


if __name__=="__main__":
    print("Verified",len(facts()),"separate settlement histories")
