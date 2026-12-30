"""Pure receipt check. Concurrent elapsed intervals do not prove concurrent CPU work."""

from datetime import date
from math import isfinite
import re


# A conservative advisory tick for coarse Windows clock / process accounting.
# The receipt does not measure actual timer resolution or thread counts.
TICK_NS = 15_625_000


def _require(ok, field):
    if not ok:
        raise ValueError(field)


def _utc(value):
    _require(type(value) is str, "UTC type")
    parts = re.fullmatch(
        r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})\.([0-9]{9})Z",
        value,
    )
    _require(parts, "UTC format")
    y, m, d, h, minute, s, ns = map(int, parts.groups())
    _require(h < 24 and minute < 60 and s < 60, "UTC time")
    return ((date(y, m, d).toordinal() * 24 + h) * 3600 + minute * 60 + s) * 10**9 + ns


def _ms(value):
    # Milliseconds are reported to the nearest microsecond, including integer zeros.
    _require(type(value) in (float, int) and 0 <= value < 2**63 and isfinite(value)
             and round(value, 3) == value, "millisecond field")
    return value


def _flags(obj):
    _require(type(obj) is dict and obj.get("research_only") is True
             and type(obj.get("orders")) is int and obj["orders"] == 0, "research boundary")


def proof(receipt):
    """Validate timings and flags. Membership and artifact pins belong to the caller."""
    _flags(receipt)
    jobs = receipt.get("jobs")
    _require(type(jobs) is list and jobs and type(receipt.get("worker_count")) is int
             and len(jobs) == receipt["worker_count"], "worker count")
    _require(receipt.get("lab_relative") is True, "lab flag")
    start, end = _utc(receipt.get("start")), _utc(receipt.get("end"))
    _require(start <= end, "batch chronology")
    names, pids = set(), set()
    starts, finishes, offsets, review = [], [], [], []
    changes, elapsed, utc_delta, cpu_delta = {}, {}, {}, {}
    for row in jobs:
        _flags(row)
        _require(row.get("reference_equal") is True, "reference flag")
        name, pid = row.get("name"), row.get("pid")
        _require(type(name) is str and name.strip() == name and name and name not in names, "name")
        _require(type(pid) is int and pid > 0 and pid not in pids, "pid")
        names.add(name)
        pids.add(pid)
        a, b = row.get("began_ns"), row.get("finished_ns")
        _require(type(a) is type(b) is int and 0 <= a < b < 2**63, "monotonic interval")
        u, v = _utc(row.get("began_utc")), _utc(row.get("finished_utc"))
        _require(start <= u <= v <= end, "UTC envelope")
        starts.append(a)
        finishes.append(b)
        offsets.extend((u - a, v - b))
        changes[a] = changes.get(a, 0) + 1
        changes[b] = changes.get(b, 0) - 1
        elapsed[name] = b - a
        _require(_ms(row.get("wall_ms")) == round((b - a) / 1e6, 3), "wall duration")
        utc_delta[name] = (v - u) - (b - a)
        cpu_delta[name] = round(_ms(row.get("cpu_ms")) * 1000) * 1000 - (b - a)
        if abs(utc_delta[name]) > TICK_NS:
            review.append(name + " UTC drift")
        if cpu_delta[name] > TICK_NS:
            review.append(name + " CPU exceeds elapsed by over one tick")

    # Sweep half-open intervals, coalescing all starts and ends at the same instant.
    previous = min(starts)
    active = peak = swept = weighted = 0
    for now, change in sorted(changes.items()):
        if active == len(jobs):
            swept += now - previous
        weighted += active * (now - previous)
        active += change
        peak = max(peak, active)
        previous = now
    common = min(finishes) - max(starts)
    _require(active == 0 and weighted == sum(elapsed.values()) and swept == max(0, common),
             "sweep disagreement")
    _require(receipt.get("all_overlapped") is (swept > 0)
             and _ms(receipt.get("simultaneous_window_ms")) == round(swept / 1e6, 3),
             "overlap flags")
    spread = max(offsets) - min(offsets)
    if spread > TICK_NS:
        review.append("inconsistent clock offsets across endpoints")
    return dict(workers=len(jobs), peak=peak, common_ns=common, swept_common_ns=swept,
                elapsed_ns=elapsed, utc_minus_elapsed_ns=utc_delta, cpu_minus_elapsed_ns=cpu_delta,
                utc_envelope_ns=end - start, offset_spread_ns=spread, advisory_tick_ns=TICK_NS,
                review_needed=review, scope="Recorded elapsed intervals only. CPU concurrency is unknown.")
