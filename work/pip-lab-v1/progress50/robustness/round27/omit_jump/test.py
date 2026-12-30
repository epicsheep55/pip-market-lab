import csv
import json
from decimal import Decimal as D
from itertools import product
from pathlib import Path

from module import analyze


def synthetic():
    key = ("full", "kucoin", "daily", "0")
    name = "|".join(key)

    def row(net="0", **fields):
        return dict(dict(symbol="ETH", entry="1", exit="25", units="1.00",
                         reason="time", net=net), **fields)

    def compare(k, b):
        return json.loads(json.dumps(analyze({key: (k, b)})))[name]

    tests = [
        ({}, {}, None),
        ({"d": row()}, {"e": row("1")}, None),
        ({"d": row()}, {"d": row("1", symbol="SOL", units="2")}, None),
        ({"d": row()}, {"d": row("1", entry="2", units="2")}, None),
        ({"d": row()}, {"d": row("1", units="1")}, None),
        ({"d": row()}, {"d": row("1", units="1.1")}, "size_only"),
        ({"d": row()}, {"d": row("1", exit="26")}, "exit_only"),
        ({"d": row()}, {"d": row("1", reason="stop")}, "exit_only"),
        ({"d": row()}, {"d": row("1", units="0.5", exit="23")}, "both"),
    ]
    for k, b, category in tests:
        x = compare(k, b)
        assert x["changed"] == int(category is not None)
        assert x["delta"] == ("1" if category else "0")
        if category:
            assert x[category] == {"count": 1, "delta": "1"}
        else:
            assert x["largest"] is None
    k = {"c": row(), "b": row("0.25", reason="stop"), "a": row(), "d": row(reason="stop")}
    b = {"c": row("0.000000000001", units="2"), "b": row("-0.25"),
         "a": row("0.5", units="2", reason="stop"), "d": row(exit="12", reason="stop")}
    mixed = compare(k, b)
    assert mixed["changed"] == 4 and mixed["delta"] == "0.000000000001"
    assert mixed["largest"]["decision"] == "a"
    assert mixed["stop_mismatch"] == dict(count=2, delta="0", kucoin=1, binance=1)
    assert compare(b, k)["delta"] == "-0.000000000001"
    print(len(tests) + 2, "synthetic cases passed")


def recorded():
    cases = {key: ({}, {}) for key in product(("full", "restart"), ("kucoin", "binance"),
                                               ("daily", "continuation"), ("0", "200"))}
    path = Path(__file__).resolve().parents[3] / "source" / "Sales.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            key = r["window"], r["signal"], r["mode"], r["micro"]
            book = cases[key][("kucoin", "binance").index(r["execution"])]
            assert r["decision"] not in book
            book[r["decision"]] = r
    report = analyze(cases)
    assert len(report) == 16
    for key, (k, b) in cases.items():
        x = report["|".join(key)]
        by_entry = lambda book: {(r["decision"], r["entry"], r["symbol"]): r for r in book.values()}
        left, right = by_entry(k), by_entry(b)
        assert left and right
        changed = []
        for purchase in left.keys() & right.keys():
            a, z = left[purchase], right[purchase]
            terms = lambda r: (D(r["units"]), r["exit"], r["reason"])
            if terms(a) == terms(z):
                continue
            group = ("exit_only" if D(a["units"]) == D(z["units"]) else
                     "size_only" if terms(a)[1:] == terms(z)[1:] else "both")
            diff = (D(z["credit"]) - D(a["credit"])) - (D(z["debit"]) - D(a["debit"]))
            stopped = sum(r["reason"] == "stop" for r in (a, z)) == 1
            changed.append((group, diff, stopped, purchase[0]))
        assert x["changed"] == len(changed) and D(x["delta"]) == sum(d for _, d, _, _ in changed)
        for tag in ("size_only", "exit_only", "both", "stop_mismatch"):
            values = [d for g, d, s, _ in changed if (s if tag == "stop_mismatch" else g == tag)]
            assert x[tag]["count"] == len(values) and D(x[tag]["delta"]) == sum(values)
        if changed:
            top = min(changed, key=lambda item: (-abs(item[1]), item[3]))
            assert top[3] == x["largest"]["decision"] and top[1] == D(x["largest"]["delta"])
        print("|".join(key), x["changed"], x["delta"],
              *[(x[t]["count"], x[t]["delta"]) for t in ("size_only", "exit_only", "both", "stop_mismatch")],
              x["largest"])
    print(len(report), "recorded cells passed")


if __name__ == "__main__":
    synthetic()
    recorded()
