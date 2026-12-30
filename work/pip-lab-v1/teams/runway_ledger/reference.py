"""Seal or reproduce the exact private-study reference without reading operator results."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
import sys
import unittest

from controls import TestLedger
from exact import (EXPECTED, FIELDS, HERE, KEY, TESTS, generate, require, verified_source)

TARGET = 400_000
FILES = ("Protocol.md", "exact.py", "controls.py", "reference.py")
LOCK = HERE / "Lock.json"
SEAL = HERE / "Receipt.json"


def utc():
    return datetime.now(timezone.utc).isoformat()


def encoded(data):
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf8")


def rendertable(rows):
    stream = StringIO()
    w = csv.DictWriter(stream, tuple(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return stream.getvalue().encode("utf8")


def newfile(file, data):
    with file.open("xb") as f:
        f.write(data)


def quartile(samples):
    if not samples:
        return [None] * 3
    ordered = sorted(samples)
    return [ordered[(len(ordered) * p - 1) // 4] for p in (1, 2, 3)]


def summary(group, subset, kind, rows):
    feasible = [r[kind] for r in rows if r[kind] is not None]
    limits = [r[kind] or 0 for r in rows]
    gaps = [max(TARGET - c, 0) for c in feasible]
    result = dict(zip(KEY[:-1], group, strict=True))
    result.update(subset=subset, rule=kind, histories=len(rows),
                  impossible=len(rows)-len(feasible), valid_zero=feasible.count(0),
                  full=gaps.count(0), outside_1000=sum(c <= 100_000 for c in gaps),
                  outside_2000=sum(c <= 200_000 for c in gaps))
    for name, values in (("limit", limits), ("usable", [min(TARGET, c) for c in limits]),
                         ("gap_feasible", gaps)):
        result.update(zip((name + "_q" + str(p) for p in (1, 2, 3)),
                          quartile(values), strict=True))
    return result


def summarize(rows, counts):
    groups = defaultdict(list)
    keyed = {}
    for r in rows:
        k = tuple(r[name] for name in KEY)
        require(k not in keyed, "Duplicate reference key")
        keyed[k] = r
        groups[k[:-1]].append(r)
    require(len(keyed) == 52_800 and len(groups) == 800, "Incomplete grid")
    for k, row in keyed.items():
        plan, cost, path, years, spend, saving, start = k
        if plan == "Cash":
            other = keyed["Cash", "Base", "observed", years, spend, saving, start]
            require(all(row[x] == other[x] for x in ("capital", *TESTS)), "Cash differs")
        if plan == "Reserve":
            other = keyed["Equity", *k[1:]]
            require(row["capital"] == other["capital"] and row["removed"] == other["removed"],
                    "Reserve accumulation differs from equity")
        if cost == "Stress":
            other = keyed[plan, "Base", *k[2:]]
            require(Decimal(row["capital"]) <= Decimal(other["capital"]), "Fee reversal")
            for kind in TESTS:
                if row[kind] is not None:
                    require(other[kind] is not None and row[kind] <= other[kind],
                            "A higher fee improved a feasible outcome")
        if path == "replace":
            other = keyed[plan, cost, "observed", *k[3:]]
            a, b = Decimal(row["capital"]), Decimal(other["capital"])
            counts["replacement_" + ("better" if a > b else "worse" if b > a else "same")] += 1
            counts["newly_infeasible_both"] += int(other["both"] is not None and row["both"] is None)
            counts["newly_feasible_both"] += int(other["both"] is None and row["both"] is not None)
    stats = []
    for group, cases in groups.items():
        duration = group[3] + group[4]
        require([r["start"] for r in cases] == list(range(1928, 2025 - duration)),
                "Incomplete start dates")
        common = [r for r in cases if r["start"] <= 1974]
        disjoint = [r for r in cases if (r["start"] - 1928) % duration == 0]
        recent = [r for r in cases if r["start"] >= 1958]
        require(len(common) == 47 and len(disjoint) == 96 // duration
                and len(recent) == 67 - duration, "Subset count failed")
        for subset, members in (("all", cases), ("common", common),
                                ("disjoint", disjoint), ("later", recent)):
            stats.extend(summary(group, subset, kind, members) for kind in TESTS)
    return stats


def main(sealing):
    require(sys.version_info[:2] == (3, 12), "Run with Python 3.12")
    sources = {path.name: digest for path, digest in EXPECTED.items()}
    sources.update({name: sha256((HERE / name).read_bytes()).hexdigest() for name in FILES})
    if sealing:
        newfile(LOCK, encoded({"utc": utc(), "sha256": sources}))
    lock = json.loads(LOCK.read_bytes())
    require(lock["sha256"] == sources, "Reference code or assumptions changed")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestLedger)
    test = unittest.TextTestRunner(verbosity=1).run(suite)
    require(test.wasSuccessful(), "Synthetic controls failed")
    counts = Counter()
    markets = verified_source()
    rows = list(generate(markets, counts))
    results = summarize(rows, counts)
    require(tuple(rows[0]) == FIELDS and len(results) == 9_600, "Unexpected record shape")
    tables = {"Reference.csv": rendertable(rows), "Summary.csv": rendertable(results)}
    evidence = {
        "study": "PIP-283", "role": "independent arithmetic reviewer",
        "lock_sha256": sha256(LOCK.read_bytes()).hexdigest(),
        "outputs_sha256": {k: sha256(v).hexdigest() for k,v in tables.items()},
        "annual_rows": len(markets), "nominal_interval_checks": len(markets)*4,
        "test_methods": test.testsRun, "synthetic_exhaustive_cases": 640,
        "summary_rows": len(results), "counters": counts,
        "withdrawal_boundary_calls": sum(counts[k+"_null"] + 2*counts[k+"_max"] for k in TESTS),
        "growth_equalities": len(rows), "payment_decisions": len(rows)*len(TESTS),
    }
    if sealing:
        for name, data in tables.items():
            newfile(HERE / name, data)
        newfile(SEAL, encoded({"utc": utc(), "python": sys.version.split()[0], **evidence}))
    receipt = json.loads(SEAL.read_bytes())
    require(all(receipt[k] == v for k, v in evidence.items()), "Receipt discrepancy")
    for name, data in tables.items():
        require((HERE / name).read_bytes() == data, "Reference not reproducible")
    print(encoded(receipt).decode())


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--seal"]), "Use --seal only for the first immutable reference")
    main(bool(sys.argv[1:]))
