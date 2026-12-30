"""Challenge closed ledgers and fixed renewal boundaries, without rerunning any strategy."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import csv
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
CALC = HERE/"calculator"
PAST = HERE.parent/"round7/calculator"
TIMES = {
    "early":("2024-07-08T00:00Z","2025-07-25T00:00Z"),
    "later":("2025-08-01T00:00Z","2026-12-28T00:00Z"),
    "recent":("2026-08-01T00:00Z","2026-12-28T00:00Z")
}
HOUR = timedelta(hours=1)
FEES = ("0","200","310","3100")
PINS = {
    BASE/"continuation/Plan.md":"b8eb685653aa86ac6fb14bdd700f8ba411c6be65bffb30272cc24be207a69afa",
    BASE/"support/Choices.csv":"2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    PAST/"Choices.csv":"2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    PAST/"Accounts.csv":"a9fcbe58488217157624d3057717534b9ae455defd27beb7358318ca3badcf4c",
    PAST/"Sales.csv":"ef86d0ac39c5fa4a1c58319a71e71eed22a3c998077926cf3c309c9ec3151735",
    CALC/"extend.py":"699ad3891d3aa1db85682debd94c080f7be0bb9a29d0a5f514b942529b2bee22",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(file):
    with file.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def by_case(file, prior=False):
    cases = defaultdict(list)
    for r in rows(file):
        if prior and r["strategy"] != "plurality":
            continue
        cases[r["period"],r["micro"]].append(r)
    return cases


def by_order(ledger):
    grouped = {(t["decision"],t["symbol"]):t for t in ledger}
    assert len(grouped)==len(ledger)
    return grouped


def changes(trades, old):
    now, before = by_order(trades), by_order(old)
    extra_days = sum(D(t["net"]) - D(t["day_net"]) for t in trades)
    added = sum(D(now[k]["day_net"]) for k in now.keys()-before.keys())
    displaced = -sum(D(before[k]["net"]) for k in before.keys()-now.keys())
    resized = sum(D(now[k]["day_net"]) - D(before[k]["net"]) for k in now.keys()&before.keys())
    for k in now.keys()&before.keys():
        a,b = now[k],before[k]
        assert a["entry"] == b["entry"] and D(a["buy"]) == D(b["buy"])
        assert a["day_exit"]==b["exit"] and a["day_reason"] == b["reason"]
        assert D(a["day_sell"])==D(b["sell"])
        if D(a["units"])==D(b["units"]):
            assert D(a["day_net"])==D(b["net"])
    assert extra_days + added + displaced + resized == D(trades[-1]["settled"]) - D(old[-1]["settled"])
    return extra_days,added,displaced,resized


def continuation(tx,attempts,end):
    entry, exit_at = (datetime.fromisoformat(tx[f]) for f in ("entry","exit"))
    scheduled = entry + 24*HOUR
    hurdle = D(tx["debit"])
    extended_days = 0
    for day, a in enumerate(attempts,1):
        assert a["symbol"] == tx["symbol"] and int(a["day"]) == day
        assert D(a["units"])==D(tx["units"]) and D(a["debit"])==D(tx["debit"])
        assert datetime.fromisoformat(a["scheduled"]) == scheduled
        assert datetime.fromisoformat(a["decision_at"]) == scheduled-HOUR
        assert datetime.fromisoformat(a["quote_hour"]) == scheduled-2*HOUR
        assert D(a["hurdle"])==hurdle and scheduled-HOUR <= exit_at
        room = scheduled + 24*HOUR < end
        approved = room and D(a["estimate"])>hurdle
        stopped = exit_at==scheduled-HOUR and tx["reason"]=="stop"
        assert int(a["room"])==room and int(a["approved"])==approved
        assert int(a["overridden"])==(approved and stopped)
        assert int(a["extended"])==(approved and not stopped)
        if approved and not stopped:
            hurdle = D(a["estimate"])
            extended_days += 1
            scheduled += 24*HOUR
        else:
            assert day == len(attempts)
    assert entry <= exit_at <= scheduled < end
    assert tx["reason"] == ("time" if exit_at == scheduled else "stop")
    assert len(attempts) == extended_days + int(exit_at >= scheduled-HOUR)
    if extended_days:
        assert tx["day_reason"] == "time"
        assert datetime.fromisoformat(tx["day_exit"])==entry+24*HOUR
    else:
        for f in ("exit","reason","sell","credit","net"):
            assert tx[f]==tx["day_"+f]
    assert extended_days==int(tx["extended"]) and len(attempts)==int(tx["attempts"])
    assert int(tx["duration"]) == (exit_at-entry)//HOUR
    assert D(tx["hold_delta"])==D(tx["net"])-D(tx["day_net"])
    return extended_days


def chronology(k,picks,log,trades,attempts):
    period, micro = k
    start,end = map(datetime.fromisoformat,TIMES[period])
    assert len(log) == (end-start)//(6*HOUR)
    sales = by_order(trades)
    proposals = defaultdict(list)
    for a in attempts:
        proposals[a["decision"],a["symbol"]].append(a)
    last = start-HOUR
    cash = D(8)
    charge = D(micro)/1000000
    profits,coins = [],Counter()
    count = 0
    for n, row in enumerate(log):
        index = row["decision"],row["symbol"]
        moment = datetime.fromisoformat(index[0])
        assert moment==start + 6*n*HOUR
        assert index[1] == picks[index[0]]
        status = row["status"]
        if not index[1] or moment <= last or moment+25*HOUR >= end:
            expected = "blank" if not index[1] else "busy" if moment<=last else "late"
            assert status==expected
            continue
        assert D(row["available"])==cash and D(row["cap"])==min(cash/10,D(".62"))
        if status in ("open","close"):
            continue
        assert status=="bought", (k,index,status)
        tx = sales.pop(index)
        assert moment+HOUR==datetime.fromisoformat(tx["entry"])
        count += continuation(tx,proposals.pop(index,[]),end)
        last = datetime.fromisoformat(tx["exit"])
        units = D(tx["units"])
        principal = units*D(tx["buy"])
        debit = D(tx["debit"])
        assert D(row["units"])==units and D(row["debit"])==debit
        assert D(".42") <= principal < debit <= D(row["cap"])
        assert D(tx["cap"])==D(row["cap"])
        assert debit == principal*D("1.001")+charge
        assert D(tx["fees"]) == (principal + units*D(tx["sell"]))*D(".001")+2*charge
        for prefix in ("","day_"):
            credit = D(tx[prefix+"sell"])*units*D(".999")-charge
            assert credit==D(tx[prefix+"credit"]) and credit-debit==D(tx[prefix+"net"])
        profits.append(D(tx["net"]))
        coins[index[1]] += profits[-1]
        cash += profits[-1]
        assert cash == D(tx["settled"])
    assert not sales and not proposals
    return cash,cash-max([D(0),*profits]),cash-max([D(0),*coins.values()]),count


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    for file,pin in PINS.items():
        assert sha(file) == pin,file
    receipt = CALC/"Receipt.json"
    assert sha(receipt) == "03b91f21d3afca1ad219c10a4694acadebd8c48440217fef98ce46439a6d5a4e"
    info = json.loads(receipt.read_bytes())
    for field,folder in (("inputs",BASE),("code",CALC),("outputs",CALC),("archive_helpers",BASE.parent)):
        for file,pin in info[field].items():
            assert sha(folder/file) == pin,file
    assert not info["unavailable"]
    picks = {r["decision_utc"]:r["plurality"] for r in rows(PAST/"Choices.csv")}
    old_sales = by_case(PAST/"Sales.csv",True)
    prior = by_case(PAST/"Accounts.csv",True)
    accounts = by_case(CALC/"Accounts.csv")
    trades = by_case(CALC/"Sales.csv")
    reviews = by_case(CALC/"Reviews.csv")
    proposals = by_case(CALC/"Renewals.csv")
    assert all(set(item)==set(product(TIMES,FEES)) for item in
               (old_sales,prior,accounts,trades,reviews,proposals))
    assert len(picks)==info["verified_decisions"]==3584
    checks = []
    sources = Counter()
    for k in product(TIMES,FEES):
        period,charge = k
        reference, = prior[k]
        report, = accounts[k]
        assert int(report["sales"])==len(trades[k])
        assert int(report["control_sales"])==len(old_sales[k])
        assert D(report["control"])==D(reference["cash"]) and D(report["passive"])==D(reference["passive"])
        assert report["missing"] == report["unresolved"] == "0" and D(report["outstanding_debit"])==0
        assert int(report["reviews"])==len(reviews[k]) and int(report["attempts"])==len(proposals[k])
        cash,no_best,no_asset,extensions = chronology(k,picks,reviews[k],trades[k],proposals[k])
        assert [D(report[c]) for c in ("cash","no_best","no_asset")] == [cash,no_best,no_asset]
        assert extensions == int(report["extensions"])
        assert int(report["approved"])==extensions+int(report["overridden"])
        assert int(report["overridden"])==sum(int(r["overridden"]) for r in proposals[k])
        assert D(report["total_fees"])==sum(D(t["fees"]) for t in trades[k])
        sources.update(t["day_source"] for t in trades[k])
        hold,added,displaced,resized = changes(trades[k],old_sales[k])
        new,old = by_order(trades[k]),by_order(old_sales[k])
        common = old.keys() & new.keys()
        assert int(report["common"])==len(common)
        assert int(report["added"])==len(new)-len(common)
        assert int(report["displaced"])==len(old)-len(common)
        assert int(report["changed_units"])==sum(D(old[i]["units"])!=D(new[i]["units"]) for i in common)
        assert D(report["hold_delta"])==hold and D(report["added_net"])==added
        assert -D(report["displaced_net"])==displaced and D(report["size_delta"])==resized
        assert cash-D(reference["cash"])==D(report["delta"])==hold+added+displaced+resized
        required = {"cash":cash>8,"passive":cash>D(reference["passive"]),"control":cash>D(reference["cash"])}
        if period!="recent":
            required.update(sales=len(trades[k])>=100,no_best=no_best>8,no_asset=no_asset>8)
        failures = [name for name,passed in required.items() if not passed]
        assert set(failures)==set(filter(None,report["failed_checks"].split("|")))
        if charge in ("0","200"):
            checks.append(not failures)
        print(k, len(trades[k]), cash, no_best, no_asset, hold, added+displaced, resized, failures)
    assert info["cleared"]==all(checks)
    assert sources == info["source_counts"]
    for field,table in (("sales",trades),("reviews",reviews),("estimates",proposals)):
        assert info[field] == sum(map(len,table.values()))
    print("Reconciled 12 accounts, all decisions, renewal hurdles, charges and changes")


if __name__ == "__main__":
    main()
