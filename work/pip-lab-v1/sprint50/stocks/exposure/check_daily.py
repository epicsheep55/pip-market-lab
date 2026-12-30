"""Cross-check exported daily values using all dated high/low pairs and cash identities."""
import csv
import json
import sys
from collections import defaultdict
from decimal import Decimal as D
from itertools import combinations
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
assert sys.dont_write_bytecode and not sys.flags.optimize
root = Path(__file__).resolve().parent
paths = defaultdict(list)
with (root / "Daily.csv").open(encoding="ascii", newline="") as f:
    for r in csv.DictReader(f):
        paths[r["path"]].append(r)
summary = json.loads((root / "Results.json").read_bytes())["results"]
assert set(summary) == set(paths) and len(paths) == 14
tol = D("0.00000001")
for key, rows in paths.items():
    rule, timing, bp = key.split("_")
    assert len(rows) == len(set(r["date"] for r in rows)) == 84
    assert len([r for r in rows if r["date"].startswith("2026-10")]) == 22
    report = summary[key]
    values = [("initial cash", D(40000))]
    last = "0"
    for r in rows:
        assert r["carried_into_close"] == last
        last = r["held_after_close"]
        today = r["date"]
        assert today > rows[0]["date"] or r == rows[0]
        exposed = rule != "cash" and today != "2026-11-30" and not (
            timing == "gap" and "2026-09-30" <= today < "2026-11-02")
        assert bool(int(last)) == exposed
        amounts = [D(v) for s, v in r.items() if s.startswith("XL") or s == "SPY"]
        invested = sum(amounts)
        rate = D(bp) / 10000
        actual_fee = int(r["buys"]) + int(r["sales"]) + rate * D(r["turnover"])
        mark = D(r["cash"]) + invested * (1 - rate) - sum(x > 0 for x in amounts)
        assert abs(actual_fee - D(r["fees"])) < tol and abs(mark - D(r["liquidation"])) < tol
        assert abs(invested - D(r["invested"])) < tol
        if timing == "gap" and today.startswith("2026-10"):
            assert D(r["cash"]) == values[-1][1] and actual_fee == 0
        values.append((today, D(r["liquidation"])))
    assert values[1:] == sorted(values[1:]) and values[-1][1] == D(report["final"])
    pct, p, t, amount = max(((1 - b / a) * 100, x, y, a - b)
                            for (x, a), (y, b) in combinations(values, 2))
    loss = report["worst_decline"]
    if rule == "cash":
        assert not pct and not loss
    else:
        assert (p, t) == (loss["peak_day"], loss["low_day"])
        assert abs(pct - D(loss["loss_pct"])) < tol and abs(amount - D(loss["loss_usd"])) < tol
        recovery = next((d for d, v in values[1:] if d > t and v >= dict(values)[p]), None)
        assert recovery == loss["recovery_day"]
    print(key, "verified")
for bp in ("5", "20"):
    for mode in ("full", "gap"):
        delta = D(summary[f"defensive_{mode}_{bp}"]["final"]) - D(summary[f"equal_{mode}_{bp}"]["final"])
        print("Defensive minus equal", bp, mode, delta)
