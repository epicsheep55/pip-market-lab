"""Synthetic disproof tests and one real archival negative control. Python 3.12."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
guard = runpy.run_path(str(HERE / "guard.py"))
digest = guard["digest"]
inspect = guard["inspect_revision"]


def seal(history, plan, register):
    """Fixture builder only. Real pins must be independently retained."""
    plan["replaces"] = digest(history)
    register["plan"] = digest(plan)
    return {"history": digest(history), "plan": digest(plan), "register": digest(register)}


def fixture():
    history = [
        dict(run="original", rule=digest({"hours": 12}), status="failed",
             known_through=1000, events=["sold1"]),
        dict(run="revision1", rule=digest({"hours": 18}), status="failed",
             known_through=2000, events=["sold2"]),
    ]
    plan = dict(run="revision2", rule=digest({"hours": 24}),
                change="Replace 18 hours with 24 hours", author="analyst",
                frozen=2100, windows=[[2200, 3200], [3500, 4500]])
    register = dict(reviewer="critic", recorded=4600, rows=[])
    for start, _ in plan["windows"]:
        for i in range(100):
            time = start + i * 10
            register["rows"].append(dict(event=f"lot{time}", inputs_known=time-1,
                                         decision=time, settled=time+8, net_micro_usd=-1))
    return history, plan, register, seal(history, plan, register)


def synthetic():
    cases = [
        ("erase_original", "history_changed", lambda h,p,r: h.pop(0)),
        ("overwrite_failure", "history_changed", lambda h,p,r: h[1].update(status="held")),
        ("rewrite_rule", "plan_changed", lambda h,p,r: p.update(rule=digest("new"))),
        ("move_window", "plan_changed", lambda h,p,r: p["windows"][1].append(4900)),
        ("omit_loss", "register_changed", lambda h,p,r: r["rows"].pop(8)),
        ("edit_loss", "register_changed", lambda h,p,r: r["rows"][0].update(net_micro_usd=9)),
        ("old_run", "run_identity", lambda h,p,r: p.update(run=h[0]["run"])),
        ("relabel_rule", "rule_identity", lambda h,p,r: p.update(rule=h[0]["rule"])),
        ("no_change", "missing_change", lambda h,p,r: p.update(change=" ")),
        ("self_review", "reviewer", lambda h,p,r: r.update(reviewer=p["author"])),
        ("promotion_field", "schema", lambda h,p,r: r.update(promote=True)),
        ("freeze_tie", "freeze_after_exposure", lambda h,p,r: p.update(frozen=2000)),
        ("late_exposure", "freeze_after_exposure", lambda h,p,r: h[1].update(known_through=2210)),
        ("touching", "window_order", lambda h,p,r: p.update(windows=[[2200,3200],[3200,4500]])),
        ("overlap", "window_order", lambda h,p,r: p.update(windows=[[2200,3600],[3500,4500]])),
        ("early_review", "partial_window", lambda h,p,r: r.update(recorded=4499)),
        ("reuse_original", "reused_event", lambda h,p,r: r["rows"][9].update(event="sold1")),
        ("reuse_revision", "reused_event", lambda h,p,r: r["rows"][9].update(event="sold2")),
        ("duplicate_across_windows", "reused_event", lambda h,p,r: r["rows"][101].update(event="lot2200")),
        ("duplicate_clock", "old_or_overlapping", lambda h,p,r: r["rows"][1].update(decision=2200)),
        ("renamed_at_freeze", "old_or_overlapping", lambda h,p,r: r["rows"][0].update(decision=2100)),
        ("renamed_old_row", "old_or_overlapping", lambda h,p,r: r["rows"][0].update(decision=950)),
        ("inputs_tie", "unavailable_inputs", lambda h,p,r: r["rows"][0].update(inputs_known=2200)),
        ("future_inputs", "unavailable_inputs", lambda h,p,r: r["rows"][0].update(inputs_known=2300)),
        ("exit_tie", "unresolved_sale", lambda h,p,r: r["rows"][0].update(settled=2200)),
        ("no_exit", "unresolved_sale", lambda h,p,r: r["rows"][50].update(settled=None)),
        ("missing_net", "unresolved_sale", lambda h,p,r: r["rows"][99].update(net_micro_usd=None)),
        ("boolean_net", "unresolved_sale", lambda h,p,r: r["rows"][99].update(net_micro_usd=True)),
        ("cross_period", "outside_window", lambda h,p,r: r["rows"][99].update(settled=3500)),
        ("insufficient_first", "thin_sample", lambda h,p,r: r["rows"].pop(0)),
        ("insufficient_second", "thin_sample", lambda h,p,r: r["rows"].pop()),
    ]
    held = {}
    for name, reason, alter in cases:
        history, plan, register, pins = fixture()
        alter(history, plan, register)
        if not reason.endswith("_changed"):
            pins = seal(history, plan, register)
        result = inspect(history, plan, register, pins)
        if result != {"state": "hold", "reason": reason, "promotion": False}:
            raise RuntimeError((name, result))
        held[name] = reason
    controls = {}
    for sign in (-1, 0, 1):
        history, plan, register, _ = fixture()
        for row in register["rows"]:
            row["net_micro_usd"] = sign
        result = inspect(history, plan, register, seal(history, plan, register))
        if result != {"state": "chronology_only", "sales": [100, 100], "promotion": False}:
            raise RuntimeError(result)
        controls[str(sign)] = result
    return {"controls_by_net_micro_usd_per_sale": controls, "held": held, "held_count": len(held)}


def archive():
    source = HERE.parents[1] / "bee_diagnostics" / "Times.json"
    raw = source.read_bytes()
    expected = "0f8561089cdcd5f9b6b2181459c6449fb9e8dd1a3bf9f0b1a0d1c13b5a5c5ff8"
    if sha256(raw).hexdigest() != expected:
        raise ValueError("changed timestamp source")
    records = json.loads(raw)
    freeze = datetime(2026, 12, 28, tzinfo=UTC)
    summary = {"times_sha256": expected, "hypothetical_freeze_utc": freeze.isoformat()}
    for group in ("majors", "solana", "all"):
        rows = [t for k, ts in records.items() if group == "all" or k.startswith(group + "/") for t in ts]
        if not all(map(guard["timestamp"], rows)):
            raise ValueError("invalid timestamp")
        fresh = sum(guard["eligible_time"](t, int(freeze.timestamp())) for t in rows)
        if fresh:
            raise ValueError("archived observations incorrectly admitted")
        summary[group] = dict(decisions=len(rows), distinct_seconds=len(set(rows)),
                              latest_utc=datetime.fromtimestamp(max(rows), UTC).isoformat(),
                              later_decisions=fresh)
    return summary


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("requires Python 3.12")
    files = {name: sha256((HERE / name).read_bytes()).hexdigest()
             for name in ("Plan.md", "guard.py", "verify.py")}
    if files["Plan.md"] != "bec437284c00eb7ea3c84a2067992f2cf2e0c84bd121b060ba93974b96b5a964":
        raise ValueError("plan changed")
    report = {"sha256": files, "archival_negative_control": archive(), "synthetic": synthetic()}
    rendered = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("ascii")
    target = HERE / "Checks.json"
    if not target.exists():
        with target.open("xb") as out:
            out.write(rendered)
    if target.read_bytes() != rendered:
        raise ValueError("preserve existing checks and version any change")
    print(rendered.decode("ascii"))
