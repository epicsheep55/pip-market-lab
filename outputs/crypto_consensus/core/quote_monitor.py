"""Read-only health for one completed scan. Never an input to a vote or an order."""
from __future__ import annotations

import math
import re

from agents.proof import QUOTE_TTL


def _time(value):
    return type(value) in (int, float) and 0 < value < 253402300800 and math.isfinite(value)


def timeout_detail(sources):
    """Only publish a count of distinct reports still missing after connection timeouts."""
    if type(sources) is not dict:
        return ""
    reports, detail = sources.get("RugCheck"), sources.get("RugCheck detail")
    if type(reports) is not str or type(detail) is not str:
        return ""
    totals = re.fullmatch(r"([0-6])/([1-6]) reports?", reports)
    missing = re.fullmatch(r"(1 connection timeout|[2-6] connection timeouts)", detail)
    if totals and missing and int(detail[0]) <= int(totals[2]) - int(totals[1]):
        return detail
    return ""


def summarize_quotes(status):
    """Count screened candidates, not HTTP calls. Rebuild from per-row observations.

    The two clocks are private status metadata. A complete pair was observed at
    review time. Its deadline is never extended to the ballot or publication time.
    The latest deadline says only that at least one candidate still has a pair.
    """
    if type(status) is not dict or status.get("mode") != "live" or status.get("paper") is not False:
        return {}
    cycle, at, scans = (status.get(k) for k in ("cycle", "at", "scans"))
    if (type(cycle) is not int or not 0 < cycle < 2**53 or not _time(at)
            or type(scans) is not list or len(scans) > 6):
        return {}
    skipped = complete = 0
    until = 0
    for row in scans:
        if (type(row) is not dict or row.get("source") != "live"
                or type(row.get("cycle")) is not int or row["cycle"] != cycle
                or not _time(row.get("at")) or row["at"] > at
                or type(row.get("quote_coverage")) is not bool
                or type(row.get("quote_status")) is not str or not row["quote_status"]):
            return {}
        label = row["quote_status"]
        begin, end = row.get("quote_at"), row.get("exit_quote_at")
        if row["quote_coverage"]:
            if (label != "Two-way quote checked" or not _time(begin) or not _time(end)
                    or not 0 <= end - begin <= 12 or not end <= row["at"] <= begin + QUOTE_TTL):
                return {}
            complete += 1
            until = max(until, begin + QUOTE_TTL)
        elif label == "Two-way quote checked" or begin is not None or end is not None:
            return {}
        elif label.startswith(("Quote skipped ", "Quote deferred ")):
            skipped += 1
    requested = len(scans) - skipped
    return {"cycle": cycle, "at": at, "skipped": skipped, "requested": requested,
            "failed": requested - complete, "complete": complete, "fresh_until": until}


def validated_monitor(status):
    """Reject malformed or mismatched telemetry. Never relay arbitrary input fields."""
    monitor = status.get("quote_monitor") if type(status) is dict else None
    if type(monitor) is not dict or len(monitor) != 7:
        return {}
    expected = summarize_quotes(status)
    if not expected or monitor.keys() != expected.keys():
        return {}
    for key, value in expected.items():
        actual = monitor[key]
        if type(actual) is not type(value) or actual != value:
            return {}
    return expected
