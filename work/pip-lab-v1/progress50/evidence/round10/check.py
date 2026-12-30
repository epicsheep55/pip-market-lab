"""Compare saved ballots, sealed unavailable-coin schedules and the independent ledger."""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import combinations, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
CALC = HERE / "calculator"
ROOT = HERE.parents[1]
OLDER = HERE.parent / "round7/calculator"
PINS = {
    ROOT / "support/Availability.md": "83565f86c0fa0d924e69f8b717293fefbfef502ac07f7dffea4db6ec58d4b210",
    ROOT / "Nominations.csv": "3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465",
    ROOT / "support/Earlier.csv": "1d497cfd201e83c4acdea9233f106a984717a86ff7e6e65e4026689610f33cae",
    OLDER / "Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    OLDER / "Accounts.csv": "a9fcbe58488217157624d3057717534b9ae455defd27beb7358318ca3badcf4c",
}
WEEK = "robustness/omit_jump"
TICKERS = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
STRESSES = TICKERS + ("TAO+ZEC",)
FEE = ("0","200")
DATES = {"early":("2024-07-08",1528), "later":("2025-08-01",2056)}


def filehash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def nominations():
    for path,pin in PINS.items():
        assert filehash(path) == pin, path
    output, summaries, overlap = {}, {}, {}
    for period,(start,n) in DATES.items():
        times = [(datetime.fromisoformat(start) + timedelta(hours=i*6)).strftime("%Y-%m-%dT%H:%MZ")
                 for i in range(n)]
        original = [r for r in rows(OLDER/"Choices.csv") if r["period"] == period]
        assert [r["decision_utc"] for r in original] == times
        lists = defaultdict(dict)
        for r in rows(ROOT/("support/Earlier.csv" if period=="early" else "Nominations.csv")):
            method = r["rule"]
            if not (method == WEEK or method.startswith("ideas/")):
                continue
            slot = lists[r["decision_utc"]]
            assert method not in slot and r["symbol"] in ("", *TICKERS)
            slot[method] = r["symbol"]
        methods = set(lists[times[0]])
        assert len(methods) == 9 and set(lists) == set(times)
        assert all(set(d)==methods for d in lists.values())
        pairs, hashes = {}, set()
        for removed in ("full", *STRESSES):
            remaining = set(TICKERS).difference(removed.split("+"))
            series = []
            changed = ties = displaced = alternate = stopped = 0
            for time, control in zip(times, original, strict=True):
                ballot = list(lists[time].values())
                scores = {s:ballot.count(s) for s in remaining}
                high = max(scores.values())
                winners = [s for s in scores if scores[s] == high and high >= 2]
                symbol = winners[0] if len(winners)==1 else ""
                previous = control["plurality"]
                if removed == "full":
                    assert symbol == previous
                elif previous != symbol:
                    changed += 1
                    if not previous:
                        all_counts = [ballot.count(s) for s in TICKERS]
                        assert max(all_counts)>=2 and all_counts.count(max(all_counts))>=2
                        ties += 1
                    else:
                        assert previous not in remaining
                        displaced += 1
                        alternate += bool(symbol)
                        stopped += not symbol
                series.append(symbol)
            digest = hashlib.sha256(",".join(series).encode("ascii")).hexdigest()
            assert digest not in hashes, "reuse a matching schedule"
            hashes.add(digest)
            output[period,removed] = dict(zip(times,series,strict=True))
            pairs[removed] = {(t,s) for t,s in output[period,removed].items() if s}
            summaries[period,removed] = dict(reviews=n,nominations=len(pairs[removed]),changed=changed,
                new_from_tie=ties,lost=displaced,alternate=alternate,abstained=stopped,sha256=digest)
        for a,b in combinations(pairs,2):
            intersect, union = len(pairs[a]&pairs[b]),len(pairs[a]|pairs[b])
            if 100*intersect>=95*union:
                overlap[period,frozenset((a,b))] = (intersect,union)
        print(period, len(hashes), "distinct schedules including unchanged control")
    for pair, counts in overlap.items():
        print(pair[0],sorted(pair[1]),*counts)
    return output, summaries, overlap


