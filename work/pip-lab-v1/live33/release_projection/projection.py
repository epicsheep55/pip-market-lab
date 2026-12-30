"""Compare two small public summaries at one instant. No files, services or account fields."""

COUNTS = ("skipped", "requested", "failed", "complete")
BASE = {"cycle", "at", "candidates"}
SCANNER = BASE | set(COUNTS) | {"quote_state", "remaining"}
POLL = BASE | {"quote_monitor"}
MONITOR = {"cycle", "at", "fresh_until", *COUNTS}
MAX_TIME = 253402300800


def number(x):
    return type(x) in (int, float) and -MAX_TIME < x < MAX_TIME


def count(x):
    return type(x) is int and 0 <= x <= 6


def header(data, checked_at):
    return (type(data["cycle"]) is int and 0 < data["cycle"] < 2**53
            and number(data["at"]) and 0 < data["at"] <= checked_at
            and count(data["candidates"]))


def balanced(data, total):
    return (all(count(data[k]) for k in COUNTS)
            and data["skipped"] + data["requested"] == total
            and data["failed"] + data["complete"] == data["requested"])


def compare(scanner, poll, *, checked_at, same_run, interval=30, dashboard_current=True):
    """Return a comparison, never a decision about trading, connectivity or coverage of one row.

    Inputs are sanitized projections, not raw status. Use a common clock in seconds.
    'remaining' is the signed difference between the scanner deadline and checked_at.
    It is None if no pair was completed. Pass only the equality of run identifiers.
    Optional poll.safety counts visible rows with the exact safety-skip message.
    """
    if (type(same_run) is not bool or type(dashboard_current) is not bool
            or not number(checked_at) or checked_at <= 0
            or type(interval) is not int or not 30 <= interval <= 300
            or type(scanner) is not dict or set(scanner) != SCANNER
            or type(poll) is not dict or set(poll) not in (POLL, POLL | {"safety"})
            or type(scanner["quote_state"]) is not str):
        return "invalid"
    state = scanner["quote_state"]
    if state == "invalid":
        return "invalid"
    if not same_run or state in ("pending", "legacy_recent", "legacy_unverified"):
        return "unavailable"
    if (not header(scanner, checked_at) or not header(poll, checked_at)
            or not balanced(scanner, scanner["candidates"])):
        return "invalid"
    age = checked_at - scanner["at"]
    left = scanner["remaining"]
    if scanner["complete"]:
        if (not number(left) or left <= -checked_at
                or left > scanner["at"] + 60 - checked_at):
            return "invalid"
        expected = ("recent",) if left >= 0 else ("expired",)
    elif left is not None:
        return "invalid"
    elif scanner["requested"]:
        expected = ("failed",)
    elif not scanner["candidates"]:
        expected = ("no_candidates",)
    else:
        expected = ("safety_skipped", "skipped")
    if state not in (("stale",) if age > interval + 105 else expected):
        return "invalid"
    m = poll["quote_monitor"]
    if m is None:
        return "unavailable"
    if (type(m) is not dict or set(m) != MONITOR
            or type(m["cycle"]) is not int or m["cycle"] != poll["cycle"]
            or type(m["at"]) is not type(poll["at"]) or m["at"] != poll["at"]
            or not balanced(m, poll["candidates"]) or not number(m["fresh_until"])
            or ("safety" in poll and (not count(poll["safety"]) or poll["safety"] > m["skipped"]))):
        return "invalid"
    until = m["fresh_until"]
    if not (0 < until <= m["at"] + 60 if m["complete"] else type(until) is int and until == 0):
        return "invalid"
    if poll["cycle"] != scanner["cycle"]:
        if poll["cycle"] < scanner["cycle"] and poll["at"] < scanner["at"]:
            return "earlier"
        if poll["cycle"] > scanner["cycle"] and poll["at"] > scanner["at"]:
            return "retry"
        return "invalid"
    if (type(scanner["at"]) is not type(m["at"]) or scanner["at"] != m["at"]
            or any(scanner[k] != m[k] for k in COUNTS)
            or (m["complete"] and left != until - checked_at)):
        return "mismatch"
    if not dashboard_current or age > interval + 65:
        return "earlier"
    if len(expected) == 2:
        if "safety" not in poll:
            return "counts_only"
        all_blocked = poll["safety"] == poll["candidates"]
        if all_blocked != (state == "safety_skipped"):
            return "mismatch"
    return "match"
