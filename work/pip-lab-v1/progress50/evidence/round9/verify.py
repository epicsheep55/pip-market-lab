"""Reconcile the disjoint block summary against the saved independent sales."""
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path
import csv
import hashlib


HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "round7/calculator"
BLOCKS = HERE / "blocks/Blocks.csv"
PINS = {
    HERE.parents[1] / "support/Blocks.md": "d46fe1eced16e8fddbada8062378cd98680826ad323735a3d893f84c924c94c5",
    DATA / "Sales.csv": "ef86d0ac39c5fa4a1c58319a71e71eed22a3c998077926cf3c309c9ec3151735",
    DATA / "Accounts.csv": "a9fcbe58488217157624d3057717534b9ae455defd27beb7358318ca3badcf4c",
    DATA / "Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
}


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def main():
    if not __debug__:
        raise RuntimeError("Use Python with assertions enabled")
    for path, pin in PINS.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == pin, path
    choices = list(read(DATA/"Choices.csv"))
    times = {p:min(r["decision_utc"] for r in choices if r["period"] == p) for p in ("early","later")}
    assert times == {"early":"2024-07-08T00:00Z", "later":"2025-08-01T00:00Z"}
    groups = {}
    for r in read(BLOCKS):
        key = r["period"], r["micro"], r["block"]
        assert key not in groups and r["strategy"] == "plurality"
        groups[key] = r
    assert len(groups) == 12
    claimed = ("net", "without_best", "without_asset")
    for fee in ("0","200"):
        passes = Counter()
        for period in times:
            def selected(r):
                return (r["period"], r["strategy"], r["micro"]) == (period, "plurality", fee)
            account, = filter(selected, read(DATA/"Accounts.csv"))
            assert account["missing"] == account["unresolved"] == "0"
            sales = list(filter(selected, read(DATA/"Sales.csv")))
            count = len(sales)
            assert count == int(account["sales"]) >= 200
            assert all(a["exit"] < b["decision"] for a,b in zip(sales, sales[1:]))
            assert len({s["exit"] for s in sales}) == count
            summary = Counter()
            cash = D(8)
            for label in ("first","middle","last"):
                row = groups.pop((period, fee, label))
                def part(index):
                    return "first" if index <= 100 else "last" if index > count-100 else "middle"
                numbered = [(i,t) for i,t in enumerate(sales,1) if part(i) == label]
                assert len(numbered) == int(row["sales"])
                assert all(int(row[k]) == 0 for k in ("missing","unresolved","overlap"))
                assert cash == D(row["start_cash"])
                if numbered:
                    i, first = numbered[0]
                    j, last = numbered[-1]
                    assert (int(row["first_ordinal"]), int(row["last_ordinal"])) == (i,j)
                    assert (row["first_decision"], row["first_exit"], row["last_exit"]) == (
                        first["decision"], first["exit"], last["exit"])
                    when = times[period] if label == "first" else first["decision"]
                    elapsed = datetime.fromisoformat(last["exit"]) - datetime.fromisoformat(when)
                    assert when == row["clock_start"] and elapsed.total_seconds() == int(row["elapsed_hours"])*3600
                else:
                    assert label == "middle" and period == "early"
                    assert not any(row[k] for k in ("first_decision","first_exit","last_exit","clock_start",
                                                     "first_ordinal","last_ordinal"))
                    assert int(row["elapsed_hours"]) == 0
                profits, by_asset = [], Counter()
                commission = fixed = D(0)
                previous = cash
                for _, sale in numbered:
                    net = D(sale["settled"]) - cash
                    assert net == D(sale["net"]) == D(sale["credit"]) - D(sale["debit"])
                    cash += net
                    profits.append(net)
                    by_asset[sale["symbol"]] += net
                    commission += D(".001") * D(sale["units"]) * (D(sale["buy"]) + D(sale["sell"]))
                    fixed += D(fee)*2/1000000
                assert D(row["end_cash"]) == cash and D(row["net"]) == cash - previous
                assert D(row["best_sale"]) == max([D(0), *profits])
                assert D(row["asset_net"]) == max([D(0), *by_asset.values()])
                assert by_asset[row["best_asset"]] == D(row["asset_net"])
                assert int(row["positive"]) == sum(v > 0 for v in profits)
                for net, removal in (("without_best","best_sale"), ("without_asset","asset_net")):
                    assert D(row[net]) == cash - previous - D(row[removal])
                assert D(row["commission"]) == commission and D(row["fixed"]) == fixed
                assert D(row["adverse_ticks"]) >= 0
                assert D(row["expenses"]) == commission + fixed + D(row["adverse_ticks"])
                assert D(row["gross"]) == D(row["expenses"]) + D(row["net"])
                for field in ("commission","fixed","adverse_ticks","expenses","positive","gross"):
                    summary[field] += D(row[field])
                if label != "middle":
                    for field in claimed:
                        passes[field] += D(row[field]) > 0
            assert cash == D(account["cash"])
            assert summary.pop("gross") == cash - 8 + D(account["expenses"])
            assert all(v == D(account[k]) for k,v in summary.items())
        print("Extra millionths per side", fee, "positive out of four", dict(passes))
    assert not groups
    print("Confirmed chronology, costs, groups, omissions and totals against independent records")
    print("Blocks.csv SHA-256", hashlib.sha256(BLOCKS.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
