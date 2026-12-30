"""PIP-465. Read-only comparison of pre-monitor, initial, and amended pipeline paths."""
import ast
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys
import unittest


HERE = Path(__file__).resolve().parent
FILES = ("Before.txt", "InitialStage.txt", "InitialMonitor.txt", "harness.py", "verify.py",
         "Review.md", "Handoffs.md", "Owners.json", "barriers/scenarios.py", "barriers/sequence.py",
         "barriers/labels.py", "barriers/labels_v3.py", "critic/audit.py", "critic/check.py",
         "critic/delta.py", "critic/bypass.py", "critic/Initial.txt", "critic/Challenge.md",
         "tests/test_routing_monitor.py")
COUNTS = ("skipped", "requested", "failed", "complete")


def read(name):
    path = HERE / name
    assert path == path.resolve() and path.is_relative_to(HERE) and 0 < path.stat().st_size < 120_000
    return path.read_bytes()


def module(name):
    assert name in FILES and name.endswith(".py")
    return run_path(str(HERE / name))


def authorizations(before, active):
    suite = module("tests/test_routing_monitor.py")
    report = unittest.TestResult()
    unittest.defaultTestLoader.loadTestsFromTestCase(suite["RoutingMonitor"]).run(report)
    assert report.testsRun == 2 and report.wasSuccessful(), (report.errors, report.failures)
    original, amended = (suite["bindings"](ast.parse(data)) for data in (before, active))
    n = 0
    for flags in product((False, True), repeat=8):
        armed, authorized, funded, pending, reference, original_roster, preview, bridge = flags
        for positions in ([], [0], [0, 1, 2]):
            kwargs = dict(armed=armed, authorized=authorized, funded=funded, pending=pending,
                          positions=positions, reference_only=reference,
                          entry_strategy="original" if original_roster else "market",
                          preview=preview, bridge=bridge)
            a, b = (suite["route_case"](env, "complete", **kwargs) for env in (original, amended))
            assert a == b and len(a[1]) <= 1
            if len(positions) == 3:
                assert a[1] == []
            elif armed and authorized and funded and not (reference or pending or positions):
                expected = ({"preview": True, "usdc": 1.} if not original_roster and preview
                            else {"narrow_bridge": True} if bridge else {})
                assert a[1] == [expected]
            else:
                assert a[1] == [{}]
            n += 1
    return {"standalone_tests": report.testsRun, "route_option_comparisons": n, "differences": 0}


def outcome():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Requires Python 3.12 with assertions enabled")
    h = module("harness.py")
    old, first = h["before"](), read("InitialStage.txt")
    assert sha256(first).hexdigest() == "d213831733c0393846f83dad19eadb7807c092c858ba73bba27960786213cdf5"
    latest, digest = h["stage"]()
    monitor = h["STAGE"].with_name("quote_monitor.py").read_bytes()
    scenarios = module("barriers/scenarios.py")
    audit = module("critic/audit.py")["audit"]
    sequence = module("barriers/sequence.py")["check"]
    aggregate = scenarios["check"]()
    witnesses = {}
    rows_by_version = {}
    sequential = {}
    observed = {}
    plan = scenarios["cases"]()
    plan += [
        dict(name="planner_and_reader", kinds=["planner_exception", "reader_exception", "complete"],
             skipped=1, requested=2, failed=1, complete=1, votes=3),
        dict(name="injected", kinds=["chart", "injected"], skipped=1, requested=1, failed=0, complete=1, votes=2),
        dict(name="injected_reverse", kinds=["injected", "chart"], skipped=1, requested=1, failed=0, complete=1, votes=2),
    ]
    for version, source, helper in (("before", old, b""), ("initial", first, read("InitialMonitor.txt")),
                                    ("amended", latest, monitor)):
        def run(kinds):
            return h["run_series"](source, kinds, helper)
        sequential[version] = sequence(run)
        assert sequential[version]["monitor"] is (version != "before")
        for case in plan:
            name = case["name"]
            item = run([case["kinds"]])[0]
            m, rows = item["monitor"], item["rows"]
            assert item["cycle"] == 17664 and len(rows) == case["votes"]
            assert sum(r["calls"] for r in rows) == case["requested"]
            assert sum(r["votes"] for r in rows) == case["votes"]
            assert item["inspected"] == case["complete"]
            stable = [{k: v for k, v in row.items() if k != "status"} for row in rows]
            assert rows_by_version.setdefault(name, stable) == stable
            if name == "baseline_17664":
                assert item["roster"] == "original" and item["reference_only"] and item["risk_outage"]
                assert item["sources"]["Jupiter"] == "5/5 USD marks"
                assert item["sources"]["RugCheck"] == "0/3 reports" and item["connect_timeouts"] == 3
                assert item["observed_labels"] == ["Quote skipped after a failed safety check"] * 3
            if version == "before":
                assert m is None
            elif version == "initial" and name in ("no_client", "planner_and_reader"):
                assert m["requested"] == case["requested"] + 1
                witnesses[name] = dict(reader_calls=case["requested"], initial_count=m["requested"],
                                       initial_labels=item["status_labels"])
            else:
                assert m and all(m[key] == case[key] for key in COUNTS), (version, name, m)
            if version == "amended":
                checked = audit(rows, m, item["cycle"])
                assert checked["requested"] == m["requested"]
                observed[name] = {key: m[key] for key in (*COUNTS, "fresh_until")}
                if name in witnesses:
                    witnesses[name].update(amended_count=m["requested"], amended_labels=item["status_labels"])
    assert set(witnesses) == {"planner_and_reader", "no_client"}
    assert all(s["votes"] == 23 and s["cycles"] == 13 for s in sequential.values())
    assert sequential["amended"]["zero_deadlines_checked"] == 7
    return {
        "id": "PIP-465", "aggregate_baseline_only": scenarios["BASELINE"],
        "matrix": aggregate, "amended": observed, "first_failures": witnesses, "sequences": sequential,
        "authorization_gates": authorizations(old, latest), "pipeline_sha256": digest,
        "monitor_sha256": sha256(monitor).hexdigest(), "label_tests": module("barriers/labels_v3.py")["check"](),
        "counter_controls": module("critic/check.py")["check"](),
        "status_boundary": module("critic/delta.py")["check"](), "bypass": module("critic/bypass.py")["check"](),
        "fresh_sales": 0, "provider_requests": 0, "real_votes": 0, "live_changes": False,
    }


def result():
    files = {name: sha256(read(name)).hexdigest() for name in FILES}
    owners = json.loads(read("Owners.json"))
    assert len(owners) == len({row["file"] for row in owners}) == 3
    assert {row["id"] for row in owners} == {"routing", "barriers", "critic"}
    assert all(row["file"] in FILES and row["task"] for row in owners)
    return outcome() | {"proofs": files}


if __name__ == "__main__":
    assert read("Result.json") == (json.dumps(result(), sort_keys=True, indent=2) + "\n").encode()
    print("PIP-465 staged replay verified. 18 scenarios, 13 successive cycles and 768 routing comparisons.")
