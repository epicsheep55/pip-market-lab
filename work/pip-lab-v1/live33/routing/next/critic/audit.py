"""Independent oracle for inert, single-evaluation scanner fixtures with fixed sizes."""

ROW = frozenset(("ordinal", "calls", "votes", "status", "full", "at", "exit_at"))
MONITOR = frozenset(("cycle", "at", "skipped", "requested", "failed", "complete", "fresh_until"))
SKIPS = (
    "Quote skipped after a failed safety check",
    "Quote skipped · no verified recent independent sale",
    "Quote skipped · account is unavailable or full",
    "Quote deferred · required Sniper chart check failed",
    "Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass",
    "Quote deferred · at least three independent checks cannot pass",
    "Quote skipped · route preparation unavailable",
    "Quote skipped · public reader unavailable",
)
TTL = 60
LEG_GAP = 12


def require(ok, message):
    if not ok:
        raise ValueError(message)


def count(value):
    return type(value) is int and value >= 0


def seconds(value):
    return type(value) in (int, float) and 0 <= value <= 1e20


def audit(rows, monitor, cycle):
    """Count reader invocations, never HTTP dispatches. No clock means no freshness claim."""
    require(count(cycle), "invalid cycle")
    require(type(rows) is list, "invalid row list")
    now = None
    if monitor is not None:
        require(type(monitor) is dict and monitor.keys() == MONITOR, "monitor shape")
        require(count(monitor["cycle"]) and monitor["cycle"] == cycle, "wrong monitor cycle")
        now = monitor["at"]
        require(seconds(now), "invalid observation time")
    seen, expires = set(), []
    skips = bypassed = cooldown = entry_cooldown = stale = future = incomplete = unclocked = 0
    for row in rows:
        require(type(row) is dict and row.keys() == ROW, "row shape")
        ordinal = row["ordinal"]
        require(count(ordinal) and ordinal < len(rows) and ordinal not in seen, "duplicate or missing ordinal")
        seen.add(ordinal)
        require(count(row["votes"]) and row["votes"] == 1, "missing or repeated evaluation")
        require(count(row["calls"]) and row["calls"] <= 1, "invalid or repeated quote reader")
        status = row["status"]
        require(type(status) is str and (status == "" or bool(status.strip())), "unclassified route")
        start, end = row["at"], row["exit_at"]
        if status in SKIPS or status == "":
            require(row["calls"] == 0, "reader called for a pre-call skip")
            require(row["full"] is False and start is None and end is None, "skip retained a receipt")
            skips += 1
            bypassed += status == ""
            continue
        require(row["calls"] == 1, "unexplained non-dispatch")
        if status in ("entry on cooldown", "exit on cooldown", "cooldown"):
            cooldown += 1
            entry_cooldown += status != "exit on cooldown"
        if (row["full"] is not True or status != "verified" or not seconds(start)
                or not seconds(end) or not 0 <= end - start <= LEG_GAP):
            incomplete += 1
        elif now is None:
            unclocked += 1
        elif end > now:
            future += 1
        elif now - start > TTL:
            stale += 1
        else:
            expires.append(start + TTL)
    requests = len(rows) - skips
    result = dict(monitor_present=monitor is not None, rows=len(rows), votes=len(rows), skipped=skips,
                  requested=requests, bypassed=bypassed, cooldown=cooldown, entry_cooldown=entry_cooldown,
                  incomplete=incomplete, stale=stale, future=future, unclocked=unclocked,
                  complete=None, failed=None, fresh_until=None)
    if monitor is None:
        return result
    result.update(complete=len(expires), failed=requests - len(expires), fresh_until=max(expires, default=0))
    require(incomplete + stale + future == result["failed"], "failed count mismatch")
    for field in ("skipped", "requested", "failed", "complete"):
        require(count(monitor[field]) and monitor[field] == result[field], "wrong count " + field)
    deadline = monitor["fresh_until"]
    require(seconds(deadline) and deadline == result["fresh_until"],
            "invalid expiry")
    return result
