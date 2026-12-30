"""Run directly for a synthetic check, add --ledger for exact recorded pairs."""
import csv
import json
import sys
from fractions import Fraction as F
from pathlib import Path

from module import analyze


def synthetic():
    def row(d, debit, credit):
        return dict(decision=d, symbol="A", entry="a", exit="b", reason="time", units="2",
                    debit=str(debit), credit=str(credit), net=str(credit - debit))

    k = {"1": row("1", 7, 5), "2": row("2", 4, 7), "3": row("3", 5, 5),
         "4": row("4", 6, 5), "5": row("5", 5, 6)}
    b = {"1": row("1", 5, 6), "2": row("2", 6, 4), "3": row("3", 7, 7),
         "4": row("4", 5, 5), "6": row("6", 4, 8)}
    b["1"]["units"] = "2.00"
    for field in ("entry", "exit", "symbol", "reason", "units"):
        k[field] = row(field, 1, 9)
        b[field] = dict(row(field, 1, 1), **{field: "3"})
    key = ("full", "kucoin", "daily", "0")
    r = analyze({key: (k, b)})["|".join(key)]
    assert (r["strict"], r["positive"], r["negative"], r["tied"]) == (4, 2, 1, 1)
    assert (r["reversals"], r["loss_to_gain"], r["gain_to_loss"]) == (2, 1, 1)
    assert (r["floor"], r["delta"], r["credit_delta"], r["debit_delta"]) == ("-5", "-1", "0", "1")
    assert analyze({key: ({}, b)})["|".join(key)]["strict"] == 0
    b["1"]["net"] = "0"
    try:
        analyze({key: (k, b)})
    except ValueError:
        pass
    else:
        raise AssertionError("accepted corrupted sale")
    print("Synthetic matching, signed arithmetic, empty intersection and corruption checks passed")


def ledger():
    path = Path(__file__).resolve().parents[3] / "source" / "Sales.csv"
    cases, pairs = {}, {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = tuple(row[name] for name in ("window", "signal", "mode", "micro"))
            i = ("kucoin", "binance").index(row["execution"])
            rows = cases.setdefault(key, ({}, {}))[i]
            assert row["decision"] not in rows
            rows[row["decision"]] = row
            identity = tuple(row[n] for n in ("decision", "symbol", "entry", "exit", "reason"))
            pair = pairs.setdefault("|".join(key), {}).setdefault(identity + (F(row["units"]),), {})
            pair[i] = tuple(F(row[n]) for n in ("net", "credit", "debit"))
    result = json.loads(json.dumps(analyze(cases)))
    assert len(result) == 16 and result.keys() == pairs.keys()
    for group, records in pairs.items():
        r = result[group]
        matched = [(p[0], p[1]) for p in records.values() if len(p) == 2]
        assert r["strict"] == len(matched)
        assert F(r["floor"]) == sum(min(k[0], b[0]) for k, b in matched)
        for i, label in enumerate(("delta", "credit_delta", "debit_delta")):
            assert F(r[label]) == sum(b[i] - k[i] for k, b in matched)
        assert r["positive"] == sum(b[0] > k[0] for k, b in matched)
        assert r["negative"] == sum(b[0] < k[0] for k, b in matched)
        assert r["tied"] == sum(b[0] == k[0] for k, b in matched)
        assert r["reversals"] == sum(b[0] * k[0] < 0 for k, b in matched)
    print("Exact fraction checks across", len(result), "cells")
    for name in ("strict", "positive", "negative", "tied", "loss_to_gain", "gain_to_loss"):
        print(name, sum(r[name] for r in result.values()))
    print("Largest absolute delta", max(result, key=lambda k: abs(F(result[k]["delta"]))))


if __name__ == "__main__":
    synthetic()
    if "--ledger" in sys.argv:
        ledger()
