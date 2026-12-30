"""Standalone synthetic checks. With no arguments verify the frozen receipt."""

from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys


HERE = Path(__file__).resolve().parent
assess = run_path(str(HERE / "check.py"))["assess"]
BASE = dict(observed_ms=1000, received_ms=1100, decision_ms=3000, checked_ms=3500,
            max_age_ms=3000, requested=1000, quoted=1000, expected=620000000, current=620000000)


def verify(record, status, age=None):
    before = repr(record)
    result = assess(record)
    if (repr(record) != before or not isinstance(result, dict)
            or set(result) != {"status", "reason", "age_ms"}
            or not isinstance(result["reason"], str) or not result["reason"].strip()
            or result["status"] != status or type(result["age_ms"]) is not type(age)
            or result["age_ms"] != age):
        raise AssertionError((record, status, age, result))
    return result


def clocks():
    # Build the ordered population independently from nonnegative elapsed gaps.
    ordered = {}
    for t, a, b, c in product(range(5), repeat=4):
        if t + a + b + c < 5:
            ordered[(t, t + a, t + a + b, t + a + b + c)] = a + b + c
    counts = Counter()
    for t, r, d, f, limit in product(range(5), repeat=5):
        span = ordered.get((t, r, d, f))
        expected = "invalid" if span is None else "ok" if span in range(limit + 1) else "stale"
        sample = dict(BASE, observed_ms=t, received_ms=r, decision_ms=d, checked_ms=f, max_age_ms=limit)
        counts[verify(sample, expected, span)["status"]] += 1
    if counts != {"ok": 182, "stale": 168, "invalid": 2775}:
        raise AssertionError(counts)
    return dict(counts)


def bad_fields():
    counts = Counter()
    for field in BASE:
        missing = BASE.copy()
        del missing[field]
        for case in (missing, {**BASE, field: None}):
            counts[verify(case, "incomplete")["status"]] += 1
        for value in (True, False, -1, str(BASE[field]), float(BASE[field]), [], {}):
            counts[verify({**BASE, field: value}, "invalid")["status"]] += 1
    for field in ("requested", "quoted", "expected", "current"):
        counts[verify({**BASE, field: 0}, "invalid")["status"]] += 1
    for case in (None, [], 10, dict(BASE, votes="10/12"), dict(BASE, fill=True)):
        counts[verify(case, "invalid")["status"]] += 1
    return dict(counts)


def examples():
    cases = [
        ("original", {}, "ok", 2500),
        ("exact_cutoff", {"checked_ms": 4000}, "ok", 3000),
        ("expired_after_decision", {"checked_ms": 4001}, "stale", 3001),
        ("no_receipt", {"received_ms": None}, "incomplete", None),
        ("future_receipt", {"received_ms": 3001}, "invalid", None),
        ("short_by_one", {"quoted": 999}, "size_changed", 2500),
        ("extra_one", {"quoted": 1001}, "size_changed", 2500),
        ("one_lower", {"current": 619999999}, "price_changed", 2500),
        ("one_higher", {"current": 620000001}, "price_changed", 2500),
        ("expired_and_changed", {"checked_ms": 4001, "current": 630000000}, "stale", 3001),
        ("incomparable", {"checked_ms": 4001, "quoted": 900, "current": 558000000}, "stale", 3001),
    ]
    out = {name: {"changes": changes, **verify({**BASE, **changes}, status, age)}
           for name, changes, status, age in cases}
    if ("Total changed" not in out["expired_and_changed"]["reason"]
            or "quantity" not in out["incomparable"]["reason"]
            or "Total changed" in out["incomparable"]["reason"]):
        raise AssertionError("Lost the secondary fault or compared different sizes.")
    return out


def main():
    receipt = {
        "scope": "PIP-162 synthetic quote tests only",
        "base": BASE,
        "clock_cases": clocks(),
        "field_cases": bad_fields(),
        "examples": examples(),
        "sha256": {f: sha256((HERE / f).read_bytes()).hexdigest()
                   for f in ("Plan.md", "check.py", "test.py")},
    }
    target = HERE / "Synthetic.json"
    if sys.argv[1:] == ["--freeze"]:
        with target.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    elif sys.argv[1:]:
        raise SystemExit("Run without arguments to verify Synthetic.json.")
    if json.loads(target.read_text(encoding="utf-8")) != receipt:
        raise AssertionError("Recomputed results differ from the retained evidence.")
    print("Verified", sum(receipt["clock_cases"].values()), "clock cases,",
          sum(receipt["field_cases"].values()), "field cases and",
          len(receipt["examples"]), "examples. All synthetic.")


if __name__ == "__main__":
    main()
