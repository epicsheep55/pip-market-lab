"""Challenge the synthetic assignment comparison against the original issue swap.

Agreement alone cannot establish independent preparation or completeness. Verify
the assignment and price scale against originals, and check the expected listing
set separately. These are fictional assertions with no new market observations.
"""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys

if sys.version_info[:2] != (3, 12) or not (sys.flags.isolated and sys.flags.no_site
                                         and sys.dont_write_bytecode and __debug__):
    raise SystemExit("Run Python 3.12 with -B -I -S")

# Fixed independently of the checker, actual rows and native report. Classes are fictional.
reference = [
    ("US", "XNAS", "AAPL", "sec:cik:0000320193", "2026-12-31", "BBG0TST00013", "common", "USD", "major"),
    ("US", "XNAS", "AAPL", "sec:cik:0000320193", "2027-01-04", "BBG0TST00013", "common", "USD", "major"),
    ("US", "XNAS", "TSEM", "sec:cik:0000928876", "2026-12-31", "BBG0TST00022", "ordinary", "USD", "major"),
    ("US", "XNAS", "TSEM", "sec:cik:0000928876", "2027-01-04", "BBG0TST00022", "ordinary", "USD", "major"),
]
israel = [
    ("IL", "XTAE", "TSEM", "BBG000N5LQS1", "2026-12-31", "BBG000N5LQS1", "ordinary", "ILS", "agorot"),
    ("IL", "XTAE", "TSEM", "BBG000N5LQS1", "2027-01-01", "BBG000N5LQS1", "ordinary", "ILS", "agorot"),
]
here = Path(__file__).resolve()
base = here.parents[3] / "desks33" / "follow"
fixture = run_path(str(base / "critic" / "check.py"))
sample, packet = fixture["sample"], fixture["packet"]
native = run_path(str(base / "follow.py"))["_follow"]
path = here.parents[1] / "us" / "reference.py"
matches = run_path(str(path))["matches"]


def rows(*pairs):
    return [(p["country"], p["venue"], p["symbol"], p["instrument_id"], p[prefix+"asof"],
             r[prefix+"issue_id"], "common" if p["symbol"] == "AAPL" else "ordinary",
             p["currency"], p["unit"]) for p, r in pairs for prefix in ("prior_", "")]


def swap(pair, other):
    new = other[1]["issue_id"]
    return pair[0], pair[1] | dict(issue_id=new, prior_issue_id=new)


def replace(row, column, value):
    return row[:column] + (value,) + row[column+1:]


a, b = sample("AAPL", "US", 1), sample("TSEM", "US", 2)
wrong = swap(a, b), swap(b, a)
original = native(*packet(a, b), "2027-01-04T21:00:05Z", synthetic=True)
altered = native(*packet(*wrong), "2027-01-04T21:00:05Z", synthetic=True)
assert original == altered and original["status"] == "reviewed" and original["synthetic"]
assert original["summary"]["observed"] == 2 and original["independently_verified"] is False
actual, switched = rows(a, b), rows(*wrong)
local = rows(sample("TSEM", "IL", 3, "1025", "1000", "agorot"))
assert actual == reference and switched != reference and local == israel
assert matches(actual[::-1], reference) is True
assert matches(actual + local, israel + reference[::-1]) is True
assert matches(switched, reference) is False
assert matches(actual, reference) is True
assert matches(actual, actual) is False

# Mutate each field on each day, challenge each side separately.
cases = []
for i, row in enumerate(actual):
    for col, value in enumerate(("IL", "XTAE", "GOOG", "sec:cik:0001652044", "2027-01-01",
                                 "BBG0TST00031", "other", "ILS", "agorot")):
        cases.append(actual[:i] + [replace(row, col, value)] + actual[i+1:])
cases.extend([[], actual[:-1], actual[:2], actual + actual[:1], actual + local,
              actual + [replace(actual[0], 4, "2027-01-05")], switched])
for case in cases:
    assert matches(case, reference) is False and matches(actual, case) is False, case

collision = [replace(r, 5, "BBG0TST00013") for r in actual]
interrupted = [switched[0], actual[1], switched[2], actual[3]]
invalid = [collision, interrupted, actual[:-1], actual + actual[:1], [],
           [actual[0], actual[0], *actual[2:]], [actual[0], actual[2]],
           [replace(r, 6, "ordinary") for r in actual],
           [replace(r, 1, "XTAE") for r in actual],
           [replace(r, 4, "2027-01-01") if r[4] == "2027-01-04" else r for r in actual],
           [replace(local[0], 8, "major"), local[1]],
           [replace(r, 7, "USD") for r in local]]
for case in invalid:
    assert matches(case, case[::-1]) is False, case

# Agreement can still hide an incorrect assignment, incorrect scale or missing coverage.
false_reference = [replace(r, 5, "BBG0TST00022" if r[2] == "AAPL" else "BBG0TST00013")
                   for r in reference]
assert matches(switched, false_reference) is True
wrong_scale = rows(sample("TSEM", "IL", 3, "1025", "1000", "major"))
assert matches(wrong_scale, israel) is False
assert matches(wrong_scale, [replace(r, 8, "major") for r in israel]) is True
assert matches(actual[:2], reference[:2]) is True
print(json.dumps(dict(reference_sha256=sha256(path.read_bytes()).hexdigest(),
                      native_swap_reviewed=True, separate_reference_detects_swap=True,
                      unilateral_mismatches=2*len(cases), bilateral_invalid_sets=len(invalid),
                      shared_errors_accepted=["assignment", "scale", "omission"], real_observations=0)))
