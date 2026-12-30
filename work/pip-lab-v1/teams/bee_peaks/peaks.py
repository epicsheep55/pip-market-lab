"""PIP-165. Summarize the published hourly equity observations without interpolation."""

import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT.parent / "beebots"
LOCK = "60e5692b02ad52c89945503fc4268c2890ca7b6554eddb751fe558e0176d7234"
CSV = "beebots-30-days-hourly.csv"
SERIES = ("breezy", "bizzy", "boozy", "total")
BASE = dict(zip(SERIES, (33_300, 33_300, 33_300, 99_900)))
FIRST = datetime.fromisoformat("2026-09-25T17:00Z")
LAST = datetime.fromisoformat("2026-10-25T17:00Z")
FORMAT = "%Y-%m-%dT%H:%MZ"
HOUR = timedelta(hours=1)
GRID = [(FIRST + HOUR * i).strftime(FORMAT) for i in range(721)]


def require(yes, message):
    if not yes:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def raw_source():
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    lock = (ROOT / "Freeze.json").read_bytes()
    require(digest(lock) == LOCK, "Unrecognized protocol receipt")
    freeze = json.loads(lock)
    require(freeze["plan_sha256"] == digest((ROOT / "Plan.md").read_bytes()), "Changed plan")
    files = {name: (SRC / name).read_bytes() for name in freeze["beebots"]}
    require({k: digest(v) for k, v in files.items()} == freeze["beebots"], "Changed source")
    published = json.loads(files["Sources.json"])["csv"]
    require(digest(files[CSV]) == published["sha256"] and len(files[CSV]) == published["bytes"],
            "Public receipt mismatch")
    return files[CSV]


def cents(raw):
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", raw), "Missing, malformed or subcent amount")
    value = Decimal(raw)
    require(value > 0, "Nonpositive reading")
    return int(value * 100)


def parse(raw):
    lines = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(next(lines) == ["hour_utc"] + [x + "_usd" for x in SERIES], "Unexpected columns")
    rows, previous = [], None
    for i, line in enumerate(lines, 2):
        require(len(line) == 5, f"Unexpected column count at line {i}")
        when = datetime.fromisoformat(line[0])
        require(line[0] == when.strftime(FORMAT) and when.minute == 0, "Off-grid timestamp")
        require(FIRST <= when <= LAST and (previous is None or when > previous), "Date range or order")
        r = dict(zip(SERIES, map(cents, line[1:]), strict=True))
        r["hour_utc"] = line[0]
        r["source_line"] = i
        r["residual"] = r["total"] - sum(r[name] for name in SERIES[:3])
        rows.append(r)
        previous = when
    require(rows and rows[0]["hour_utc"] == GRID[0] and rows[-1]["hour_utc"] == GRID[-1], "Missing endpoint")
    return rows


def percent(change, denominator):
    return str((Decimal(100) * change / denominator).quantize(Decimal(".000001"), rounding=ROUND_HALF_UP))


def profile(rows, key):
    values = [r[key] for r in rows]
    base = BASE[key]
    high, low = max(values), min(values)
    high_rows = [r for r in rows if r[key] == high]
    low_rows = [r for r in rows if r[key] == low]
    later = rows[values.index(high):]
    later_low = min(r[key] for r in later)
    trough_rows = [r for r in later if r[key] == later_low]
    above = sum(v > base for v in values)
    equal = values.count(base)
    record = dict(series=key, base=base, first=values[0],
                  peak=high, peak_utc=high_rows[0]["hour_utc"], peak_hits=len(high_rows),
                  peak_gain=high-base, peak_pct=percent(high-base, base),
                  low=low, low_utc=low_rows[0]["hour_utc"], low_hits=len(low_rows),
                  after_low=later_low, after_low_utc=trough_rows[0]["hour_utc"],
                  drop_to_low=high-later_low, drop_to_low_pct=percent(high-later_low, high),
                  last=values[-1], final_change=values[-1]-base, final_pct=percent(values[-1]-base, base),
                  giveback=high-values[-1], giveback_pct=percent(high-values[-1], high),
                  above=above, equal=equal, below=len(rows)-above-equal)
    require(record["peak_gain"] - record["giveback"] == record["final_change"], "Giveback error")
    require(record["drop_to_low"] >= record["giveback"], "Lowest subsequent balance error")
    ties = {n: [r["hour_utc"] for r in bucket] for n, bucket in
            (("peak", high_rows), ("low", low_rows), ("lowest_at_or_after_peak", trough_rows))}
    ties.update(low_change=low-base, low_pct=percent(low-base, base))
    snapshots = []
    for row in high_rows:
        snap = dict(series=key, hour_utc=row["hour_utc"])
        snap.update({k: row[k] for k in SERIES})
        snap.update({k+"_gain": row[k]-BASE[k] for k in SERIES})
        snap["residual"] = row["residual"]
        require(sum(snap[k+"_gain"] for k in SERIES[:3]) + row["residual"] == snap["total_gain"],
                "Unexplained attribution")
        snapshots.append(snap)
    return record, ties, snapshots


