"""PIP-441. Pairwise reference for a bounded alphabet of synthetic reads."""
from itertools import product


def _expected(jobs):
    # No cache or grouping pass. For each row, inspect every potential peer
    # and the *entire* interval connecting them, including intermediate jobs.
    request = ("cycle", "requested_at", "market", "size", "source",
               "freshness", "operation", "parameters")
    receipt = ("result", "observed_at", "expires_at")
    expected = []
    for i, job in enumerate(jobs):
        peers = [
            j for j, other in enumerate(jobs)
            if all(job[k] == other[k] for k in request)
            and all(jobs[m]["cycle"] == job["cycle"]
                    and jobs[m]["requested_at"] == job["requested_at"]
                    for m in range(min(i, j) + 1, max(i, j)))
        ]
        unanimous = all(
            jobs[j]["status"] == "ok" and all(jobs[j][k] == job[k] for k in receipt)
            for j in peers
        )
        expected.append(min(peers) if unanimous else i)
    return expected


def check(schedule, sample):
    """Compare all 4,680 sequences, returning their count or raising on first mismatch."""
    variants = {
        "base": {},
        "market": {"market": "A/B@pool2"},
        "source": {"source": "feed-B"},
        "cycle": {"cycle": "18"},
        "instant": {"requested_at": "2026-12-30T01:00:11Z"},
        "size": {"size": "820000 USDC-6"},
        "conflict": {"result": "result-B"},
        "failure": {"status": "error"},
    }
    if any(sample[k] == value for edit in variants.values() for k, value in edit.items()):
        raise ValueError("Sample must be distinct from all variant edits")
    count = 0
    for length in range(1, 5):
        for labels in product(variants, repeat=length):
            jobs = [dict(sample, **variants[label], review=f"r{i}")
                    for i, label in enumerate(labels)]
            expected = _expected(jobs)
            actual = schedule([job.copy() for job in jobs])
            if (type(actual) is not list or actual != expected
                    or any(type(idx) is not int for idx in actual)):
                raise AssertionError(f"{labels!r} expected {expected!r}, got {actual!r}")
            count += 1
    if count != 4680:
        raise AssertionError(f"Unexpected case count {count}")
    return count
