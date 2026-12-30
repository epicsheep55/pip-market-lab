"""Independent switch2 lifecycle replay. No external calls or application imports."""

OUTER = {"launch", "execution", "active"}
SCANNER = {"guardian", "supervisor", "worker"}


def _ordinary(held):
    return "busy" if "launch" in held else "possible"


def _direct(held, stop, preserve):
    if held & SCANNER:
        return "busy"
    return "stopped" if stop and preserve else "possible"


def _copy(case):
    held = OUTER | SCANNER
    events = ["verify", "apply"]
    if case.startswith("rollback"):
        events.append("verify old")
    else:
        events.append("confirm")
    if case not in ("rollback unknown", "owner stop"):
        events.append("unpark")
    for _ in events:
        assert _ordinary(held) == _direct(held, True, False) == "busy"
    if events[-1] != "unpark":
        return "hold with STOP"
    held -= SCANNER
    assert held == OUTER and _ordinary(held) == "busy"
    assert _direct(held, False, False) == "possible"  # handoff after edits
    if case == "spawn failed":
        return "STOP absent, child not created"
    if _direct(held, case == "new stop", True) == "stopped":
        return "honor new STOP"
    held |= SCANNER
    assert _ordinary(held) == _direct(held, False, False) == "busy"
    if case in ("snapshot failed", "timeout"):
        return "child unconfirmed"
    return "old watch, rethrow" if case == "rollback verified" else "new watch"


def _evidence(case):
    # Previous cycle 10. The initial heartbeat must be linked before recording 11.
    first = ("guard", "run", 1, 2, 3)
    linked = case != "unlinked"
    observed = first if linked else None
    second = ("other", "next", 4, 5, 6) if case == "new generation" else first
    cycle = 12 if case in ("unlinked", "later cycle", "new generation") else 11
    if observed is not None and second != observed:
        return "reject generation"
    if observed is None and cycle != 11:
        return "reject missed first"
    if case == "stop after poll":
        return "reject STOP at ready"
    return f"first 11, ready {cycle}"


def run():
    paths = {case: _copy(case) for case in (
        "copy", "rollback verified", "rollback unknown", "owner stop", "new stop",
        "spawn failed", "snapshot failed", "timeout")}
    assert list(paths.values()) == [
        "new watch", "old watch, rethrow", "hold with STOP", "hold with STOP",
        "honor new STOP", "STOP absent, child not created", "child unconfirmed", "child unconfirmed"]
    pairs = {case: _evidence(case) for case in (
        "matched", "unlinked", "new generation", "stop after poll", "later cycle")}
    assert list(pairs.values()) == [
        "first 11, ready 11", "reject missed first", "reject generation",
        "reject STOP at ready", "first 11, ready 12"]
    return {"custody": paths, "evidence": pairs}
