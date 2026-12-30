"""PIP-441. Reconstruct each consumer's record from a direct producer map."""

from copy import deepcopy


_SHARED = (
    "cycle", "requested_at", "market", "size", "source", "freshness",
    "operation", "parameters", "observed_at", "expires_at", "status", "result",
)


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def _identical(left, right):
    """Use strict comparisons even for numeric and Boolean metadata."""
    if type(left) is not type(right):
        return False
    if left is right:
        return True
    if type(left) is dict:
        return left.keys() == right.keys() and all(
            _identical(value, right[key]) for key, value in left.items()
        )
    if type(left) in (list, tuple):
        return len(left) == len(right) and all(
            _identical(a, b) for a, b in zip(left, right)
        )
    return left == right


def _materialize(jobs, producers):
    _require(type(jobs) is list and type(producers) is list, "expected two lists")
    _require(len(producers) == len(jobs), "producer count differs from review count")
    reviews = set()
    rows = []
    for index, (job, owner) in enumerate(zip(jobs, producers)):
        _require(type(job) is dict, f"invalid job at {index}")
        review = job.get("review")
        _require(type(review) is str and review.strip(), f"missing review at {index}")
        _require(review not in reviews, f"duplicate consumer at {index}")
        reviews.add(review)
        _require(type(owner) is int and 0 <= owner <= index, f"invalid producer at {index}")
        _require(producers[owner] == owner, f"indirect producer at {index}")
        if owner == index:
            # A failed or incomplete attempt is visible exactly as recorded.
            rows.append(deepcopy(job))
            continue
        provider = jobs[owner]
        _require(provider.get("status") == "ok", f"failed shared job at {index}")
        row = deepcopy({k: v for k, v in job.items() if k not in _SHARED})
        for key in _SHARED:
            value = provider.get(key)
            _require(type(value) is str and value.strip(), f"incomplete {key} at {owner}")
            row[key] = value
        rows.append(row)
    return rows


def _check(jobs, rows):
    _require(len(rows) == len(jobs), "materialized review count changed")
    for index, (original, actual) in enumerate(zip(jobs, rows)):
        _require(_identical(original, actual), f"materialized review changed at {index}")


def audit(jobs: list[dict], producers: list[int]) -> None:
    """Require lossless fanout. Eligibility, UTC validity and group vetoes are separate."""
    _check(jobs, _materialize(jobs, producers))


def self_test() -> dict:
    counts = {"accepted": 0, "rejected": 0}

    def reject(function, *args):
        try:
            function(*args)
        except AssertionError:
            counts["rejected"] += 1
        else:
            raise AssertionError(f"counterexample escaped at {counts['rejected']}")

    base = {
        "cycle": "one", "requested_at": "2026-12-29T12:00:00Z", "market": "A",
        "size": "0.50", "source": "one", "freshness": "short", "operation": "read",
        "parameters": "bid", "observed_at": "2026-12-29T11:59:59Z",
        "expires_at": "2026-12-29T12:00:01Z", "status": "ok", "result": "12",
        "review": "first", "metadata": {"priority": [1]},
    }
    second = dict(base, review="second", metadata={"priority": [2]})
    third = dict(base, review="third")
    absent = {"review": "absent", "result": None, "status": "missing"}
    jobs = [base, absent, second, third]
    before = deepcopy(jobs)
    for sample, plan in (
        ([], []), (jobs, [0, 1, 0, 0]), (jobs, [0, 1, 2, 3]),
        ([{"review": "only"}], [0]), ([base, second, third], [0, 1, 1]),
    ):
        _require(audit(sample, plan) is None, "audit must return None")
        counts["accepted"] += 1
    _check(before, jobs)
    for plan in ([0], [0, 0, 0], [1, 1], [0, -1], [0, 2], [0, False], [0, 0.0]):
        reject(audit, [base, second], plan)
    reject(audit, [base, second, third], [0, 0, 1])
    reject(audit, [base, second], [0, "0"])
    for bad_id in ("first", None, "", "  ", 1):
        reject(audit, [base, dict(second, review=bad_id)], [0, 1])
    for field in _SHARED:
        reject(audit, [base, {**second, field: second[field] + "!"}], [0, 0])
        partial = {k: v for k, v in base.items() if k != field}
        reject(audit, [partial, dict(partial, review="second")], [0, 0])
    for change in ({"result": " "}, {"result": None}, {"status": "failed"}):
        reject(audit, [{**base, **change}, {**second, **change}], [0, 0])
    # Challenge the comparison independently of the row reconstruction.
    rows = _materialize(jobs, [0, 1, 0, 0])
    reject(_check, jobs, rows[:-1])
    reject(_check, jobs, rows[::-1])
    reject(_check, jobs, [rows[0], rows[1], rows[0], rows[3]])
    rows[0]["metadata"]["priority"][0] = True
    reject(_check, jobs, rows)
    _check(before, jobs)
    return counts


if __name__ == "__main__":
    print(self_test())
