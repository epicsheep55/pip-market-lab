"""Independent lifecycle schedules for the three-lock switch. Pure memory only."""

RESERVED = ("launch", "execution", "active")
SCANNER = ("guardian", "supervisor", "worker")


def _take(owners, names, actor):
    acquired = []
    for name in names:
        if name in owners:
            for entry in reversed(acquired):
                del owners[entry]
            return False
        owners[name] = actor
        acquired.append(name)
    return True


def _supervise(owners, stop, preserve):
    if any(name in owners for name in SCANNER):
        return "busy", stop
    if preserve and stop:
        return "stopped", True
    assert _take(owners, SCANNER, "scanner")
    return "running", False


def _path(event):
    owners = {}
    assert _take(owners, RESERVED, "installer")
    out = dict(held=[], stop=True, child="none", ready=False, source="before")

    def checkpoint(phase):
        assert all(owners.get(k) == "installer" for k in RESERVED)
        assert not _take(owners, ("launch",), "other start")
        out["held"].append(phase)

    try:
        checkpoint("drained")
        if event == "direct_while_drained":
            out["child"], out["stop"] = _supervise(owners, True, False)
            return out
        if event == "preserve_while_drained":
            out["child"], out["stop"] = _supervise(owners, True, True)
            return out
        if event == "rollback_unverified":
            out["source"] = "unknown"
            return out
        out["source"] = "before" if event == "rollback_verified" else "after"
        checkpoint("verified")
        if event == "stop_changed":
            return out  # reject before consumption
        out["stop"] = False
        checkpoint("unparked")
        if event == "spawn_failed":
            return out
        if event == "new_stop":
            out["stop"] = True
        out["child"], out["stop"] = _supervise(owners, out["stop"], True)
        checkpoint("spawned")
        if out["child"] != "running" or event == "timeout":
            return out
        assert _supervise(owners, False, False) == ("busy", False)
        checkpoint("first scan")
        if event == "snapshot_failed":
            return out
        if event == "stop_after_poll":
            out["stop"] = True  # unobserved between the loop guard and ready record
        out["ready"] = event != "rollback_verified"
        checkpoint("return")
        return out
    finally:
        for lock in reversed(RESERVED):
            del owners[lock]
        out["remaining"] = sorted(owners)


def _pair(first, established):
    # Each tuple is (run, guardian, worker, cycle). All other conditions pass.
    # The first iteration has a posted worker scan but no matching parent heartbeat.
    snapshot = None
    for observation, linked in ((first, False), (established, True)):
        if snapshot is None:
            assert observation[3] == 11  # previous cycle 10
            snapshot = observation
        if linked:
            return dict(first=list(snapshot), ready=list(observation), same=snapshot == observation)


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    for lock in RESERVED:
        owners = {lock: "other"}
        assert not _take(owners, RESERVED, "installer") and owners == {lock: "other"}
    paths = {name: _path(name) for name in (
        "normal", "direct_while_drained", "preserve_while_drained", "new_stop",
        "stop_changed", "rollback_verified", "rollback_unverified", "spawn_failed",
        "timeout", "snapshot_failed", "stop_after_poll")}
    assert paths["normal"]["ready"] and "first scan" in paths["normal"]["held"]
    assert paths["direct_while_drained"]["child"] == "running" and not paths["direct_while_drained"]["stop"]
    for name in ("preserve_while_drained", "new_stop", "stop_changed", "rollback_unverified"):
        assert paths[name]["stop"] and not paths[name]["ready"] and not paths[name]["remaining"]
    assert paths["rollback_verified"]["source"] == "before" and paths["rollback_verified"]["child"] == "running"
    assert not paths["rollback_verified"]["ready"]
    assert not paths["spawn_failed"]["stop"] and paths["spawn_failed"]["child"] == "none"
    for name in ("timeout", "snapshot_failed"):
        assert paths[name]["child"] == "running" and not paths[name]["stop"] and not paths[name]["ready"]
    assert paths["stop_after_poll"]["ready"] and paths["stop_after_poll"]["stop"]
    first = ("a", "g", 1, 11)
    pairs = [_pair(first, second) for second in (first, ("b", "h", 2, 12), ("a", "g", 1, 12))]
    assert [p["same"] for p in pairs] == [True, False, False]
    return dict(refused_busy=list(RESERVED), paths=paths, first_vs_ready=pairs)
