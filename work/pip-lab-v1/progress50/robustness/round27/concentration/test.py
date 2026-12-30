import csv
import json
import sys
from decimal import Decimal as D
from pathlib import Path
from module import analyze, FEEDS, GROUPS, CHARGES


def synthetic():
    cases = {}
    for g in GROUPS:
        for m in CHARGES:
            books = cases[g + (m,)] = ({}, {})
            for i, feed in enumerate(FEEDS):
                def put(event, value, units="1"):
                    books[i][event] = dict(window=g[0], signal=g[1], mode=g[2], micro=m,
                        decision=event, execution=feed, symbol="X", net=str(value), units=units,
                        buy="1", sell="1.1", entry="t1", exit="t2", reason="time", extended="0")
                fee = D("0.0004") if m == "200" else D(0)
                put("same", D(("0.1", "0.2")[i]) - fee)
                if m == "0":
                    put("flip", ("0.03", "0.05")[i])
                    put("leaves", ("-0.07", "-0.04")[i])
                else:
                    put("flip", ("0.0296", "-0.02")[i], "2" if i else "1")
                    put("joins", ("-0.01", "0.01")[i])
                if not i:
                    put("single feed", "-99")
    return cases


def test_synthetic():
    rows = json.loads(json.dumps(analyze(synthetic())))
    assert len(rows) == 8
    for r in rows.values():
        assert [r[k] for k in ("paired0", "paired200", "identical", "changed", "only0", "only200")] == [3, 3, 1, 1, 1, 1]
        assert [D(r[k]) for k in ("lower0", "lower200", "fixed", "changed_effect",
                                   "removed_effect", "added_effect", "delta")] == list(map(
            D, ("0.06", "0.0696", "-0.0004", "-0.05", "0.07", "-0.01", "0.0096")))
    key = GROUPS[0] + ("200",)
    for reason in ("missing cell", "wrong fee", "wrong metadata", "different asset", "missing net"):
        data = synthetic()
        row = data[key][1]["same"]
        if reason == "missing cell":
            del data[key]
        elif reason == "wrong fee":
            row["net"] = "0.2"  # the higher net also has to change
        elif reason == "wrong metadata":
            row["micro"] = "0"
        elif reason == "different asset":
            row["symbol"] = "Y"
        else:
            row["net"] = "NaN"
        try:
            analyze(data)
        except ValueError:
            continue
        raise AssertionError(reason)
    print("6 synthetic scenarios passed")


def check_ledger():
    source = Path(__file__).resolve().parents[3] / "source" / "Sales.csv"
    cases, grouped = {}, {}
    with source.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            k = tuple(row[x] for x in ("window", "signal", "mode", "micro"))
            book = cases.setdefault(k, ({}, {}))[FEEDS.index(row["execution"])]
            d = row["decision"]
            assert d not in book
            book[d] = row
            net = D(row["credit"]) - D(row["debit"])
            assert net == D(row["net"])
            grouped.setdefault(k, {}).setdefault((d, row["symbol"]), []).append(net)
    result = analyze(cases)
    for k, events in grouped.items():
        values = [(a+b-abs(a-b))/2 for ns in events.values() if len(ns) == 2 for a, b in [ns]]
        r = result["|".join(k[:3])]
        assert len(values) == r["paired" + k[3]]
        assert sum(values) == D(r["lower" + k[3]])
    print("16 recorded cells matched credit minus debit and paired counts")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    test_synthetic()
    if "--ledger" in sys.argv:
        check_ledger()
