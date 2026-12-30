"""Compare already checked daily records. No price reads or trading logic."""
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D, getcontext
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / "source"
STARTS = {"full": "2025-08-01", "restart": "2026-08-01"}
FEEDS = ("kucoin", "binance")
FEES = (0, 200)
H = timedelta(hours=1)
getcontext().prec = 80


def instant(value):
    date = datetime.fromisoformat(value)
    if date.tzinfo is None:
        date = date.replace(tzinfo=UTC)
    assert date.utcoffset() == timedelta() and not (date.minute or date.second or date.microsecond)
    return date


def read_cases(folder, control):
    books = {(w, f, m): {"reviews": {}, "sales": {}} for w in STARTS for f in FEEDS for m in FEES}
    for name in ("Accounts", "Reviews", "Sales"):
        with (folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                if control:
                    if row["mode"] != "daily" or row["signal"] != row["execution"]:
                        continue
                    feed = row["signal"]
                else:
                    feed = row["feed"]
                item = books[row["window"], feed, int(row["micro"])]
                if name == "Accounts":
                    assert "account" not in item and int(row["missing"]) == int(row["unresolved"]) == 0
                    item["account"] = row
                else:
                    d = instant(row["decision"])
                    index = item[name.lower()]
                    assert d not in index
                    index[d] = row
    for (window, feed, fee), item in books.items():
        account = item["account"]
        reviews, sales = item["reviews"], item["sales"]
        start = instant(STARTS[window])
        steps = (instant("2026-12-01") - start) // (6 * H)
        assert set(reviews) == {start + 6 * H * i for i in range(steps)}
        assert set(sales) == {d for d, r in reviews.items() if r["status"] == "bought"}
        assert int(account["sales"]) == len(sales)
        signals = {d: r["symbol"] for d, r in reviews.items() if r["symbol"]}
        purchases = {}
        for d, r in sales.items():
            entry, exit_time = instant(r["entry"]), instant(r["exit"])
            assert entry == d + H and signals[d] == r["symbol"]
            assert entry <= exit_time <= entry + 24 * H and r["reason"] in ("stop", "time")
            assert D(r["units"]) > 0
            purchases[entry, r["symbol"]] = (D(r["units"]), exit_time, r["reason"])
        assert len(purchases) == len(sales)
        item.update(signals=signals, purchases=purchases, cash=D(account["cash"]))
    return books


def overlap(a, b):
    same_hour = a.keys() & b.keys()
    agree = a.items() & b.items()
    return dict(signal_hours=len(same_hour), signal_conflicts=len(same_hour) - len(agree),
                signal_matches=len(agree), signal_union=len(a.items() | b.items()))


def funded(a, b):
    common = a.keys() & b.keys()
    hours = {k[0] for k in a} & {k[0] for k in b}
    return dict(kucoin=len(a), binance=len(b), purchase_hours=len(hours), matches=len(common),
                union=len(a.keys() | b.keys()),
                units=sum(a[k][0] == b[k][0] for k in common),
                exits=sum(a[k][1] == b[k][1] for k in common),
                units_exits=sum(a[k][:2] == b[k][:2] for k in common),
                units_exits_reasons=sum(a[k] == b[k] for k in common))


def values(old_k, old_b, new_k, new_b):
    old_gap, new_gap = abs(old_k - old_b), abs(new_k - new_b)
    dk, db = new_k - old_k, new_b - old_b
    return dict(daily_spread=old_gap, limited_spread=new_gap, change_in_spread=new_gap - old_gap,
                kucoin_change=dk, binance_change=db, opposite_signs=(dk < 0 < db or db < 0 < dk),
                tied_to_control=(dk == 0 or db == 0))


def report(old, new):
    for w in STARTS:
        reference = None
        for m in FEES:
            originals = [old[w, f, m] for f in FEEDS]
            revised = [new[w, f, m] for f in FEEDS]
            for a, b in zip(originals, revised, strict=True):
                assert a["signals"] == b["signals"]
                assert a["cash"] == D(b["account"]["control"])
            signals = [i["signals"] for i in originals]
            assert reference is None or reference == signals
            reference = signals
            result = dict(window=w, micro=m, **overlap(*signals))
            for label, books in (("daily", originals), ("limited", revised)):
                same = funded(*(i["purchases"] for i in books))
                result.update({label + "_" + key: value for key, value in same.items()})
            result.update(values(*(i["cash"] for i in originals + revised)))
            yield result


def synthetic():
    a = {1: "A", 2: "B", 3: "C"}
    b = {1: "A", 2: "C", 4: "B"}
    assert overlap(a, b) == dict(signal_hours=2, signal_conflicts=1, signal_matches=1, signal_union=5)
    pa = {(i, "A"): (D("2.0"), 25, "time") for i in range(5)}
    pb = {(0, "A"): (D(2), 25, "time"), (1, "A"): (D(3), 25, "time"),
          (2, "A"): (D(2), 20, "stop"), (3, "B"): (D(2), 25, "time")}
    assert funded(pa, pb) == dict(kucoin=5, binance=4, purchase_hours=4, matches=3, union=6,
                                  units=2, exits=2, units_exits=1, units_exits_reasons=1)
    x = values(*map(D, ["8.05", "7.95", "8.01", "8.02"]))
    assert x["opposite_signs"] and x["change_in_spread"] == D("-0.09")
    y = values(D(8), D(8), D(8), D(9))
    assert y["tied_to_control"] and not y["opposite_signs"]
    z = values(D(8), D(8), D(9), D(10))
    assert not z["opposite_signs"] and not z["tied_to_control"]
    print("Five synthetic comparisons passed")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if sys.argv[1:] == ["--test"]:
        synthetic()
    elif len(sys.argv) == 3 and sys.argv[1] == "--released":
        folder = Path(sys.argv[2]).resolve()
        assert folder.is_relative_to(HERE.parent)
        results = list(report(read_cases(BASE, True), read_cases(folder, False)))
        assert len(results) == 4
        writer = csv.DictWriter(sys.stdout, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    else:
        raise SystemExit("Use --test or, only after independent agreement, --released <checked folder>")