def threshold(rows, key, level):
    indexed = {r["hour_utc"]: r[key] for r in rows}
    runs, current = [], []
    for t in GRID + [None]:
        if t in indexed and indexed[t] > level:
            current.append(t)
        elif current:
            runs.append(dict(start=current[0], end=current[-1], readings=len(current)))
            current = []
    positive = sum(r[key] > level for r in rows)
    equal = sum(r[key] == level for r in rows)
    longest = max((r["readings"] for r in runs), default=0)
    require(sum(r["readings"] for r in runs) == positive, "Threshold run count")
    return dict(level=level, above=positive, equal=equal, below=len(rows)-positive-equal, runs=runs,
                longest_readings=longest, first_above=runs[0]["start"] if runs else None,
                last_above=runs[-1]["end"] if runs else None)


def overlap(rows):
    groups = {}
    for code in (f"{i:03b}" for i in range(8)):
        bucket = [r for r in rows if "".join(str(int(r[k] > BASE[k])) for k in SERIES[:3]) == code]
        best = max((r["total"] for r in bucket), default=None)
        groups[code] = dict(readings=len(bucket), above_999=sum(r["total"] > 99_900 for r in bucket),
                            above_1000=sum(r["total"] > 100_000 for r in bucket), best_total=best,
                            best_utc=[r["hour_utc"] for r in bucket if r["total"] == best])
    require(sum(g["readings"] for g in groups.values()) == len(rows), "Unclassified reading")
    return groups


def serialize(table):
    s = io.StringIO(newline="")
    writer = csv.DictWriter(s, fieldnames=list(table[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return s.getvalue().encode()


def calculate():
    source = raw_source()
    rows = parse(source)
    missing = sorted(set(GRID) - {r["hour_utc"] for r in rows})
    gaps = []
    for previous, following in zip(rows, rows[1:]):
        elapsed = (datetime.fromisoformat(following["hour_utc"]) -
                   datetime.fromisoformat(previous["hour_utc"])) // HOUR
        if elapsed > 1:
            gaps.append({"before": previous["hour_utc"], "after": following["hour_utc"], "missing": elapsed-1})
    require(sum(x["missing"] for x in gaps) == len(missing) == len(GRID)-len(rows), "Calendar mismatch")
    peaks, snapshots, all_times = [], [], {}
    for key in SERIES:
        data, ties, at_high = profile(rows, key)
        peaks.append(data)
        snapshots.extend(at_high)
        all_times[key] = ties
    breakdown = {k: threshold(rows, k, BASE[k]) for k in SERIES}
    breakdown["total_1000"] = threshold(rows, "total", 100_000)
    groups = overlap(rows)
    for code, k in (("999", "total"), ("1000", "total_1000")):
        require(sum(g["above_"+code] for g in groups.values()) == breakdown[k]["above"], "Threshold mismatch")
    separate_max = sum(r["peak"] for r in peaks[:3])
    joint_max = peaks[-1]["peak"]
    signature = Counter(r["residual"] for r in rows)
    report = dict(run="PIP-165", unit="USD cents", source_sha256=digest(source), protocol_sha256=LOCK,
                  first_utc=GRID[0], last_utc=GRID[-1], expected=len(GRID), observed=len(rows),
                  missing=len(missing), gaps=gaps, all_extreme_times=all_times, peaks=peaks, snapshots=snapshots,
                  thresholds=breakdown, simultaneous=groups, displayed_component_residuals=dict(sorted(signature.items())),
                  threshold_disagreements={str(t): sum((r["total"] > t) != (r["total"] - r["residual"] > t)
                                                        for r in rows) for t in (99900, 100000)},
                  sum_of_separate_maxima=separate_max, highest_observed_total=joint_max,
                  separate_minus_joint=separate_max-joint_max,
                  first_snapshot=rows[0], last_snapshot=rows[-1],
                  exchange_orders_verified=0, data_type="published hourly account values")
    return {"Peaks.csv": serialize(peaks), "Snapshots.csv": serialize(snapshots),
            "Summary.json": (json.dumps(report, indent=2) + "\n").encode()}


if __name__ == "__main__":
    require(sys.argv[1:] in (["check"], ["record"]), "Choose check or record")
    for name, blob in calculate().items():
        path = ROOT / name
        if sys.argv[1:] == ["record"] and not path.exists():
            with path.open("xb") as f:
                f.write(blob)
        require(path.read_bytes() == blob, "Changed result " + name)
        print(name, digest(blob))
