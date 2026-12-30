"""Seal first, then calculate without reading the other implementation."""
import csv
import io
import itertools
import json
import platform
import sys
import unittest
from datetime import UTC, datetime

import archive
import examples
from archive import HERE, LAB, START, END, H, N, ensure, fingerprint
from calculate import Event, MONTHS, WINDOWS, YEAR, SIXTEEN, Signals, Replay, passive
from measures import challenge, window, utc_month

PIN = HERE / "Seal.json"
DOCS = {
    HERE.parent / "Plan.md": "6ce99d9acf972c4ce87e9049e786381670d0f14dfecb70eb291250254326e7d7",
    HERE.parent / "Exchange.md": "1a5b6213bb070373fab1f04b5e4204d31a952e24dd179683e8eb4719de238b17",
    LAB / "teams/income_retest/Plan.md": "105a1e72ed60183adc8b3a4c474239b4d43d8e3d9e2737e75692d9574e46808b",
}


def save(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, sort_keys=True, default=str)
        f.write("\n")


def evidence():
    pairs = {**archive.pinned_input(), **DOCS}
    for p, expected in pairs.items():
        ensure(fingerprint(p) == expected, p.name)
    for filename in ("archive.py", "calculate.py", "examples.py", "measures.py", "replicate.py",
                     "before_seal/examples.txt", "before_seal/test-failure.txt"):
        path = HERE / filename
        pairs[path] = fingerprint(path)
    return {path.relative_to(LAB).as_posix(): h for path, h in pairs.items()}


def run_tests():
    tests = unittest.defaultTestLoader.loadTestsFromModule(examples)
    names = [test.id() for suite in tests for test in suite]
    result = unittest.TextTestRunner(verbosity=1).run(tests)
    ensure(result.wasSuccessful() and len(names) == result.testsRun, "synthetic examples")
    return names


def seal():
    save(PIN, dict(utc=datetime.now(UTC).isoformat(), scope="PIP-220 independent reconstruction",
                   python=platform.python_version(), files=evidence(), passed=run_tests(),
                   note="Before scoring, corrected a synthetic expected zero to 0.010. "
                        "The separate two-dollar turnover case verifies no sale. Calculation unchanged."))
    print("Seal.json", fingerprint(PIN))


def execute(verify):
    sealed = json.loads(PIN.read_bytes())
    ensure(sealed["files"] == evidence() and sealed["passed"] == run_tests(), "preflight")
    bars, coverage, constraints = archive.read()
    selector = Signals(bars)
    table = io.StringIO(newline="")
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(("slots", "bp", "rule") + Event._fields)
    measures = {}
    keys = set()
    for slots, bp, method in itertools.product((1,3), (10,40), ("patient","immediate")):
        name = f"{slots}-{bp}-{method}"
        result = Replay(bars, constraints, selector, slots, bp, method).replay()
        ensure(sum(result.reviews.values()) == (END-START)//(H*6), "review accounting")
        holds = [passive(bars, constraints, slots, bp, method, t) for t in (YEAR, SIXTEEN, END)]
        for e in result.events + holds:
            key = (slots,bp,method) + e[:4]
            ensure(key not in keys, "duplicate event")
            keys.add(key)
            writer.writerow((slots, bp, method, *e))
        intervals = {k: window(result, *v) for k,v in WINDOWS.items()}
        months = {utc_month(a): window(result, a, b) for a,b in zip((START,)+MONTHS, MONTHS)}
        ensure(sum(row["net"] for row in months.values()) == result.gain, "month accounting")
        omissions = {k: challenge(result, t) for k,t in (("year", YEAR), ("all16", SIXTEEN))}
        measures[name] = dict(reviews=dict(result.reviews), intervals=intervals, monthly=months,
                              passive=[e._asdict() for e in holds], omissions=omissions)
        print(name, *(row["net"] for row in intervals.values()), flush=True)
    out = dict(check_events=len(keys), seal=fingerprint(PIN), hours=coverage, paths=measures)
    path = HERE / "Check.csv"
    scoring = HERE / "Independent.json"
    if verify:
        ensure(table.getvalue().encode() == path.read_bytes(), "CSV changed")
        ensure(json.loads(scoring.read_bytes()) == json.loads(json.dumps(out, default=str)),
               "independent output changed")
    else:
        save(scoring, out)
        with path.open("xb") as f:
            f.write(table.getvalue().encode())
        save(HERE / "Receipt.json", dict(utc=datetime.now(UTC).isoformat(), events=len(keys),
            sha256={p.name: fingerprint(p) for p in (PIN, path, scoring)}))
    print(len(keys), fingerprint(path), fingerprint(scoring))


if __name__ == "__main__":
    ensure(len(sys.argv) == 2 and sys.argv[1] in ("seal","score","verify"), "seal | score | verify")
    if sys.argv[1] == "seal":
        seal()
    else:
        execute(sys.argv[1] == "verify")
