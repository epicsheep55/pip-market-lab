"""Run offline with Python 3.12 -B -I -S from the lab root."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys

HERE = Path(__file__).resolve().parent


def load(name):
    return run_path(str(HERE / name))


def check():
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12")
    owners = json.loads((HERE / "Owners.json").read_bytes())
    if ([v["id"] for v in owners] != ["routing", "barriers", "critic"]
            or any(not v["task"] or not (HERE / v["file"]).is_file() for v in owners)):
        raise AssertionError("incomplete owner record")
    projection = load("proposal.py")
    for dest, fn in (("proposal/core/pipeline.py", "staged"), ("pipeline.patch", "diff")):
        if projection[fn]().encode() != (HERE / dest).read_bytes():
            raise AssertionError("source or patch differs from projection")
    sources = {key: sha256((HERE / name).read_bytes()).hexdigest() for key, name in (
        ("pipeline", "proposal/core/pipeline.py"),
        ("patch", "pipeline.patch"),
        ("selector", "select_preview.py"),
        ("public_proof", "../opportunity/lead/reference_rate.py"),
        ("guarded_reader", "../robustness/v3/data/entry_quotes.py"),
        ("review", "../validation/recheck.py"))}
    sources["trial02"] = projection["PIN"]
    source = load("../opportunity/lead/projection.py")["patched"]()
    sources["screen"] = sha256(source.encode()).hexdigest()
    report = {"sources": sources, "scan": load("integration.py")["check"]()}
    for owner, files in (("barriers", ("parity", "transitions", "copies", "observed")),
                         ("critic", ("check", "guard", "drift", "before", "migration", "review"))):
        report[owner] = {test: load(f"{owner}/{test}.py")["check"]() for test in files}
    before = load("barriers/transitions.py")["baseline"]()
    failures = sum(len(before[key]["incorrect_acceptances"]) for key in ("initial", "queued"))
    if failures != 14:
        raise AssertionError("lost original transition failures")
    report["barriers"]["earlier_callback_failures"] = failures
    return report


if __name__ == "__main__":
    actual = check()
    if actual != json.loads((HERE / "Result.json").read_bytes()):
        raise AssertionError("recorded source or test outcome changed")
    print("PASS 32 offline scan scenarios and 10 independent suites. No external requests.")
