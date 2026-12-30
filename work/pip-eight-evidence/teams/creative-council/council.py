"""Deterministic SOLUSDC paper replay using only the verified local cache."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE))
from native import S, H, CH, D, T, CASES, bounds, iso, path, tape

PERIODS = ("dev", "a", "b", "ab", "dec")
QUORUM = {12: 10, 15: 13}
SEATS = (
    ("tape_guard", ">="), ("range_guard", "<"), ("discount_buyer", "<="),
    ("seller_tracker", "<"), ("floor_scout", "<"), ("reclaim_judge", ">"),
    ("range_reader", ">="), ("hourly_momentum", ">"), ("breadth", ">="),
    ("retest", ">"), ("session", ">="), ("headroom", ">="),
    ("cost_basis", ">"), ("participation", ">"), ("asymmetry", ">= and >0"),
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Vote(NamedTuple):
    left: float | None
    right: float | None
    verdict: str


def compare(which, left, right):
    if any(v is None or not math.isfinite(v) for v in (left, right)):
        return Vote(None, None, "A")
    op = SEATS[which - 1][1]
    passed = {">=": left >= right, ">": left > right, "<=": left <= right,
              "<": left < right, ">= and >0": left >= right and left > 0}[op]
    return Vote(left, right, "Y" if passed else "N")


def decide(votes, size):
    require(size in QUORUM and len(votes) >= size, "invalid panel")
    marks = tuple(x.verdict for x in votes[:size])
    count = marks.count("Y")
    veto = marks[:2] != ("Y", "Y")
    return count, veto, count >= QUORUM[size] and not veto


def ballots(q, t):
    """A decision at t cannot read a candle whose open is t or later."""
    def bar(k):
        require(k < t and k % S == 0, "look-ahead or off-clock input")
        return q[k]

    def candles(a, b):
        return [bar(k) for k in range(a, b, S)]

    def close(hours):
        return bar(t - hours * H - S)[3]

    def volume(end):
        return sum(row[4] for row in candles(end - CH, end))

    def safe(fn):
        try:
            result = fn()
            return result if math.isfinite(result) else None
        except (KeyError, IndexError, TypeError, ZeroDivisionError, OverflowError):
            return None

    def comparison(idx, lhs, rhs):
        return compare(idx, safe(lhs), safe(rhs))

    def extreme(a, b, field, select):
        values = [row[field] for row in candles(t-a*H, t-b*H)]
        return select(values) if all(math.isfinite(v) for v in values) else None

    c = safe(lambda: close(0))
    low = safe(lambda: extreme(6, 0, 2, min))
    high = safe(lambda: extreme(6, 0, 1, max))
    floor = safe(lambda: extreme(24, 6, 2, min))
    roof = safe(lambda: extreme(72, 6, 1, max))
    turnover = safe(lambda: volume(t))

    def balance(direction):
        rows = candles(t-H, t)
        if not all(math.isfinite(x) for row in rows for x in (row[0], row[3], row[4])):
            return None
        return sum(r[4] for r in rows if (r[3] - r[0]) * direction > 0)

    def breadth():
        rows = candles(t-H, t)
        if not all(math.isfinite(r[0]) and math.isfinite(r[3]) for r in rows):
            return None
        return sum(r[3] > r[0] for r in rows)

    def middle(values):
        return median(values) if all(map(math.isfinite, values)) else None

    return (
        comparison(1, lambda: bar(t-S)[4], lambda: 500),
        comparison(2, lambda: high/low-1, lambda: .12),
        comparison(3, lambda: c, lambda: .99 * middle([close(i*6) for i in range(1, 29)])),
        comparison(4, lambda: close(6), lambda: close(24)),
        comparison(5, lambda: low, lambda: floor),
        comparison(6, lambda: c, lambda: floor),
        comparison(7, lambda: c, lambda: (high+low)/2),
        comparison(8, lambda: c, lambda: close(1)),
        comparison(9, breadth, lambda: 7),
        comparison(10, lambda: extreme(1, 0, 2, min), lambda: extreme(2, 1, 2, min)),
        comparison(11, lambda: turnover, lambda: middle([volume(t-i*D) for i in range(1, 8)])),
        comparison(12, lambda: roof, lambda: 1.05*c),
        comparison(13, lambda: c, lambda: sum(r[3]*r[4] for r in candles(t-CH, t))/turnover),
        comparison(14, lambda: balance(1), lambda: balance(-1)),
        comparison(15, lambda: roof-c, lambda: 2*(c-low)),
    )


def clock(q, lo, hi):
    require(lo % CH == hi % CH == 0 and hi-lo > T+S, "invalid period")
    for k in range(lo-7*D-CH, hi, S):
        require(k in q, "missing bar " + str(k))
        row = q[k]
        require(len(row) == 5 and all(math.isfinite(x) and x > 0 for x in row)
                and row[2] <= min(row[0], row[3]) <= max(row[0], row[3]) <= row[1],
                "invalid bar " + str(k))
    return range(lo, hi-T-S+1, CH)


def compact(result, stress):
    return dict(n=result["n"], wins=result["win"], net=round(result["net"], 9),
                stress=round(stress["net"], 9), no_best=round(result["no_best"], 9))


def summary(size):
    return dict(
        name=f"Failed-auction council ({size} seats)",
        method=(f"Require {QUORUM[size]}/{size} closed-bar votes and both simulated "
                "risk approvals every six hours. Look for recovery of a prior low "
                "with room below an earlier high. Use the shared native paper exits."),
        assumptions=[
            "SOLUSDC spot proxy, USDC at $1, each period independently starts at $8 including 0.010 SOL.",
            "Five-minute delayed open, one position, -12% stop, +18% target, 72-hour expiry.",
            "50,000 lamports per side and 10 bps per leg. Stress removes another 1% of sale proceeds.",
            "Realized net USD excludes idle reserve repricing. No-best deletes one best closed trade without refilling.",
        ],
        limitations=[
            "Correlated deterministic price and turnover tests. No LLM votes or independent expert evidence.",
            "Previously studied public tape. The continuous run overlaps A and B. December is partial.",
            "Historical proxy fills and fixed costs. No live quotes, wallet, network, token or route safety checks.",
            "The two simulated vetoes cannot stand in for Pip's active controls. Paper only. No live eligibility.",
        ],
        strategies_tested=2, seats=size, minimum_yes=QUORUM[size], veto_seats=[1, 2],
        paper_only=True, live_eligible=False, periods={})


def replay(p, votes_csv, decisions_csv, trades_csv):
    q = tape(p)
    lo, hi = bounds(p)
    timestamps = clock(q, lo, hi)
    times = {12: [], 15: []}
    totals = [Counter() for _ in SEATS]
    decisions = []
    veto_count = 0
    extra_rejections = Counter()
    for t in timestamps:
        votes = ballots(q, t)
        for i, (v, (role, op)) in enumerate(zip(votes, SEATS), 1):
            votes_csv.writerow([p, t, i, role, v.left, op, v.right, v.verdict])
            totals[i-1][v.verdict] += 1
        a, veto, base = decide(votes, 12)
        b, _, extended = decide(votes, 15)
        require(not extended or base, "quorum nesting violated")
        veto_count += int(veto)
        if base:
            times[12].append(t)
        if extended:
            times[15].append(t)
        elif base:
            absent = [str(i) for i in range(13, 16) if votes[i-1].verdict != "Y"]
            extra_rejections[",".join(absent)] += 1
        decisions.append((t, "".join(v.verdict for v in votes), a, b, veto, base, extended))

    periods, fills, details = {}, {}, {}
    for size in QUORUM:
        cases = {case: path(q, times[size], lo, hi, CASES[case]) for case in ("primary", "stress")}
        periods[size] = compact(cases["primary"], cases["stress"])
        details[str(size)] = dict(signals=len(times[size]))
        for case, result in cases.items():
            fills[size, case] = {x["signal"] for x in result["trades"]}
            require(result["n"] + sum(result["skipped"].values()) == len(times[size]), "lost signals")
            details[str(size)][case] = {k: result[k] for k in
                                        ("n", "win", "net", "fees", "skipped", "closed_dd", "exits")}
            for x in result["trades"]:
                trades_csv.writerow([p, size, case, x["signal"], x["buy"], x["sell"], x["entry"],
                                     x["exit"], x["cash_in"], x["cash_out"], x["raw"], x["fee"],
                                     x["net"], x["reason"]])
    for t, marks, a, b, veto, base, extended in decisions:
        decisions_csv.writerow([p, t, iso(t), marks, a, b, int(veto), int(base), int(extended),
                                *[int(t in fills[s, f]) for s in QUORUM for f in ("primary", "stress")]])
    stats = dict(first_utc=iso(timestamps[0]), last_utc=iso(timestamps[-1]), clocks=len(timestamps),
                 vetoed=veto_count, votes={name: dict(total) for (name, _), total in zip(SEATS, totals)},
                 base_only_signals=len(times[12])-len(times[15]),
                 additional_non_yes_seats_on_base_only=extra_rejections,
                 shared_fills=len(fills[12, "primary"] & fills[15, "primary"]),
                 only_12_fills=len(fills[12, "primary"] - fills[15, "primary"]),
                 only_15_fills=len(fills[15, "primary"] - fills[12, "primary"]), panels=details)
    return periods, stats


def digest(file):
    h = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def source_hashes():
    return {label: digest(HERE / label) for label in (
        "PLAN.md", "council.py", "test_council.py", "../../native.py",
        "../../spot.py", "../../tail.py", "../../sealed.json", "../../selection.json")}


def encode(obj):
    return json.dumps(obj, indent=2, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n"


def freeze():
    target = HERE / "freeze.json"
    require(not any((HERE/f).exists() for f in OUTPUTS), "cannot freeze after outputs exist")
    with target.open("x", encoding="utf-8", newline="") as stream:
        stream.write(encode(dict(utc=datetime.now(timezone.utc).isoformat(), sha256=source_hashes())))


OUTPUTS = ("voters.csv", "decisions.csv", "trades.csv", "summary.json", "comparison12.json", "audit.json")


class Artifact:
    """Verify a replay without altering existing artifacts or buffering the whole audit."""
    def __init__(self, filename, verify):
        self.target = HERE / filename
        self.h = hashlib.sha256()
        self.stream = None if verify else self.target.open("xb")

    def write(self, content):
        data = content.encode("utf-8")
        self.h.update(data)
        if self.stream is not None:
            self.stream.write(data)
        return len(content)

    def close(self):
        if self.stream is not None:
            self.stream.close()
        require(self.h.hexdigest() == digest(self.target), "replay mismatch " + self.target.name)


def run(verify):
    seal = json.loads((HERE / "freeze.json").read_text("utf-8"))
    require(seal["sha256"] == source_hashes(), "changed source after freeze")
    require(all((HERE/name).is_file() == verify for name in OUTPUTS), "check output presence or use --verify")
    files = {name: Artifact(name, verify) for name in OUTPUTS}
    votes_csv, decisions_csv, trades_csv = (csv.writer(files[f], lineterminator="\n") for f in OUTPUTS[:3])
    votes_csv.writerow("period signal seat role lhs operator rhs vote".split())
    decisions_csv.writerow(("period signal utc votes yes12 yes15 veto signal12 signal15 "
                            "fill12 stress_fill12 fill15 stress_fill15").split())
    trades_csv.writerow(("period size case signal buy sell entry exit micro_in micro_out "
                         "lamports network_usd net_usd reason").split())
    reports = {size: summary(size) for size in QUORUM}
    audit = {}
    for p in PERIODS:
        values, audit[p] = replay(p, votes_csv, decisions_csv, trades_csv)
        for s in QUORUM:
            reports[s]["periods"][p] = values[s]
        print(p, values, flush=True)
    files["audit.json"].write(encode(audit))
    files["summary.json"].write(encode(reports[15]))
    files["comparison12.json"].write(encode(reports[12]))
    for artifact in files.values():
        artifact.close()
    print("Verified", len(files), "artifacts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for option in ("freeze", "run", "verify"):
        mode.add_argument("--"+option, action="store_true")
    args = parser.parse_args()
    if args.freeze:
        freeze()
    else:
        run(args.verify)
