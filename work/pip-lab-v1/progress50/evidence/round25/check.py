"""Single offline verification entry point. No arguments, remote sources or live effects."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import engine


# IDs correspond to the ten existing Evidence roles.
ROLES = [
    ("evidence50", "engine.py", "test_contract.py", "Bind reviewed evidence to the six steps, test transitions and withdraw failed qualification."),
    ("calculator", "calculator/chronology.py", "calculator/test_chronology.py", "Check event order and exact timed or stop exits."),
    ("controls", "controls/identity.py", "controls/test_identity.py", "Reject repeat identifiers and reused evidence across runs."),
    ("fees", "fees/proof.py", "fees/test_proof.py", "Check cost coverage and independent review links."),
    ("months", "months/calendar_report.py", "months/test_calendar_report.py", "Measure elapsed time and count outcomes by complete and partial UTC month."),
    ("outliers", "outliers/marks.py", "outliers/test_marks.py", "Bind each checkpoint to the observations through its final sale."),
    ("progress_bars", "progress_bars/gates.py", "progress_bars/test_gates.py", "Apply prerequisites and report unmet checks without automatic approval."),
    ("regimes", "regimes/versions.py", "regimes/test_versions.py", "Bind rule terms to a new series and preserve previous records."),
    ("status", "status/ledger.py", "status/test_ledger.py", "Carry the paper cash balance and preserve missed attempts and unresolved debits."),
    ("critic", "critic/check.py", "critic/test_contract.py", "Independently challenge altered evidence, duplicate sales, missing reviews and claimed authority."),
]


def test(owner, path):
    original = sys.path.copy()
    stream = io.StringIO()
    try:
        sys.path.insert(0, str(path.parent))
        spec = importlib.util.spec_from_file_location("check_" + owner, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        suite = unittest.defaultTestLoader.loadTestsFromModule(module)
        runner = unittest.TextTestRunner(stream=stream, verbosity=1)
        run = runner.run(suite)
        if not run.wasSuccessful() or run.skipped or run.testsRun == 0:
            raise ValueError(f"{owner} did not pass all checks. " + stream.getvalue())
        return run.testsRun
    finally:
        sys.path[:] = original


def write(name, value):
    path = HERE / name
    raw = (json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    if not path.exists() or path.read_bytes() != raw:
        tmp = path.with_suffix(".pending")
        tmp.write_bytes(raw)
        tmp.replace(path)
    if json.loads(path.read_bytes()) != value:
        raise ValueError("Output failed readback")
    print(name, hashlib.sha256(raw).hexdigest())


def main():
    if sys.version_info[:2] != (3, 12) or not __debug__ or len(sys.argv) != 1:
        raise SystemExit("Use Python 3.12 with -B -I -S and no arguments.")
    before = engine.status()
    totals, people = {}, []
    roster = json.loads((HERE.parent / "Team.json").read_text(encoding="utf-8-sig"))
    if {r["id"] for r in roster} != {r[0] for r in ROLES} or len(roster) != len(ROLES):
        raise ValueError("Expected existing Evidence team")
    for owner, code, tests, contribution in ROLES:
        if not (HERE / code).is_file():
            raise ValueError("Missing contribution")
        totals[owner] = test(owner, HERE / tests)
        people.append(dict(id=owner, team="evidence", contribution=contribution,
                           file=code, check=tests))
    final = engine.status()
    if before != final or final["synthetic"] or final["live_authority"]:
        raise ValueError("Public record changed during testing")
    tests = dict(methods=sum(totals.values()), passed=sum(totals.values()), failed=0, by_id=totals,
                 scope="Offline contract and adversarial tests. No trade credit.",
                 sources={p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(HERE.rglob("*.py"))})
    write("Contributions.json", people)
    write("Tests.json", tests)
    write("Status.json", final)
    print(sum(totals.values()), "passed. Market checks", final["steps"][0]["gone"],
          "of 4. Documented fresh trades", final["verified_trades"], "of 100.")


if __name__ == "__main__":
    main()
