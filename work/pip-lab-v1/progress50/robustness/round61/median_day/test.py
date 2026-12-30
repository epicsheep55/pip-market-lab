"""Synthetic calendar checks. --verify also checks the original authenticated diagonals."""
from copy import deepcopy
from datetime import datetime, UTC, timedelta
from pathlib import Path
import runpy
import sys

lib = runpy.run_path(str(Path(__file__).with_name("module.py")))
start = datetime(2026, 11, 27, tzinfo=UTC)
end = datetime(2026, 12, 1, tzinfo=UTC)
choices = []
reviews = []
for i in range(16):
    d = (start + timedelta(hours=6*i)).strftime("%Y-%m-%dT%H:00Z")
    symbol = {3: "BTC", 4: "ETH", 7: "SOL"}.get(i, "")
    choices.append(dict(decision=d, kucoin=symbol, binance={3: "BTC", 4: "XRP"}.get(i, "")))
    reviews.append(dict(decision=d, symbol=symbol, status={3: "bought", 4: "busy", 7: "late"}.get(i, "blank")))

grid = lib["_grid"](choices, start, end)
check = lib["_check"]
counts = check(grid, "kucoin", reviews, reviews)
assert (counts["reviews"], counts["nominations"], counts["blank"]) == (16, 3, 13)
assert (counts["late_slots"], counts["too_late"], counts["busy_late"], counts["truncated"]) == (12, 2, 1, 1)
assert (counts["common"], counts["conflicting"], counts["signal_only"]) == (1, 1, 1)
threshold = lib["_grid"](choices[:1], start, start+timedelta(hours=6))
assert threshold[0][3] and not grid[3][3] and grid[4][3]
for fault in ("duplicate", "missing", "nomination", "late", "blank", "diagonal", "truncated"):
    altered = deepcopy(reviews)
    if fault == "duplicate":
        altered[4] = altered[3]
    elif fault == "missing":
        altered.pop()
    elif fault == "nomination":
        altered[3]["symbol"] = "ETH"
    elif fault == "late":
        altered[3]["status"] = "late"
    elif fault == "blank":
        altered[2]["status"] = "busy"
    elif fault == "diagonal":
        altered[3]["status"] = "close"
    else:
        altered[7]["status"] = "bought"
    try:
        check(grid, "kucoin", altered, reviews if fault == "diagonal" else None)
    except ValueError:
        pass
    else:
        raise AssertionError(fault)
print("Synthetic review grid, eligibility, occupancy, conflicts and seven corruptions passed")

if "--verify" in sys.argv:
    grids, controls = lib["_source"]()
    for (window, feed, fee), rows in controls.items():
        result = check(grids[window], feed, rows)
        print(window, feed, fee, result["reviews"], result["nominations"],
              result["too_late"], result["truncated"],
              [r["decision"] for r, g in zip(rows, grids[window]) if r["status"] == "busy" and g[3]])
