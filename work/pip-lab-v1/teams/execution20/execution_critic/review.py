"""Black-box execution checks. Uses only evaluate(case), no lead fixtures."""
import argparse
import collections
import copy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
sys.path[:0] = [str(HERE), str(TEAM)]

from cases import tests
from reconcile import evaluate


def digests():
    return {name: hashlib.sha256((TEAM / name).read_bytes()).hexdigest()
            for name in ("execution_critic/Frozen.md", "execution_critic/Contract.md",
                         "execution_critic/cases.py", "execution_critic/review.py",
                         "reconcile.py", "quantity/ledger.py", "cost_boundary/cash.py",
                         "quote_age/check.py")}


def review():
    inputs = digests()
    rows = {}
    for name, case, expected in tests():
        if name in rows:
            raise ValueError("duplicate probe ID")
        try:
            actual = evaluate(copy.deepcopy(case))
            observed = {key: actual.get(key, "[absent]") for key in expected}
            mismatch = [key for key, value in expected.items()
                        if value != observed[key] or type(observed[key]) is not type(value)]
            row = dict(expected=expected, observed=observed, mismatched=mismatch,
                       reason=actual.get("reason"))
        except Exception as exc:
            row = dict(expected=expected, error=type(exc).__name__, mismatched=["raised"])
        rows[name] = row
    if digests() != inputs:
        raise RuntimeError("Inputs changed during review")
    failures = [name for name, row in rows.items() if row["mismatched"]]
    grouped = collections.Counter(row["expected"]["status"] for row in rows.values())
    return dict(synthetic=True, python=sys.version.split()[0], inputs=inputs, tests=len(rows),
                passed=len(rows) - len(failures), expected_counts=grouped,
                failures=failures, results=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", type=int)
    parser.add_argument("--verify", type=int)
    args = parser.parse_args()
    report = review()
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.record is not None:
        with (HERE / f"Run-{args.record}.json").open("x", encoding="utf-8", newline="\n") as f:
            f.write(rendered)
    if args.verify is not None:
        previous = (HERE / f"Run-{args.verify}.json").read_text(encoding="utf-8")
        if previous != rendered:
            raise SystemExit("Current receipt differs from archived review")
    print(report["passed"], "of", report["tests"], "passed")
    print(dict(report["expected_counts"]))
    for name in report["failures"]:
        print(name, report["results"][name])
    sys.exit(int(bool(report["failures"])))
