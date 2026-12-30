"""Post-score diagnostic using only the frozen PIP-301 review tables.

For identical survivor counts, would the first k original names be different?
No new accounts or price data. This diagnostic cannot revise the frozen decision.
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PIN = "50f5a8c87de34a54401302b2f84f511d17c139ab72678a28626dc31ee9b6e7ea"


def require(ok):
    if not ok:
        raise ValueError("sealed result or logic check failed")


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def sheet(name):
    with (ROOT / name).open(encoding="ascii", newline="") as f:
        return list(csv.DictReader(f))


require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
        and sys.version_info[:2] == (3, 12))
require(digest("Receipt.json") == PIN)
for name, h in json.loads((ROOT/"Receipt.json").read_bytes())["sha256"].items():
    require(digest(name) == h)

signals, accounts, months = (sheet(f + ".csv") for f in ("Signals", "Accounts", "Months"))
years = {}
for y in range(2016, 2027):
    rows = sorted((r for r in signals if int(r["year"]) == y), key=lambda r: int(r["rank_before"]))
    require([int(r["rank_before"]) for r in rows] == list(range(1, 6)))
    held = [r["ticker"] for r in rows if r["keep"] == "1"]
    first = [r["ticker"] for r in rows[:len(held)]]
    years[y] = dict(kept=held, first_k=first, k=len(held), same=held == first,
                    shared=len(set(held).intersection(first)), contrast=0 < len(held) < 5)

overlap = {}
for n in (6, 12, 16, 60, 66, 126):
    fresh = [r for r in accounts if r["strategy"] == "screen" and r["cost"] == "standard"
             and int(r["months"]) == n]
    identical = [r["start"] for r in fresh
                 if all(years[y]["same"] for y in range(int(r["start"][:4]), int(r["end"][:4])+1))]
    overlap[n] = dict(windows=len(fresh), same_target_history=len(identical))

periods = {}
for cost in ("standard", "stress"):
    rows = [r for r in months if r["strategy"] == "screen" and r["cost"] == cost]
    require(len(rows) == 126 and rows[0]["month"] == "2016-01" and rows[-1]["month"] == "2026-06")
    periods[cost] = {}
    for lo, hi in ((0, 12), (0, 16), (12, 126), (120, 126), (0, 126)):
        part = rows[lo:hi]
        periods[cost][part[0]["month"] + " through " + part[-1]["month"]] = dict(
            opening=float(part[0]["opening"]), closing=float(part[-1]["closing"]),
            net=float(part[-1]["closing"])-float(part[0]["opening"]),
            lost=sum(float(r["net"]) < 0 for r in part), hits=sum(float(r["net"]) >= 4000 for r in part),
            cumulative_hits=sum(float(r["closing"]) >= 40000+4000*(j+lo+1) for j, r in enumerate(part)))

result = dict(post_score=True, input_receipt=PIN, calculation_sha256=digest("identity.py"),
              years=years, overlapping_windows=overlap, continuous=periods,
              slots=sum(r["k"] for r in years.values()), shared=sum(r["shared"] for r in years.values()),
              shared_years=sum(r["same"] for r in years.values()),
              years_with_contrast=sum(r["contrast"] for r in years.values()))
out = (json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")
target = ROOT / "Identity.json"
if not target.exists():
    with target.open("xb") as f:
        f.write(out)
require(target.read_bytes() == out)
print(digest("Identity.json"))
