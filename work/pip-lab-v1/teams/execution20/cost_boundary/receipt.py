"""Run offline tests and compare their deterministic synthetic cash receipt."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_cash import CashTests, cases, reconcile


def build():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CashTests)
    tests = [case._testMethodName for case in suite]
    results = unittest.TestResult()
    suite.run(results)
    if not results.wasSuccessful() or results.skipped or results.testsRun != len(tests):
        raise RuntimeError((results.errors, results.failures, results.skipped))
    fields = ("opening", "deposit", "rent_locked", "rent_returned", "entry", "exits")
    evidence = {}
    for label, args in cases().items():
        evidence[label] = {"input": dict(zip(fields, args, strict=True)),
                           "output": reconcile(*args)}
    return {
        "run": "PIP-162 / cost_boundary / 2026-12-28 UTC",
        "scope": "Synthetic single-lot cash arithmetic only",
        "money_unit": "USD 0.000000001",
        "tests_passed": results.testsRun,
        "tests": tests,
        "sha256": {name: sha256((HERE / name).read_bytes()).hexdigest()
                   for name in ("Plan.md", "cash.py", "test_cash.py", "receipt.py")},
        "cases": evidence,
    }


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--record"]):
        raise SystemExit("Expected no arguments or --record for a new receipt.")
    receipt = HERE / "Receipt.json"
    report = build()
    data = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if sys.argv[1:]:
        with receipt.open("x", encoding="utf-8", newline="\n") as output:
            output.write(data)
    if receipt.read_bytes() != data.encode("utf-8"):
        raise SystemExit("Receipt differs. Retain the original and investigate.")
    print(f"Matched {len(report['cases'])} synthetic rows and {report['tests_passed']} tests.")
