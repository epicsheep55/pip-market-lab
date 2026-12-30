"""Replay the pinned quote monitor. Pass verify(source=...) to compare a staged copy."""
import ast
from hashlib import sha256
import math
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
TEAM = HERE.parents[1]
SOURCE = TEAM / "next/VerifiedMonitor.txt"
DIGEST = "d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b"
CASES = runpy.run_path(str(HERE.parent / "check_producer_cases.py"))
LEGACY = runpy.run_path(str(HERE / "check_legacy.py"))
O = LEGACY["O"]


def load_functions(source=SOURCE, *, expected_sha256=DIGEST):
    path = Path(source).resolve(strict=True)
    data = path.read_bytes()
    if not 0 < len(data) < 50_000:
        raise ValueError("Unexpected staged helper size")
    digest = sha256(data).hexdigest()
    if digest != expected_sha256 or (path == SOURCE.resolve() and digest != DIGEST):
        raise ValueError("Quote monitor fingerprint mismatch")
    names = {"_time", "summarize_quotes", "validated_monitor"}
    defs = [n for n in ast.parse(data).body if type(n) is ast.FunctionDef and n.name in names]
    if {n.name for n in defs} != names or len(defs) != 3:
        raise ValueError("Staged helper definitions changed")
    env = {"math": math, "QUOTE_TTL": O["FIXTURE"]["reader"]()["QUOTE_TTL"]}
    exec(compile(ast.Module(body=defs, type_ignores=[]), "<staged monitor functions>", "exec"), env)
    return env, digest


def status(case):
    rows = []
    for r in case["rows"]:
        row = dict(at=r["at"], cycle=case["cycle"], source="live",
                   quote_coverage=r["quote_coverage"], quote_status=r["quote_status"],
                   vetoes=["risk"] if r["risk_veto"] else [])
        if row["quote_coverage"]:
            row.update(quote_at=r["quote_at"], exit_quote_at=r["exit_quote_at"])
        rows.append(row)
    return O["FIXTURE"]["status"](rows, at=case["at"], cycle=case["cycle"])


def replay(producer, reader):
    results = []
    for case in CASES["cases"]():
        sample = status(case)
        monitor = producer["summarize_quotes"](sample)
        sample["quote_monitor"] = monitor
        validated = producer["validated_monitor"](sample)
        output = O["FIXTURE"]["report"](reader, sample)
        exact = (monitor == validated == case["expected"]
                 and all(type(v) is type(case["expected"][k]) for k, v in monitor.items()))
        flag = output["jupiter_recent_quotes"]
        results.append((case["id"], exact, flag is case["fresh_at_publication"],
                        output["jupiter_quote_state"]))
    return results


def verify(source=SOURCE, *, expected_sha256=DIGEST):
    producer, digest = load_functions(source, expected_sha256=expected_sha256)
    reader = LEGACY["staged"](producer["validated_monitor"])
    rows = replay(producer, reader)
    errors = [r for r in rows if r[1:3] != (True, True)]
    if errors or len(rows) != 18:
        raise AssertionError(errors)
    return dict(hash=digest, cases=len(rows), states=[r[3] for r in rows])


if __name__ == "__main__":
    print(verify())
