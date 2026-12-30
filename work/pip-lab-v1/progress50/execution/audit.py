"""Check every dated opportunity against archived status and recorded execution only."""
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
base = Path(__file__).resolve().parents[2]
archive = base / "teams/quantity_hold"
margin = base / "runs/brief29/margin"
proof = json.loads((archive / "Receipt.json").read_bytes())["outputs"]
summary = json.loads((margin / "Summary.json").read_bytes())
day = datetime.fromisoformat
h = timedelta(hours=1)
start, end = day("2025-08-01T00:00Z"), day("2026-12-28T00:00Z")


def verified(path, expected):
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == expected
    return path


def rows(name):
    with verified(archive / name, proof[name]).open(encoding="ascii", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("case", "all/10/lot") == "all/10/lot":
                yield row


assert proof["Signals.csv"] == summary["inputs"]["teams/quantity_hold/Signals.csv"]
lots = json.loads(verified(margin / "Lots.json", summary["log"]).read_bytes())
sales = iter(lots["0"]["active"])
expected, occupied = start, start - h
status, reasons = Counter(), Counter()
for s, r in zip(rows("Signals.csv"), rows("Reviews.csv"), strict=True):
    assert day(s["decision_utc"]) == expected
    assert all(r[key] == s[key] for key in ("decision_utc", "symbol", "regime"))
    sym, result, stage = s["symbol"], r["disposition"], r["stage"]
    if not sym:
        assert result == "abstain"
        status["no_pick"] += 1
    elif expected <= occupied:
        assert result == "busy"
        status[result] += 1
    elif expected + 25*h >= end:
        assert result == "late"
        status[result] += 1
    elif result == "sale":
        t, name, entry, exit_at, why, quantity, buy, *_ = next(sales)
        assert (t, name, why, quantity, buy) == (s["decision_utc"], sym, stage, r["units"], r["price"])
        assert day(entry) == expected + h and day(exit_at) < end
        duration = day(exit_at) - day(entry)
        assert ((why == "stop" and 0*h <= duration < 24*h)
                or (why == "time" and duration == 24*h))
        occupied = day(exit_at)
        reasons[why] += 1
        status["sales"] += 1
    else:
        assert result in ("lot_floor", "base_min") and stage in ("close", "open")
        status["failed_" + stage] += 1
        reasons[result, sym] += 1
    expected += 6*h

original = summary["costs"]["0"]
assert expected == end and next(sales, None) is None
assert dict(status) == dict(original["skipped"], sales=original["sales"])
assert reasons == {"time": 263, "stop": 3, ("lot_floor", "SOL"): 4,
                   ("base_min", "TAO"): 119, ("base_min", "ZEC"): 85,
                   ("base_min", "BNB"): 45, ("base_min", "BTC"): 33}
assert status.total() == (end - start) // (6*h) == 2056
print("Scheduled reviews", status.total(), status)
print("Reached sizing", reasons.total(), reasons)

# Size overlap only. No historical fee or simulated profit is transferred to this study.
resale = margin.parent / "resale"
agreement = json.loads((resale / "Agreement.json").read_bytes())
assert agreement["match"] is True
coverage = json.loads(verified(resale / "Coverage.json", agreement["sources"]["Coverage.json"]).read_bytes())
sizes = coverage["sizes_usdc_millionths"]
assert sizes == {"500000": 2, "750000": 5, "820000": 5}
for budget, count in ((800000, 7), (620000, 2)):
    fit = sum(n for p, n in sizes.items() if 420000 <= int(p) and int(p) + 2 * 3100 <= budget)
    assert fit == count
    print("Public size comparison in millionths at parity, including two assumed charges", budget, fit)
