"""UTC coverage and case counts for a single normalized paper record.

This report assumes the caller verified rule identity, uniqueness, timing rules
and evidence. It checks the observation range and performs no price calculations.
"""
from calendar import monthrange
from datetime import datetime


def _utc(value):
    if not isinstance(value, str) or len(value) != 20 or not value.endswith("Z"):
        raise ValueError("Expected a UTC timestamp in YYYY-MM-DDTHH:MM:SSZ form")
    instant = datetime.fromisoformat(value)
    if instant.isoformat() != value[:-1] + "+00:00":
        raise ValueError("Expected UTC with whole seconds")
    return instant


def _month(instant):
    return instant.date().isoformat()[:7]


def report(rows, rule, as_of):
    """Count both boundary seconds. Elapsed time is their difference.

    Monthly closed, missed and open counts partition the final cases by exit,
    signal and unresolved entry respectively. open_at_end is a snapshot of
    purchases awaiting a sale at each cutoff and must not be summed.
    """
    start, end = _utc(rule["start"]), _utc(as_of)
    if end < start:
        raise ValueError("Observation ends before it starts")
    months = {}
    cursor = start.replace(day=1, hour=0, minute=0, second=0)
    while True:
        last = cursor.replace(day=monthrange(cursor.year, cursor.month)[1],
                              hour=23, minute=59, second=59)
        key = _month(cursor)
        months[key] = dict(month=key, full=start <= cursor and last <= end,
                           closed=0, missed=0, open=0, open_at_end=0)
        if end <= last:
            break
        cursor = (cursor.replace(month=cursor.month + 1) if cursor.month < 12
                  else cursor.replace(year=cursor.year + 1, month=1))

    for row in rows:
        status = row["status"]
        signal = _utc(row["signal"])
        if not start <= signal <= end:
            raise ValueError("Signal outside observation")
        if status == "missed":
            if row.get("entry") is not None or row.get("exit") is not None:
                raise ValueError("Missed signal has an action")
            months[_month(signal)]["missed"] += 1
            continue
        if status not in ("open", "closed"):
            raise ValueError("Unknown case status")
        entry = _utc(row["entry"])
        if not signal < entry <= end:
            raise ValueError("Entry outside observation or out of order")
        months[_month(entry)]["open_at_end"] += 1
        if status == "open":
            if row.get("exit") is not None:
                raise ValueError("Open case has an exit")
            months[_month(entry)]["open"] += 1
            continue
        exit_at = _utc(row["exit"])
        if not entry <= exit_at <= end:
            raise ValueError("Exit outside observation or out of order")
        months[_month(exit_at)]["closed"] += 1
        months[_month(exit_at)]["open_at_end"] -= 1

    outstanding = 0
    for item in months.values():
        outstanding += item["open_at_end"]
        item["open_at_end"] = outstanding
    full = sum(item["full"] for item in months.values())
    totals = {k: sum(item[k] for item in months.values()) for k in ("closed", "missed", "open")}
    return dict(elapsed_seconds=int((end - start).total_seconds()), full_months=full,
                partial_months=len(months) - full, months=list(months.values()), **totals)
