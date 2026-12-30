"""Read-only comparison of the PIP-467 consumer to the fixed label oracle."""
import ast
from hashlib import sha256
from pathlib import Path
import re
import runpy


HERE = Path(__file__).resolve().parent
TEAM = HERE.parents[1]
ORACLE = HERE / "legacy_oracle.py"
FINGERPRINT = "ae1a3c922cdef65abc5613783d3e37f4b2654d68673f1fd271947f253fb92505"
if sha256(ORACLE.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != FINGERPRINT:
    raise ValueError("Legacy oracle changed")
O = runpy.run_path(str(ORACLE))


def monitor_stub(status):
    # Only the fixture shapes are in scope. Replace with the real validator for integration.
    m = status.get("quote_monitor")
    if (not isinstance(m, dict) or not {"complete", "requested", "skipped", "fresh_until"} <= m.keys()
            or m.get("cycle") != status.get("cycle") or m.get("at") != status.get("at")):
        return {}
    return m


def staged(validator=monitor_stub):
    src = (TEAM / "next/core/health.py").read_text(encoding="utf-8-sig")
    names = {"_integer", "_fresh", "_jupiter_marks", "_quote_state", "_timing", "_returned", "health"}
    functions = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in names]
    if {node.name for node in functions} != names or len(functions) != len(names):
        raise ValueError("Missing staged helper")
    env = O["FIXTURE"]["reader"]("\n\n".join(ast.get_source_segment(src, n) for n in functions))
    env.update(re=re, validated_monitor=validator)
    return env


def verify(env=None):
    env = staged() if env is None else env
    sample, now = O["sample"], O["NOW"]
    row = dict(at=now-2, cycle=8, source="live")
    checks = (
        ("mixed_source", sample(scans=[row, dict(row, source="mock")]), False),
        ("mixed_cycle", sample(scans=[row, dict(row, cycle=9)]), False),
        ("mixed_proof", sample(scans=[row, dict(row, quote_coverage=False)]), False),
        ("two_current", sample(scans=[row, dict(row, at=now-1)]), True),
        ("one_expired", sample(scans=[row, dict(row, at=now-61)]), False),
        ("mixed_null", sample(scans=[None, row]), False),
        ("future_status", sample(at=now+1), False),
        ("outage", sample(risk_outage=True), False),
        ("fault", sample(fault_streak=1), False),
        ("zero_cycle", sample(cycle=0, row={"cycle": 0}), False),
        ("boolean_cycle", sample(cycle=True, row={"cycle": True}), False),
        ("no_cycle", sample(cycle=None, row={"cycle": None}), False),
    )
    for name, state, expected in checks:
        answer = O["FIXTURE"]["report"](env, state)
        if answer["jupiter_recent_quotes"] is not expected:
            raise AssertionError((name, expected, answer["jupiter_recent_quotes"]))
    n = O["verify"](env)
    if n != 366:
        raise AssertionError(n)
    return {"oracle": n, "extra": len(checks)}


if __name__ == "__main__":
    print("Staged reader, synthetic monitor dependency", verify())
