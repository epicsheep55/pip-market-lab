"""Sealed publication counts only, plus the local combinatorial bounds helper."""
from collections import Counter
from hashlib import sha256
from itertools import pairwise, product
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
FIELD = HERE.parents[2]
OP = FIELD.parent / "operator"
RECEIPT = "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"


def pinned(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Changed input " + path.name)
    return json.loads(raw)


def extremes(sizes, failures, reuse):
    # One-per-market witnesses, requiring checked ranks to be retained that cycle.
    reviews, checks = [], []
    offset = 0
    for n, k in zip(sizes, failures, strict=True):
        start = 0 if reuse else offset
        reviews.append(set(range(start, start + n)))
        checks.append(set(range(start, start + k)))
        assert checks[-1] <= reviews[-1]
        offset += n
    return [(len(set.union(*groups)), sum(len(a & b) for a, b in pairwise(groups)))
            for groups in (reviews, checks)]


def censored(failures):
    # Conditional illustration only. A refusal hides any possible subsequent gate.
    n = sum(failures)
    observed, possible = set(), set()
    for downstream in product((False, True), repeat=n):
        offset = 0
        path = []
        for k in failures:
            refused = True
            segment = downstream[offset:offset + k]
            path.append((k, sum(not refused and outcome for outcome in segment)))
            offset += k
        observed.add(tuple(path))
        possible.add(sum(downstream))
    assert observed == {tuple((k, 0) for k in failures)}
    assert possible == set(range(n + 1))
    return [min(possible), max(possible)]


def verify():
    receipt = pinned(FIELD / "dataset/Receipt.json", RECEIPT)
    cycles = list(range(17738, 17750))
    assert receipt["cycles"] == cycles and receipt["before"] == cycles[0] - 1
    assert receipt["scope"] == "final" and receipt["aggregate_complete"] is True
    assert receipt["discrepancies"] == [] and receipt["sequence"]["first_count"] == 1
    assert receipt["individual_identities_recomputed"] is False
    assert receipt["sequence"]["generation_independently_proven"] is False
    sizes, failed, times = [], [], []
    labels, totals = Counter(), Counter()
    for cycle in cycles:
        name = f"screens/{cycle}.json"
        row = pinned(OP / name, receipt["files"][name])
        counts, votes = row["counts"], row["row_counts"]
        n, k = votes["matched"], row["failed"]
        assert row["cycle"] == cycle and counts["workers"] == 12
        assert n == counts["candidates"] == votes["reference"] == counts["reports"] + counts["omissions"]
        assert n == row["skipped"] + counts["requested"] == sum(row["label_totals"].values())
        assert counts["complete"] == 0 and counts["requested"] == k
        assert row["label_totals"].get("entry_split_refused", 0) == k
        sizes.append(n)
        failed.append(k)
        times.append(row["at"])
        labels.update(row["label_totals"])
        totals.update(dict(matched=n, failed=k, skipped=row["skipped"], reports=counts["reports"],
                           requested=counts["requested"], complete=counts["complete"]))
    assert all(t < u for t, u in pairwise(times))
    assert all(receipt["totals"][key] == v for key, v in totals.items())
    assert totals == dict(matched=31, failed=9, skipped=22, reports=30, requested=9, complete=0)
    assert labels == dict(entry_split_refused=9, safety=21, recency=1)
    assert sizes == [3, 1, 2, 1] + [3] * 8
    assert failed == [0, 0, 0, 0, 1, 0, 1, 2, 1, 1, 1, 2]
    bounds = runpy.run_path(str(HERE.parent / "boundary.py"))["bounds"]
    reviews, checks = bounds(sizes), bounds(failed)
    low, high = extremes(sizes, failed, True), extremes(sizes, failed, False)
    assert low == [(3, 25), (2, 5)] and high == [(31, 0), (9, 0)]
    for stats, (few, many_adj), (many, few_adj) in zip((reviews, checks), low, high, strict=True):
        assert stats["distinct"] == [few, many] and stats["adjacent_overlaps"] == [few_adj, many_adj]
    attribution = runpy.run_path(str(HERE.parent / "check.py"))["attributable"]
    return dict(reviews=reviews, failed_checks=checks, failed_cycles=sum(k > 0 for k in failed),
                label_totals=dict(labels), retained_attribution=attribution(sum(sizes)),
                hypothetical_pairs=censored(failed))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
