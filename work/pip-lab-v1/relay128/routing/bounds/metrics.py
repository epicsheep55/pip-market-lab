"""Independent accounting for one offline PIP-441 review sequence."""

from collections import Counter


FIELDS = (
    "cycle", "requested_at", "market", "size", "source", "freshness",
    "operation", "parameters",
)


def compute(jobs: list[dict[str, str | None]], producers: list[int]) -> dict:
    """Count candidate pairs and bound savings without consulting outcomes.

    Each complete group of n identical requests allows n*(n-1)/2 pairs,
    but at most n-1 redundant jobs. Incomplete requests require their own
    producer. The separate routing checks determine result eligibility.
    """
    reviews = len(jobs)
    if len(producers) != reviews:
        raise AssertionError("Expected one producer index for every review")
    missing = dict.fromkeys(FIELDS, 0)
    identities = Counter()
    groups = Counter()
    roots = {}
    batch = None
    start = 0
    for i, (job, producer) in enumerate(zip(jobs, producers, strict=True)):
        if type(producer) is not int or not 0 <= producer <= i:
            raise AssertionError(f"Invalid producer for review {i}")
        values = tuple(job.get(field) for field in FIELDS)
        if values[:2] != batch:
            batch = values[:2]
            start = i
        complete = True
        for field, value in zip(FIELDS, values, strict=True):
            if type(value) is not str or not value.strip():
                missing[field] += 1
                complete = False
        if complete:
            key = (start, values)
            identities[key] += 1
            if i == producer:
                roots[i] = key
            elif roots.get(producer) != key:
                raise AssertionError(f"Producer is not a matching direct root for review {i}")
        elif i != producer:
            raise AssertionError(f"Review {i} lacks a complete request identity")
        groups[producer] += 1

    eligible = identities.total()
    pairs = sum(n * (n - 1) // 2 for n in identities.values())
    ceiling = eligible - len(identities)
    avoided = sum(n - 1 for n in groups.values())
    if len(groups) + avoided != reviews or groups.total() != reviews:
        raise AssertionError("A review was dropped or counted twice")
    if not 0 <= avoided <= ceiling <= pairs:
        raise AssertionError("Savings exceed the exact request bound")
    return {
        "reviews": reviews,
        "producers": len(groups),
        "avoided_jobs": avoided,
        "candidate_pairs": pairs,
        "candidate_job_ceiling": ceiling,
        "complete_identity": eligible,
        "missing_by_field": missing,
        "max_group": max(groups.values(), default=0),
    }


def self_test() -> dict:
    """Disprove pair counts as savings, global reuse, and matching unknowns."""
    base = dict(cycle="1", requested_at="2026-12-30T00:00:00Z", market="A",
                size="0.50", source="feed", freshness="5", operation="read",
                parameters="{}", status="ok", result="1")
    empty = compute([], [])
    assert empty["reviews"] == empty["max_group"] == 0
    mixed = [base, dict(base, market="B"), base, base, dict(base, cycle="2"),
             base, dict(base, status="failed", result=None)]
    measured = compute(mixed, [0, 1, 0, 0, 4, 5, 6])
    assert measured == {
        "reviews": 7, "producers": 5, "avoided_jobs": 2,
        "candidate_pairs": 4, "candidate_job_ceiling": 3,
        "complete_identity": 7, "missing_by_field": dict.fromkeys(FIELDS, 0),
        "max_group": 3,
    }
    sparse = [{}, {"cycle": "1"}, dict(base, market=None), dict(base, market="  ")]
    unavailable = compute(sparse, [0, 1, 2, 3])
    assert unavailable["missing_by_field"] == {
        **dict.fromkeys(FIELDS, 2), "cycle": 1, "market": 4,
    }
    assert unavailable["complete_identity"] == unavailable["candidate_pairs"] == 0
    assert unavailable["avoided_jobs"] == unavailable["candidate_job_ceiling"] == 0
    assert unavailable["max_group"] == 1

    invalid = [
        ([base], []), ([base], [-1]), ([base], [False]),
        ([base, base], [1, 1]), ([base] * 3, [0, 0, 1]),
        ([base, dict(base, cycle="2"), base], [0, 1, 0]),
        ([base, dict(base, requested_at=None), base], [0, 1, 0]),
        ([base, dict(base, size="0.5")], [0, 0]),
        ([{}, base], [0, 0]),
    ]
    for field in FIELDS:
        absent = {k: v for k, v in base.items() if k != field}
        invalid.append(([absent, absent], [0, 0]))
    for rows, refs in invalid:
        try:
            compute(rows, refs)
        except AssertionError:
            continue
        raise AssertionError(f"Accepted invalid references {refs}")
    return {"rejected_maps": len(invalid), "mixed": measured, "sparse": unavailable}


if __name__ == "__main__":
    print(self_test())
