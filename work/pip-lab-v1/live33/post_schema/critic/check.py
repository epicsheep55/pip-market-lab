"""A synthetic oracle for a fixed, observed series of completed public snapshots."""
import ast
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "operator/trial02/core"
INPUTS = {
    "pipeline.py": ("bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1",
                    {"_next_cycle_base"}),
    "storage.py": ("05aa5782f3628dc4530c3799d7a5dad59d0d677362c491d23f39671079b49948",
                   {"fingerprint"}),
    "quote_monitor.py": ("d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b",
                         {"_time", "summarize_quotes", "validated_monitor"}),
}


def definitions():
    # Compile only the selected pure functions. No app modules or data are loaded.
    space = dict(hashlib=hashlib, json=json, math=math, QUOTE_TTL=60)
    for path, (pin, names) in INPUTS.items():
        data = (SRC / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != pin:
            raise ValueError("source drift")
        nodes = [n for n in ast.parse(data.decode()).body
                 if isinstance(n, ast.FunctionDef) and n.name in names]
        if len(nodes) != len(names):
            raise ValueError("missing definition")
        exec(compile(ast.Module(nodes, type_ignores=[]), "<pure>", "exec"), space)
    return space


F = definitions()
N, BEFORE, CUT, DEADLINE = 40, 200, 10000, 11000
SESSION = "synthetic"


def series(widths):
    snapshots, journal, total = [], [], BEFORE
    for offset, width in enumerate(widths, 1):
        cycle, start = N + offset, CUT + offset * 60
        scans = []
        for j in range(width):
            evidence = {"fictional": True, "ordinal": j, "observed_at": start}
            scan = dict(cycle=cycle, at=start + j + 1, source="live",
                        votes=["synthetic"] * 12, amount=0.50, approved=False, entered=False,
                        quote_coverage=False, quote_status="Quote skipped after a failed safety check",
                        evidence_hash=F["fingerprint"](evidence))
            scans.append(scan)
            journal.append(dict(deepcopy(scan), event="skip", mode="live", evidence=evidence))
        total += width
        status = dict(mode="live", paper=False, phase="watching", run_id=SESSION,
                      cycle=cycle, scan_started_at=start, at=start + 10, progress_at=start + 10,
                      scans=scans, totals={"scans": total})
        status["quote_monitor"] = F["summarize_quotes"](status)
        snapshots.append((start + 11, status))
    return snapshots, journal


def completion_key(s):
    return F["fingerprint"]({k: s[k] for k in
        ("run_id", "cycle", "at", "scan_started_at", "scans", "quote_monitor")} |
        {"cumulative": s["totals"]["scans"]})


def oracle(snapshots, journal):
    """Ordered post-cut records are assumed available and physically contiguous."""
    prev, total, offset, empty, last_seen = CUT, BEFORE, 0, 0, CUT
    accepted = {}
    for seen, status in snapshots:
        if not last_seen <= seen <= DEADLINE:
            return "deadline"
        last_seen = seen
        if status["run_id"] != SESSION:
            return "restart"
        if (status["mode"] != "live" or status["paper"] is not False
                or status["phase"] != "watching" or "reserved_cycle" in status):
            return "unfinished"
        cid = status["cycle"]
        if type(cid) is not int:
            return "cycle"
        if cid in accepted:
            if completion_key(status) != accepted[cid]:
                return "conflict"
            continue
        if cid != N + len(accepted) + 1 or cid > N + 12:
            return "cycle"
        start, end = status["scan_started_at"], status["at"]
        if not (prev <= start <= end <= seen and end > prev):
            return "stale"
        current, scans = status["totals"]["scans"], status["scans"]
        if type(current) is not int or current - total != len(scans):
            return "count"
        if not F["validated_monitor"](status):
            return "monitor"
        for scan in scans:
            if offset >= len(journal):
                return "short"
            row = journal[offset]
            if not start <= scan["at"] <= end:
                return "row_time"
            if (row["mode"] != "live" or row["cycle"] != cid
                    or F["fingerprint"](row["evidence"]) != scan["evidence_hash"]
                    or any(row.get(key) != scan[key] for key in
                           ("at", "source", "evidence_hash", "votes", "amount", "quote_coverage"))):
                return "mismatch"
            offset += 1
        empty += int(not scans)
        accepted[cid] = completion_key(status)
        prev, total = end, current
    if len(accepted) != 12 or offset != len(journal):
        return "gap"
    return ("complete", empty, offset)


def naive(rows):
    return len({r["cycle"] for r in rows}) == 12


def check():
    blocked = {}
    def reject(name, snapshots, rows, reason):
        if oracle(snapshots, rows) != reason:
            raise AssertionError(name)
        blocked[name] = reason

    live, records = series([1] * 12)
    if oracle(live, records) != ("complete", 0, 12):
        raise AssertionError("baseline")
    valid, fewer = series([1] * 5 + [0, 2] + [1] * 5)
    if naive(fewer) or oracle(valid, fewer) != ("complete", 1, 12):
        raise AssertionError("completed zero cycle with smaller positive batch")
    blank = valid[5][1]
    expected = {"cycle": blank["cycle"], "at": blank["at"], "skipped": 0,
                "requested": 0, "failed": 0, "complete": 0, "fresh_until": 0}
    if F["validated_monitor"](blank) != expected:
        raise AssertionError("empty monitor must match all seven fields")
    first, first_rows = deepcopy((live, records))
    initial = first[0][1]
    initial["scans"][0]["at"] = first_rows[0]["at"] = initial["scan_started_at"] - 1
    if not F["validated_monitor"](initial):
        raise AssertionError("this adverse example must pass the upper-bound-only monitor")
    reject("first_review_before_scan", first, first_rows, "row_time")
    repeated = deepcopy(live)
    published = deepcopy(live[-1][1])
    published["progress_at"] += 1
    repeated.append((live[-1][0] + 1, published))
    if oracle(repeated, records) != ("complete", 0, 12):
        raise AssertionError("progress refresh counted twice")
    published["scans"][0]["amount"] = 0.82
    reject("changed_repeat", repeated, records, "conflict")

    for name, edits, why in (
        ("heartbeat_only", {"at": CUT, "progress_at": live[-1][0]}, "stale"),
        ("changed_session", {"run_id": "another"}, "restart"),
        ("scanning_keeps_old_rows", {"phase": "scanning", "reserved_cycle": N + 13}, "unfinished"),
        ("startup_inherits_old_at", {"phase": "starting", "scans": []}, "unfinished"),
        ("reservation", {"reserved_cycle": N + 13}, "unfinished"),
        ("monitor_mismatch", {"quote_monitor": {}}, "monitor"),
        ("unreconciled_total", {"totals": {"scans": BEFORE + 13}}, "count"),
        ("future_publication", {"at": DEADLINE}, "stale"),
        ("future_start", {"scan_started_at": DEADLINE}, "stale"),
    ):
        altered = deepcopy(live)
        altered[-1][1].update(edits)
        reject(name, altered, records, why)
    reject("late_poll", [*live[:-1], (DEADLINE + 1, live[-1][1])], records, "deadline")
    reject("skipped_status", live[:5] + live[6:], records, "cycle")
    reject("physical_duplicate", live, records + records[-1:], "gap")
    reject("partial_publication", live[:-1], records, "gap")
    wider, rows = series([1] * 11 + [2])
    if not naive(rows[:-1]):
        raise AssertionError("partial counterexample")
    reject("twelve_distinct_but_torn", wider, rows[:-1], "short")
    reject("equal_count_substitution", wider, rows[:-1] + rows[-2:-1], "mismatch")
    reject("inverted_batch", wider, rows[:-2] + rows[-2:][::-1], "mismatch")

    # Two distinct histories, same twelve journal IDs and same final status.
    # One has a completed empty sixth cycle. The other reserves it and crashes.
    quiet, history = series([1] * 5 + [0] + [1] * 7)
    reserved = dict(quiet[4][1], phase="scanning", reserved_cycle=N + 6, run_id="prior")
    first_after = F["_next_cycle_base"](reserved, True) + 1
    crash = [(t, dict(s, run_id="prior")) for t, s in quiet[:5]] + quiet[6:]
    if not (naive(history) and first_after == quiet[6][1]["cycle"]
            and quiet[-1] == crash[-1] and all("run_id" not in x for x in history)
            and [s["cycle"] for _, s in crash] == [x["cycle"] for x in history]):
        raise AssertionError("restart witness")
    reject("reserved_slot_lost", crash, history, "restart")
    reject("missed_empty_status", quiet[:5] + quiet[6:], history, "cycle")
    if oracle(quiet[:12], history[:11]) != ("complete", 1, 11):
        raise AssertionError("twelve slots can have eleven rows")
    shifted, shifted_rows = series([0] + [1] * 12)
    if not (naive(shifted_rows) and all(r["cycle"] == N + i + 2 for i, r in enumerate(shifted_rows))):
        raise AssertionError("consecutive counterexample")
    reject("twelve_consecutive_wrong_cut", shifted[1:], shifted_rows, "cycle")
    return dict(valid_controls=4, rejected=len(blocked), failures_blocked=blocked,
                same_journal_and_last_status=True, naive_false_positive=True,
                naive_false_negative=True, synthetic=True, fresh_sales=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
