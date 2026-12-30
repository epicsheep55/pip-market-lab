"""Read only four frozen reports, with no strategy execution."""
import csv
from hashlib import file_digest
from itertools import combinations
import json
from pathlib import Path


root = Path(__file__).resolve().parents[3]
screen = json.loads((root / "Screen.json").read_text(encoding="utf-8-sig"))
for filename, key in (("Accounts.csv", "accounts"), ("Sales.csv", "trades")):
    with (root / filename).open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == screen[key]


def rows(filename):
    with (root / filename).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def filtered(filename):
    return (r for r in rows(filename) if r["span"] == "all" and r["micro"] == "200")


counts = {}
for r in filtered("Accounts.csv"):
    name = r["rule"]
    assert name not in counts and int(r["unresolved"]) == 0
    counts[name] = int(r["sales"])
assert len(counts) == screen["distinct"] == 25
entries = {name: set() for name in counts}
for r in filtered("Sales.csv"):
    assert r["symbol"] and r["entry"] and r["exit"]
    key = (r["symbol"], r["entry"])
    bucket = entries[r["rule"]]
    assert key not in bucket
    bucket.add(key)
assert {name: len(keys) for name, keys in entries.items()} == counts

ratios = {}
for r in rows("Pairs.csv"):
    pair = tuple(sorted((r["a"], r["b"])))
    both, either = int(r["same_nonempty"]), int(r["union"])
    assert pair not in ratios and 0 <= both <= either and either > 0
    assert either - both == int(r["different_times_or_names"])
    ratios[pair] = (both, either)
assert set(ratios) == set(combinations(sorted(counts), 2))
near = [pair for pair, (n, d) in ratios.items() if 20 * n >= 19 * d]
print(f"{len(near)} of {len(ratios)} pairs reach 95% nomination overlap")
selected = ["original", "robustness/omit_jump", "costs/impulse"]
print("A | B | nominations | entries | only A | only B")
for a, b in near + list(combinations(selected, 2)):
    n, d = ratios[tuple(sorted((a, b)))]
    left, right = entries[a], entries[b]
    common, union = len(left & right), len(left | right)
    print(a, b, f"{n}/{d}", f"{common}/{union}", len(left-right), len(right-left), sep=" | ")
print("Historical passes:", screen["passed"])