def verify_paths():
    sealed = CALC/"Frozen.json"
    assert filehash(sealed) == "c173d727ff78d7e8d26b865fe63e6417e3805a64c263be08ee12ea3dc4b609b4"
    receipt = json.loads(sealed.read_bytes())
    assert receipt["derive_sha256"] == filehash(CALC/"derive.py")
    assert all(filehash(CALC/k) == v for k,v in receipt["outputs"].items())
    paths, counts, flags = nominations()
    assert not flags and not receipt["high_overlap"] and not receipt["duplicates"]
    for r in rows(CALC/"Schedules.csv"):
        k = r["period"], r["omitted"]
        assert not r["reused"]
        expected = counts.pop(k)
        assert all(r[f] == str(v) for f,v in expected.items()), k
    assert not counts
    selections = defaultdict(list)
    for r in rows(CALC/"Choices.csv"):
        selections[r["period"],r["omitted"]].append((r["decision_utc"],r["symbol"]))
    assert selections == {k:list(v.items()) for k,v in paths.items()}
    nonempty = {k:{(t,s) for t,s in v.items() if s} for k,v in paths.items()}
    checked = set()
    for r in rows(CALC/"Overlap.csv"):
        period,a,b = r["period"],r["first"],r["second"]
        x,y = nonempty[period,a],nonempty[period,b]
        assert int(r["intersection"]) == len(x&y) and int(r["union"]) == len(x|y)
        assert r["at_least_95"] == r["identical"] == "0"
        checked.add((period,frozenset((a,b))))
    assert len(checked) == 72
    print("Matched all 32,256 decisions, 18 hashes and 72 overlap counts")
    return paths


