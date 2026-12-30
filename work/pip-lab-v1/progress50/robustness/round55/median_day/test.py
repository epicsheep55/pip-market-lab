"""Synthetic month boundaries and halted paths. --verify consumes the lead's recorded paths."""
from copy import deepcopy
from datetime import datetime, UTC
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
lib = runpy.run_path(str(HERE / "module.py"))
grid = lib["_grid"](datetime(2025, 8, 30, tzinfo=UTC), datetime(2025, 9, 3, tzinfo=UTC))
symbols = {0: "BTC", 5: "ETH", 11: "SOL", 12: "XRP"}
source = [dict(decision=d, symbol=symbols.get(i, "")) for i, (d, _, _) in enumerate(grid)]
both = {1: dict(reviews=source), 2: dict(reviews=deepcopy(source))}
cal = lib["_calendar"](grid, both)


def path(policy, n=16):
    reviews, sales = [], []
    for i, (d, s, _, _) in enumerate(cal[:n]):
        odd = d[:10] in ("2025-08-31", "2025-09-01")
        lag = "2" if policy == "two" or (policy == "odd" and odd) or (policy == "even" and not odd) else "1"
        status = "blank" if not s else "close" if i in (5, 12) else "bought"
        reviews.append(dict(decision=d, symbol=s, lag=lag, status=status))
        if status == "bought":
            entry = d[:11] + f"{int(d[11:13]) + int(lag):02d}:00Z"
            sales.append(dict(decision=d, symbol=s, lag=lag, entry=entry))
    return dict(reviews=reviews, sales=sales, halt=cal[n][0] if n < 16 else "", cash=None if n < 16 else "8")


for p, delays, nominations, lots, adjacent in (
    ("one", 0, 0, 0, 0), ("two", 16, 4, 2, 3), ("odd", 8, 2, 1, 1), ("even", 8, 2, 1, 0)):
    r = lib["_path"](cal, p, path(p))
    assert r["review_n"] == 16 and r["sale_days"] == 2
    assert (r["delay_reviews"], r["delay_nominations"], r["delay_sales"],
            r["adjacent_delay_days"]) == (delays, nominations, lots, adjacent)
for n in (0, 4, 8, 9):
    r = lib["_path"](cal, "odd", path("odd", n))
    assert r["review_n"] == n and r["observed_only"] and r["halt"] == cal[n][0]
    assert r["adjacent_delay_days"] == int(n > 8)
    assert r["delay_reviews"] == max(0, n - 4) and r["planned_delay_reviews"] == 8
for fault in ("blank", "entry", "missing", "halt", "source"):
    bad = path("odd")
    if fault == "blank":
        bad["reviews"][8]["lag"] = "1"
    elif fault == "entry":
        bad["sales"][0]["entry"] = "2025-08-30T02:00Z"
    elif fault == "missing":
        bad["sales"].pop()
    elif fault == "halt":
        bad["halt"] = cal[15][0]
    try:
        if fault == "source":
            damaged = deepcopy(both)
            damaged[2]["reviews"][0]["symbol"] = "ETH"
            lib["_calendar"](grid, damaged)
        else:
            lib["_path"](cal, "odd", bad)
    except ValueError:
        pass
    else:
        raise AssertionError(fault)
print("Four schedules, four halted prefixes and five damaged records passed")

if "--verify" in sys.argv:
    ledger = runpy.run_path(str(HERE.parent / "ledger.py"))
    cases = ledger["archive"]()
    result = lib["analyze"](cases, ledger["paths"](cases))
    for k, r in result.items():
        print(k, *(r[f] for f in ("review_n", "delay_reviews", "delay_nominations", "delay_sales",
                                  "sale_days", "adjacent_delay_days", "halt")))
