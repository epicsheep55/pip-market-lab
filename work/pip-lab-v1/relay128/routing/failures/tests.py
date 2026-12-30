"""Offline failure and retry tests for the PIP-441 scheduler."""


def check(schedule, sample):
    """Require individual attempts for every member of a disputed request."""
    count = 0
    missing = object()

    def batch(n=5):
        return [dict(sample, review=f"r{i}") for i in range(n)]

    def verify(name, jobs, expected):
        nonlocal count
        actual = schedule(jobs)
        if (type(actual) is not list or any(type(i) is not int for i in actual)
                or actual != expected):
            raise AssertionError(f"{name}: expected {expected!r}, got {actual!r}")
        count += 1

    independent = list(range(5))
    verify("matching successes", batch(), [0] * 5)
    # Preserve the otherwise valid result on a status failure. This catches
    # implementations that treat a returned payload as evidence of success.
    for key, options in (
        ("status", ("failed", "failure", "error", "timeout", "timed_out",
                    "cancelled", "pending", "unknown", "future-status", "OK",
                    "ok ", "", None, missing)),
        ("result", ("", " \t", None, missing, 0, False)),
    ):
        for value in options:
            label = "absent" if value is missing else repr(value)
            # Early failure followed by retries, middle disagreement, late
            # failure after four successes, and identical invalid responses.
            for positions in ((0,), (2,), (4,), tuple(independent)):
                jobs = batch()
                for i in positions:
                    if value is missing:
                        del jobs[i][key]
                    else:
                        jobs[i][key] = value
                verify(f"{key}={label} at {positions}", jobs, independent)

    # A result conflict cannot be resolved by majority or by grouping on
    # payload. Even two internally consistent subsets must remain independent.
    for positions in ((0,), (2,), (4,), (1, 3), (3, 4)):
        jobs = batch()
        for i in positions:
            jobs[i]["result"] += "-changed"
        verify(f"conflicting results at {positions}", jobs, independent)

    jobs = batch()
    for i, status in ((0, "timeout"), (1, "failed"), (3, "timeout")):
        jobs[i]["status"] = status
        del jobs[i]["result"]
    verify("retries after repeated missing responses", jobs, independent)

    # A late failure must invalidate its own entire group, including rows
    # before an unrelated request. The unrelated successes still share.
    jobs = batch(7)
    for i in (1, 5):
        jobs[i]["market"] += "-other"
    jobs[6]["status"] = "timeout"
    verify("interleaved timeout", jobs, [0, 1, 2, 3, 4, 1, 6])
    verify("clean replay after failure", batch(), [0] * 5)
    return count
