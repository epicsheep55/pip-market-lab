"""PIP-465. Cross-cycle oracle for one inert scanner instance.

Cycle numbers are synthetic offsets. The first full pair is an adversarial
predecessor, not a reconstruction of the observed all-safety baseline.
"""

from math import isfinite


_SERIES = (
    ("complete",),
    ("safety", "safety", "safety"),
    (),
    ("cooldown",),
    ("complete",),
    ("safety", "failed", "complete"),
    ("complete", "failed", "safety"),
    ("rejected", "sale", "cooldown"),
    ("cooldown", "sale", "rejected"),
    ("complete", "sale", "complete"),
    ("sale",),
    ("complete",),
    (),
)


def _require(ok, cycle, message):
    if not ok:
        raise AssertionError(f"Cycle {cycle} {message}")


def _number(x):
    return type(x) in (int, float) and isfinite(x)


def check(run_series):
    """Invoke one series and verify per-row decisions before aggregate counts."""
    records = run_series([list(kinds) for kinds in _SERIES])
    _require(type(records) is list and len(records) == len(_SERIES), 17664, "record count")
    published = any(record["monitor"] is not None for record in records)
    totals = dict(skipped=0, requested=0, failed=0, complete=0, votes=0)
    cleared = 0
    for cycle, (kinds, record) in enumerate(zip(_SERIES, records, strict=True), 17664):
        _require(type(record["cycle"]) is int and record["cycle"] == cycle, cycle, "wrong sequence")
        rows = record["rows"]
        _require(type(rows) is list and len(rows) == len(kinds), cycle, "missing or repeated rows")
        outage = bool(kinds) and all(k == "safety" for k in kinds)
        _require(record["risk_outage"] is outage, cycle, "incorrect safety outage")
        requested = sum(k not in ("safety", "sale") for k in kinds)
        complete = kinds.count("complete")
        expected = dict(skipped=len(kinds)-requested, requested=requested,
                        failed=requested-complete, complete=complete)
        expiry = 0
        for i, (kind, row) in enumerate(zip(kinds, rows, strict=True)):
            _require(type(row["ordinal"]) is int and row["ordinal"] == i, cycle, "row order")
            _require(type(row["votes"]) is int and row["votes"] == 1, cycle, "evaluation count")
            _require(type(row["calls"]) is int and row["calls"] == int(kind not in ("safety", "sale")),
                     cycle, "enrichment count")
            _require(type(row["status"]) is str and row["full"] is (kind == "complete"),
                     cycle, "pair coverage")
            if row["full"]:
                legs = row["at"], row["exit_at"]
                _require(all(_number(t) and t > 0 for t in legs), cycle, "missing pair times")
                expiry = max(expiry, min(legs) + 60)
        for key, count in expected.items():
            totals[key] += count
        totals["votes"] += len(rows)
        if published:
            monitor = record["monitor"]
            _require(type(monitor) is dict, cycle, "monitor dropped mid-series")
            if "cycle" in monitor:
                _require(type(monitor["cycle"]) is int and monitor["cycle"] == cycle,
                         cycle, "previous monitor leaked")
            for key, count in expected.items():
                _require(type(monitor.get(key)) is int and monitor[key] == count,
                         cycle, f"incorrect {key}")
            _require(_number(monitor.get("fresh_until")) and monitor["fresh_until"] == expiry,
                     cycle, "freshness leaked or wrong pair deadline")
            cleared += int(complete == 0)
    return {"cycles": len(records), "monitor": published, "zero_deadlines_checked": cleared, **totals}
