"""PIP-441. A job can share only within one uninterrupted, simultaneous batch."""

from datetime import datetime, timedelta


def check(schedule, sample):
    """Check hand-specified review-to-job maps, including interrupted repeats."""
    start = sample["requested_at"]
    later = (datetime.fromisoformat(start) + timedelta(seconds=1)).isoformat()
    later = later.replace("+00:00", "Z")
    if not sample["observed_at"] <= start < later < sample["expires_at"]:
        raise ValueError("The test requires two fresh request times")

    other_cycle = str(int(sample["cycle"]) + 1)
    a = sample
    b = dict(a, market="B/C@pool2")
    c = dict(a, cycle=other_cycle)
    t = dict(a, requested_at=later)
    both = dict(c, requested_at=later)

    scenarios = [
        ("single request", [a], [0]),
        ("first of four", [a, a, a, a], [0, 0, 0, 0]),
        ("next cycle, same time", [a, a, c, c], [0, 0, 2, 2]),
        ("next time, same cycle", [a, a, t, t], [0, 0, 2, 2]),
        ("next cycle and time", [a, a, both, both], [0, 0, 2, 2]),
        ("cycle restored", [a, a, c, c, a, a], [0, 0, 2, 2, 4, 4]),
        ("time restored", [a, a, t, t, a, a], [0, 0, 2, 2, 4, 4]),
        ("other market changes cycle", [a, dict(b, cycle=other_cycle), a], [0, 1, 2]),
        ("other market changes time", [a, dict(b, requested_at=later), a], [0, 1, 2]),
        ("interleaved markets", [b, a, b, a, a, b], [0, 1, 0, 1, 1, 0]),
    ]

    # Deliberately identical results across markets. Distinct requests still
    # require distinct jobs, even when a long run separates their duplicates.
    burst = [dict(a, market=f"A/B@pool{i}") for i in range(1, 65)]
    originals = list(range(len(burst)))
    scenarios.append(("distinct markets", burst, originals))
    scenarios.append(("reversed repeats", burst + burst[::-1] + burst,
                      originals + originals[::-1] + originals))

    for name, jobs, expected in scenarios:
        rows = [dict(job, review=f"r{i}") for i, job in enumerate(jobs)]
        actual = schedule(rows)
        if (type(actual) is not list or len(actual) != len(expected)
                or any(type(index) is not int or not 0 <= index <= review
                       for review, index in enumerate(actual))):
            raise AssertionError(f"{name}: invalid or deferred reference {actual!r}")
        if actual != expected:
            raise AssertionError(f"{name}: expected {expected!r}, got {actual!r}")
    return len(scenarios)
