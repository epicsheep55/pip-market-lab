"""Per-cycle count ceiling and synthetic witnesses. No observer or market inputs."""
from collections import Counter
from itertools import product
import json
from pathlib import Path


def upper(one_public_row):
    """Return the most rows that could fit all four counts, never a causal count."""
    def count(d, name, default=None):
        value = d.get(name, default)
        if type(value) is not int or value < 0:
            raise ValueError("missing or invalid counter " + name)
        return value

    if not isinstance(one_public_row, dict):
        raise ValueError("cycle must be an object")
    c = one_public_row.get("counts")
    r = one_public_row.get("row_counts")
    if not isinstance(c, dict) or not isinstance(r, dict):
        raise ValueError("both counts and row_counts are required")
    complete = count(c, "complete")
    n = count(c, "candidates", 3)
    requested = count(c, "requested", n)
    if not complete <= requested <= n <= 3:
        raise ValueError("invalid cycle totals")
    for key in r:
        if type(key) is not str:
            raise ValueError("counter name")
        count(r, key)
    # Counter() has zero increments for absent sparse keys in a present section.
    hits, half, fresh = (count(r, k, 0) for k in ("cost_veto", "pair_50", "fresh_rows"))
    matched = count(r, "matched", n)
    if matched > n or max(half + count(r, "pair_82", 0), fresh) > min(complete, matched):
        raise ValueError("inconsistent covered row counts")
    if (hits and not matched) or ("ballots" in r and hits > r["ballots"]):
        raise ValueError("impossible ballot count")
    # A ballot hit is not a distinct matched row. Avoid assuming one vote per agent.
    return min(hits, half, fresh, complete)


def project(rows):
    """Rows have nominal size in cents (0 for no pair), freshness and ballot hits."""
    r = Counter(matched=len(rows), ballots=12 * len(rows))
    for size, fresh, hits in rows:
        if size:
            r["pair_" + str(size)] += 1
        if fresh:
            r["fresh_rows"] += 1
        if hits:
            r["cost_veto"] += hits
    return {"counts": {"candidates": len(rows), "complete": sum(bool(x[0]) for x in rows)},
            "row_counts": dict(r)}


def joined(rows):
    return sum(size == 50 and fresh and hits > 0 for size, fresh, hits in rows)


def witnesses():
    same = [(50, True, 1), (82, False, 0)]
    apart = [(50, True, 0), (82, False, 1)]
    assert project(same) == project(apart) and upper(project(same)) == 1
    assert (joined(same), joined(apart)) == (1, 0)
    duplicate = [(50, True, 2), (50, True, 0)]
    assert (upper(project(duplicate)), joined(duplicate)) == (2, 1)
    cycles = [[(82, True, 1)], [(50, True, 0)]]
    separate = sum(upper(project(rows)) for rows in cycles)
    pooled = upper(project(cycles[0] + cycles[1]))
    assert (separate, pooled) == (0, 1)
    assert upper({"counts": {"complete": 0}, "row_counts": {}}) == 0
    bad = [None, {}, {"counts": {"complete": 0}}, {"counts": {}, "row_counts": {}},
           {"counts": {"complete": 1}, "row_counts": None},
           {"counts": {"complete": 0}, "row_counts": {"fresh_rows": 1}},
           {"counts": {"complete": 1}, "row_counts": {"pair_50": 1, "pair_82": 1}},
           {"counts": {"complete": 1}, "row_counts": {"ballots": 1, "cost_veto": 2}},
           {"counts": {"complete": 2, "requested": 1}, "row_counts": {}}]
    for key in ("complete", "cost_veto", "pair_50", "fresh_rows"):
        for value in (None, False, -1, 1.0, "1"):
            obj = project(same)
            obj["counts" if key == "complete" else "row_counts"][key] = value
            bad.append(obj)
    for obj in bad:
        try:
            upper(obj)
        except ValueError:
            continue
        raise AssertionError(("accepted malformed", obj))
    tested = 0
    states = [(size, fresh, hits) for size in (0, 50, 82)
              for fresh in (False, True) if size or not fresh for hits in range(3)]
    for n in range(4):
        for rows in product(states, repeat=n):
            # An unobserved non-gas blocker can hold on every compatible row.
            assert 0 <= joined(rows) <= upper(project(rows))
            tested += 1
    return {"unit": "candidate rows in one cycle", "count_only_floor": 0,
            "same_published_margins": project(same), "same_row_hits": joined(same),
            "different_row_hits": joined(apart), "duplicate_vote_upper": upper(project(duplicate)),
            "duplicate_vote_distinct_rows": joined(duplicate), "sum_of_cycle_bounds": separate,
            "pooled_minimum": pooled, "synthetic_row_sets": tested, "malformed_rejected": len(bad)}


if __name__ == "__main__":
    evidence = witnesses()
    if evidence != json.loads(Path(__file__).with_name("Overlap.json").read_text(encoding="ascii")):
        raise SystemExit("synthetic witness changed")
    print("PASS", evidence)
