"""Synthetic independent brute-force day and hour boundary checks."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from pathlib import Path
import runpy

lib = runpy.run_path(str(Path(__file__).with_name("module.py")))
first = datetime(2025, 12, 20, tzinfo=UTC)
end = datetime(2026, 1, 15, tzinfo=UTC)


def sale(date, amount):
    return dict(exit=date, debit=".50", credit=str(D(".50") + D(amount)), net=amount)


def verify(rows):
    scan, net = lib["_scan"](rows, first, end)
    intervals = []
    t = first
    while t + timedelta(days=7) <= end:
        close = t + timedelta(days=7)
        members = [D(r["net"]) for r in rows if t <= datetime.fromisoformat(r["exit"]) < close]
        crosses = (close - timedelta(microseconds=1)).month != t.month
        intervals.append((t, close, sum(members, D(0)), len(members), crosses))
        t += timedelta(hours=1)
    for name, hit in scan.items():
        eligible = [p for p in intervals if (not name.startswith("midnight") or p[0].hour == 0)
                    and (not name.endswith("within_month") or not p[4])]
        winner = max(eligible, key=lambda p: p[2])
        assert datetime.fromisoformat(hit["start"]) == winner[0]
        assert datetime.fromisoformat(hit["end"]) == winner[1]
        assert (hit["net"], hit["count"], hit["cross_month"]) == winner[2:]
        assert hit["ties"] == sum(p[2] == winner[2] for p in eligible)
    return lib["_compare"](scan, 8 + net, scan["hourly"])


boundary = [sale("2025-12-29T23:00Z", ".2"), sale("2026-01-05T22:00Z", ".1")]
r = verify(boundary)
assert r["cross_month"] and r["month_clipping_lost"] and D(r["month_clipping_loss"]) == D(".1")
assert r["residual_changed"] and not r["hourly_above_cash"] and r["midnight_above_cash"]
assert D(r["hourly_after"]) == 8 and D(r["midnight_after"]) == D("8.1")
tie = verify([sale("2026-01-07T00:00Z", ".05")])
assert tie["cross_month"] and not tie["month_clipping_lost"] and tie["midnight_ties"] == 7
exact = verify([sale("2025-12-25T00:00Z", ".2"), sale("2025-12-31T23:00Z", ".1"),
                sale("2026-01-01T00:00Z", "-.3")])
assert not exact["cross_month"] and exact["midnight_end"] == "2026-01-01T00:00Z"
assert exact["midnight_count"] == 2 and exact["midnight_ties"] == 1
last = verify([sale("2026-01-14T23:00Z", ".1")])
assert last["midnight_end"] == "2026-01-15T00:00Z"
empty = verify([])
assert empty["midnight_count"] == 0 and empty["midnight_ties"] == 20
key = ("24", "full", "kucoin", "0")
case = dict(cash="8.30", sales=boundary, account={})
ref = dict(start="2025-12-29T23:00Z", end="2026-01-05T23:00Z", net="0.30", count=2, ties=1)
assert lib["analyze"]({key: case}, {key: ref})["|".join(key)]["residual_changed"]
for bad in (dict(ref, net=".29"), dict(ref, count=1), dict(ref, ties=2)):
    try:
        lib["analyze"]({key: case}, {key: bad})
    except ValueError:
        pass
    else:
        raise AssertionError("wrong reference accepted")
print("Five synthetic tapes x four window types, API check and three rejected references passed")