def ledger_audit(paths):
    sealed = CALC/"Receipt.json"
    assert filehash(sealed) == "7813dc2c0255e6d570c96405925bbbfaa460e9b35be053cdca871213b14930fc"
    receipt = json.loads(sealed.read_bytes())
    assert receipt["price_sha256"] == filehash(CALC/"price.py")
    assert all(filehash(ROOT/k) == v for k,v in receipt["inputs"].items())
    assert all(filehash(CALC/k) == v for k,v in receipt["outputs"].items())
    assert receipt["unique_priced"] == 32 and receipt["reused_alternatives"] == 0
    assert receipt["missing"] == receipt["unresolved"] == 0
    coverage = set(product(DATES, STRESSES, FEE))
    def key(r):
        return r["period"],r["omitted"],r["micro"]
    baseline = {(r["period"],r["micro"]):r for r in rows(OLDER/"Accounts.csv")
                if r["strategy"] == "plurality" and r["period"] in DATES and r["micro"] in FEE}
    assert len(baseline) == 4
    controls = {(r["period"],r["micro"]):r for r in rows(CALC/"Controls.csv")}
    assert controls.keys() == baseline.keys() and len(controls) == receipt["reused_full_controls"]
    for k, r in controls.items():
        ref = baseline[k]
        assert int(r["full_sales"]) == int(ref["sales"])
        assert D(r["full"]) == D(ref["cash"]) and D(r["weekly"]) == D(ref["usual"])
        assert D(r["passive"]) == D(ref["passive"])
    reports = list(rows(CALC/"Accounts.csv"))
    accounts = {key(r):r for r in reports}
    assert len(accounts) == len(reports) == 32 and set(accounts) == coverage
    sales = defaultdict(list)
    for r in rows(CALC/"Sales.csv"):
        sales[key(r)].append(r)
    assert set(sales) == coverage
    for k in coverage:
        period,omitted,fee = k
        ctr = baseline[period,fee]
        account = accounts[k]
        assert int(account["sales"]) == len(sales[k])
        assert account["missing"] == account["unresolved"] == "0"
        assert D(account["passive"]) == D(ctr["passive"]) and D(account["usual"]) == D(ctr["usual"])
        peak = cash = D(8)
        draw = D(0)
        pnl, contributions = [],Counter()
        previous = ""
        for tx in sales[k]:
            decision, entry, exit_at = (tx[c] for c in ("decision", "entry","exit"))
            coin = tx["symbol"]
            assert coin in TICKERS and coin not in omitted.split("+")
            assert paths[period,omitted][decision] == coin
            assert previous < decision < entry <= exit_at
            t0,t1,t2 = map(datetime.fromisoformat,(decision,entry,exit_at))
            assert t1 == t0 + timedelta(hours=1) and t2 <= t1 + timedelta(hours=24)
            assert tx["reason"] == ("time" if t2 == t1+timedelta(hours=24) else "stop")
            assert exit_at < ("2025-07-25" if period=="early" else "2026-12-28")
            previous = exit_at
            units, buy, sell, debit, credit, net, settled = (D(tx[c]) for c in
                ("units","buy","sell","debit","credit","net","settled"))
            charge = D(fee)/1000000
            assert D(".42") <= units*buy < debit <= min(cash/10, D(".62"))
            assert units*buy*D("1.001") + charge == debit
            assert units*sell*D(".999") - charge == credit
            assert net == credit - debit and settled == cash + net
            cash = settled
            peak = max(peak, cash)
            draw = max(draw, peak-cash)
            pnl.append(net)
            contributions[coin] += net
        assert D(account["cash"]) == cash == 8+sum(pnl) and draw == D(account["drawdown"])
        assert D(account["no_best"]) == cash - max([D(0), *pnl])
        assert D(account["no_asset"]) == cash - max([D(0), *contributions.values()])
        assert int(account["positive"]) == sum(x>0 for x in pnl)
        assert int(account["stops"]) == sum(r["reason"]=="stop" for r in sales[k])
    assert sum(map(len,sales.values())) == receipt["sales"]
    print("Verified 32 accounts and",receipt["sales"],"sales")
    groups = {(r["period"],r["group"]):r for r in rows(CALC/"Survival.csv")}
    for period in DATES:
        print(period,"original",*[baseline[period,f]["cash"] for f in FEE])
        ahead, both, size = [],[],[]
        for name in STRESSES:
            pair = [accounts[period,name,f] for f in FEE]
            print(period,name,*[(r["cash"],r["sales"]) for r in pair])
            if name not in TICKERS:
                continue
            if all(D(r["cash"])>8 for r in pair):
                ahead.append(name)
                if all(D(r["cash"])>D(r["passive"]) for r in pair):
                    both.append(name)
            if all(int(r["sales"])>=100 for r in pair):
                size.append(name)
        print(period, "beat cash",ahead, "also passive",both, "100 sales",size)
        for group,names in (("single",TICKERS), ("TAO+ZEC",("TAO+ZEC",))):
            record = groups.pop((period,group))
            cash_ok = set(names)
            passive_ok = set(names)
            volume_ok = set(names)
            for token, f in product(names,FEE):
                row = accounts[period,token,f]
                if D(row["cash"]) <= 8:
                    cash_ok.discard(token)
                if D(row["cash"]) <= D(row["passive"]):
                    passive_ok.discard(token)
                if int(row["sales"]) < 100:
                    volume_ok.discard(token)
            survivors = cash_ok & passive_ok & volume_ok
            assert int(record["count"]) == len(names)
            assert int(record["cash"]) == len(cash_ok)
            assert int(record["cash_passive"]) == len(cash_ok & passive_ok)
            assert int(record["sales_100"]) == len(volume_ok)
            assert int(record["all_three"]) == len(survivors)
            assert record["surviving"] == "|".join(sorted(survivors))
    assert not groups
    for name in ("Choices.csv","Schedules.csv","Accounts.csv","Sales.csv","Overlap.csv"):
        print(name,filehash(CALC/name))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    result = verify_paths()
    if sys.argv[1:] != ["--decisions"]:
        ledger_audit(result)
