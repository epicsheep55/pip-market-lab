"""Synthetic controls for the compare.py 2c96a173 diagnostic handoff only."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
D = run_path(str(HERE / "diagnostics.py"))
validate = D["validate"]
MARKER = "synthetic_private_marker"  # Shape passes the producer's page regex.


def need(ok):
    if not ok:
        raise AssertionError("diagnostic adversarial control failed")


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False)+"\n").encode("ascii")


def rejected(detail, cycles):
    try:
        validate(detail, cycles)
    except ValueError as exc:
        need(len(exc.args) == 1 and type(exc.args[0]) is str and MARKER not in str(exc))
        return
    raise AssertionError("invalid projection accepted")


def alterations(original):
    # Each change is isolated. Valid totals alone cannot bind a ballot.
    for field, value in (("position", True), ("slot", 2), ("target_8", 750000), ("yes", True),
                         ("yes", 1), ("faults", 13), ("chart_ready", 1), ("macro_observed", 0),
                         ("reason", "ready"), ("reason", MARKER), ("rug", [MARKER]),
                         ("rug", ["mint_missing"]*2), ("rug", ["mint_enabled","mint_missing"]),
                         ("rug", ["issuer_warning", "audit_missing"]), (MARKER, 1), ("flags", {})):
        d = deepcopy(original)
        d["diagnostics"][0][field] = value
        yield d
    for field, value in (("creator_history", True), ("macro", False), ("adverse", True),
                         ("safety", 1), ("tape_checked", False), ("rate", MARKER), (MARKER, False)):
        d = deepcopy(original)
        d["diagnostics"][0]["flags"][field] = value
        yield d
    for mode in ("same_count", "missing", "extra", "not_bool", "fault_overlap",
                 "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"):
        d = deepcopy(original)
        r = d["diagnostics"][0]
        v = r["votes"]
        if mode == "same_count":
            v[MARKER] = v.pop("DEV_WATCHER")
        elif mode == "missing":
            del v["RUG_GUARD"]
        elif mode == "extra":
            v[MARKER] = False
        elif mode == "not_bool":
            v["WHALE_TRACKER"] = 0
        elif mode == "fault_overlap":
            r.update(faults=12, yes=1)
            v["RUG_GUARD"] = True
        else:
            v[mode] = True
            r["yes"] = 1
        yield d
    for key, value in (("profiles", MARKER), (MARKER, "ok"), ("quote_1", "http_123456789"),
                       ("quote_2", "ok"), ("reads", True), ("quotes", 2), ("ranked", 3),
                       ("position", True), ("slots", "01"), ("state", "partial"),
                       ("reads", 0), ("profiles", "cached"), ("quote_1", "idle")):
        d = deepcopy(original)
        d["screens"][0]["health"][key] = value
        yield d
    for name in ("screens", "diagnostics"):
        for mode in ("swap", "duplicate", "missing"):
            d = deepcopy(original)
            rows = d[name]
            if mode == "swap":
                rows[0], rows[1] = rows[1], rows[0]
            elif mode == "duplicate":
                rows[1] = deepcopy(rows[0])
            else:
                rows.pop()
            yield d


def interruptions(original, cycles):
    accepted = contradictions = 0

    def sample():
        d, c = deepcopy(original), deepcopy(cycles)
        d["halt"] = dict(position=12, reason="time")
        c[-1]["rows"][0]["attempt"] = None
        return d, c

    def good(d, c, records, missing):
        nonlocal accepted
        need(validate(d, c) == dict(records=records, missing=missing))
        accepted += 1

    def bad(d, c):
        nonlocal contradictions
        rejected(d, c)
        contradictions += 1

    d, c = sample()
    d["screens"][-1]["health"].update(trending_pools="cached", new_pools="deferred", reads=3)
    good(d, c, 12, 0)
    d, c = sample()
    d["diagnostics"].pop()
    good(d, c, 11, 1)
    d["diagnostics"].pop(0)
    bad(d, c)
    for stop in ("unresolved_", "unresolved_review", "window_closed"):
        d, c = sample()
        c[-1].update(rows=None, screen_us=None, review_us=None)
        d["halt"]["reason"] = stop
        d["screens"].pop()
        d["diagnostics"].pop()
        good(d, c, 11, 0)
    d, c = sample()
    screen = d["screens"][-1]
    screen.update(interrupted_known_rows=c[-1]["rows"], actual_late_us=c[-1]["review_us"]+2_000_000_000)
    c[-1].update(rows=None, screen_us=None, review_us=None)
    good(d, c, 12, 0)
    d["diagnostics"].pop()
    good(d, c, 11, 1)
    del screen["actual_late_us"]
    bad(d, c)
    d, c = sample()
    d["diagnostics"][-1]["reason"] = "preflight_unknown"
    c[-1]["rows"][0]["preflight"] = None
    good(d, c, 12, 0)
    c[-1]["rows"][0]["preflight"] = False
    bad(d, c)
    for condition in ("repeat", "unknown"):
        d, c = sample()
        row = c[-1]["rows"][0]
        row.update(preflight=None, amount=500000)
        if condition == "repeat":
            row["coin"] = 1
        rec = d["diagnostics"][-1]
        rec.update(flags={}, reason=condition, target_8=400000, macro_observed=False)
        good(d, c, 12, 0)
        rec["reason"] = "repeat" if condition == "unknown" else "unknown"
        bad(d, c)
    d, c = sample()
    d["diagnostics"].pop()
    screen = d["screens"][-1]
    row = c[-1]["rows"][0]
    row.update(slot=2, preflight=None, amount=500000)
    c[-1].update(rows=None, screen_us=None, review_us=None)
    d["halt"]["reason"] = "unknown_original_rank"
    screen["health"].update(state="partial", ranked=2, selected=1, slots="2",
                            leads=2, priced=2, invalid=1)
    screen.update(unassigned_observations=[row], unresolved_slots=[1])
    good(d, c, 11, 0)
    for key, value in (("slot", 1), ("attempt", {}), ("started", True), (MARKER, 1)):
        badrow = deepcopy(d)
        badrow["screens"][-1]["unassigned_observations"][0][key] = value
        bad(badrow, c)
    screen["unresolved_slots"] = [2]
    bad(d, c)
    del screen["unresolved_slots"], screen["unassigned_observations"]
    screen["health"].update(selected=0, slots="", state="unknown")
    d["halt"]["reason"] = "unknown_screen"
    good(d, c, 11, 0)
    return dict(local_positive_controls=accepted, local_negative_controls=contradictions)


def check(audit, fixture):
    files, release = fixture()
    detail = json.loads(files["Detail.json"])
    cycles = json.loads(files["Observations.json"])["cycles"]
    need(validate(detail, cycles) == dict(records=12, missing=0))
    summary = interruptions(detail, cycles)
    if audit is not None:
        need(audit(files, release)["ok"] is True)
    direct = frames = 0
    for altered in alterations(detail):
        rejected(altered, cycles)
        direct += 1
        if audit is None:
            continue
        outcome = audit(dict(files, **{"Detail.json": encode(altered)}), release)
        need(outcome["ok"] is False and bool(outcome["errors"]) and MARKER not in json.dumps(outcome))
        frames += 1
    if audit is not None:
        key = b'"WHALE_TRACKER": false'
        raw = files["Detail.json"]
        need(key in raw)
        duplicate = raw.replace(key, key + b", " + key, 1)
        out = audit(dict(files, **{"Detail.json": duplicate}), release)
        need(out["ok"] is False and bool(out["errors"]))
        frames += 1
    # A different legal Boolean ballot with the same count is indistinguishable
    # from other legal ballots on anonymous data without independent vote evidence.
    for role in ("MIGRATION", "LIQUIDITY_WARDEN"):
        twin = deepcopy(detail)
        twin["diagnostics"][0]["votes"][role] = True
        twin["diagnostics"][0]["yes"] = 1
        need(validate(twin, cycles) == dict(records=12, missing=0))
    return dict(summary, direct_rejections=direct, frame_rejections=frames,
                structurally_valid_same_count_ballots=2)

