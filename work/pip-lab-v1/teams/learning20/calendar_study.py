"""PIP-164. Reconstruct cutoffs and overlapping exposure from sealed local histories."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from math import floor
import json
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ARCHIVE = ROOT / "run01"
RECEIPT = "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e"
PLAN = "572919a17518f628406f42198a201d032dae66e6b2d626a5369531b0f61e0567"
DATES = ("2026-02-01", "2026-06-01", "2026-06-08", "2026-08-01", "2026-12-01")
H = 3600
GROUPS = ("majors", "solana")


def verify(test, reason):
    if not test:
        raise ValueError(reason)


def timestamp(iso):
    return int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp())


BOUNDS = tuple(map(timestamp, DATES))


def pinned(path, expected):
    raw = path.read_bytes()
    verify(sha256(raw).hexdigest() == expected, path.name)
    return raw


def load():
    pinned(HERE / "Plan.md", PLAN)
    ref = json.loads(pinned(ARCHIVE / "receipt.json", RECEIPT))
    protocol = json.loads(pinned(ROOT / "protocol.json", ref["plan"]))["data"]
    pinned(ROOT / "Study.md", protocol["spec"])
    for file in ("sim.py", "features.py", "rules.py"):
        pinned(ROOT / "engine" / file, protocol["rules"][file])
    original = json.loads(pinned(ARCHIVE / "outcomes.json", ref["digest"]))
    arms, summary = {}, []
    for entry in sorted(ref["records"], key=lambda z: z["worker"]):
        key = entry["worker"]
        a = json.loads(pinned(ARCHIVE / f"arm-{key:02d}.json", entry["sha"]))
        verify(key == a["arm"] and a["plan"] == ref["plan"], "wrong arm")
        arms[key] = a["books"]
        for group in GROUPS:
            for o in arms[key][group]["outcomes"]:
                summary.append({k: v for k, v in o.items() if k != "trades"})
    verify(list(arms) == list(range(1, 13)) and len(summary) == 216 and summary == original,
           "source reconciliation")
    return arms, protocol


def book(arms, arm, group, phase="later", case="standard"):
    [value] = [x for x in arms[arm][group]["outcomes"]
               if (x["phase"], x["scenario"]) == (phase, case)]
    return value


def tickets(cash):
    return min(620000, ((min(820000, cash // 10)-6200)//10000)*10000)


def reconcile(x, arm, group, protocol):
    start, end = map(lambda v: timestamp(v+"-01"), protocol["periods"][group][2:])
    verify((x["id"], x["group"], x["bps"], x["fee"]) == (arm, group, 20, 3100),
           "scheduled terms")
    previous = start-1
    cash, rounding = 8_000_000, 0
    for decision, _, entry, exit_at, _, size, rate, pnl, after in x["trades"]:
        verify(previous < decision and decision % (6*H) == 0 and decision+H == entry
               and entry <= exit_at < end, "sale clock")
        verify(420000 <= size == tickets(cash), "size")
        # The stored ratio has 12 fractional places. Never replace the booked cash change.
        delta = abs(floor(size * rate * 998**2 / 1_000_000)-size-6200-pnl)
        verify(delta <= 1, "modeled costs")
        rounding += bool(delta)
        verify(cash+pnl == after, "settlement")
        previous, cash = exit_at, after
    u = x["unresolved"]
    if u is not None:
        verify(previous < u["decision"] and u["decision"]+H == u["entry"] <= u["unknown"] < end
               and u["size"] == tickets(cash) >= 420000, "unpriced chronology")
    verify(len(x["trades"]) == x["n"] and cash-8_000_000 == x["closed_net"] and
           x["net"] == (None if u else cash-8_000_000), "ledger totals")
    return rounding


def blocks(times):
    return [sum(a <= t < b for t in times) for a, b in zip(BOUNDS, BOUNDS[1:])]


def schedule(arms, protocol, group):
    windows, positions, missing, by_arm = [], [], [], []
    rounding = 0
    for arm in arms:
        x = book(arms, arm, group)
        rounding += reconcile(x, arm, group, protocol)
        times = [t[0] for t in x["trades"]]
        windows.extend(times)
        positions.extend(x["trades"])
        if x["unresolved"]:
            missing.append(x["unresolved"]["decision"])
        by_arm.append(dict(arm=arm, closed_by_period=blocks(times), unresolved=bool(x["unresolved"]),
                           original_full_net_micro_usd=x["net"],
                           original_stress_micro_usd=book(arms, arm, group, case="stress")["net"],
                           original_passive_micro_usd=x["hold_sol"]))
    coverage = {}
    for label, subset in (("full", slice(None)), ("before_june_1", slice(1)),
                          ("from_june_1", slice(1, None)), ("from_june_8", slice(2, None))):
        counts = {k["arm"]: sum(k["closed_by_period"][subset]) for k in by_arm}
        reaching = [a for a, n in counts.items() if n >= 100]
        coverage[label] = dict(known_closes=sum(counts.values()), max_closes_per_arm=max(counts.values()),
                               arms_at_least_100_closes=reaching,
                               also_complete_full_path=[a for a in reaching if not by_arm[a-1]["unresolved"]])
    return dict(by_arm=by_arm, closed_by_period=blocks(windows), unresolved_by_period=blocks(missing),
                coverage=coverage, distinct_closed_decision_times=len(set(windows)),
                distinct_all_purchase_times=len(set(windows+missing)),
                earlier_decisions_sold_on_or_after_boundary={
                    date[5:]: sum(t[0] < cutoff <= t[3] for t in positions)
                    for date, cutoff in zip(DATES[1:-1], BOUNDS[1:-1])},
                one_microdollar_rate_rounding=rounding)


def overlap(arms, phase):
    def sets(group, when):
        books = [book(arms, a, group, when) for a in arms]
        times = range(timestamp(books[0]["start"]+"-01"), timestamp(books[0]["end"]+"-01"), 6*H)
        trades = [t for x in books for t in x["trades"]]
        sols = [t for t in trades if t[1] in ("SOLUSDT", "SOLUSDC")]
        return {
            "six_hour_slots": set(times),
            "shared_decision_times_with_closed_purchases": {t[0] for t in trades},
            "shared_SOL_decision_times": {t[0] for t in sols},
            "shared_SOL_decision_entry_exit_times": {(t[0], t[2], t[3]) for t in sols},
            "same_quoted_pair_and_interval": {tuple(t[:4]) for t in trades},
            # Count each touched hourly quote once including entry and exit marks.
            "shared_SOL_hourly_marks_during_closed_positions":
                {v for t in sols for v in range(t[2], t[3]+H, H)}
        }
    left, right = sets("majors", "later"), sets("solana", phase)
    return {k: len(v & right[k]) for k, v in left.items()}


def study():
    arms, protocol = load()
    verify(max(timestamp(protocol["periods"][g][2]+"-01") for g in GROUPS) == BOUNDS[1]
           and BOUNDS[2] == BOUNDS[1]+168*H, "calendar mismatch")
    return dict(scope="Historical diagnostic only. Original books unchanged. No fresh outcomes.",
                plan_sha256=PLAN, run01_receipt_sha256=RECEIPT,
                study_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                bucket_starts_and_exclusive_end=DATES, time_basis="UTC decision timestamp",
                broad_later_vs_solana={p: overlap(arms, p) for p in ("validation", "later")},
                **{group: schedule(arms, protocol, group) for group in GROUPS})


def emit(name, data):
    verify(sys.version_info[:2] == (3, 12), "requires Python 3.12")
    payload = (json.dumps(data, indent=2, sort_keys=True)+"\n").encode()
    destination = HERE / name
    if destination.exists():
        verify(destination.read_bytes() == payload, f"conflicting output {name}")
    else:
        with destination.open("xb") as stream:
            stream.write(payload)
    print(name, sha256(payload).hexdigest())


if __name__ == "__main__":
    emit("Calendar.json", study())
