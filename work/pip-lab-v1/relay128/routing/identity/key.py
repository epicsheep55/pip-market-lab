"""PIP-441. Exact request identity for offline review of completed research jobs."""

FIELDS = (
    "cycle", "requested_at", "market", "size", "source", "freshness",
    "operation", "parameters",
)


def request_key(job: dict) -> tuple | None:
    """Group attempts by request alone, retaining failures for a group veto."""
    if type(job) is not dict:
        return None
    values = tuple(job.get(field) for field in FIELDS)
    for value in values:
        if type(value) is not str or not value.strip():
            return None
    return values


def key(job: dict) -> tuple | None:
    """Return the eight opaque request strings, or None for an ineligible job.

    A matching key identifies a candidate group only. Check successful results
    for disagreement across the entire group before counting any shared work.
    None is never a group. The caller supplies all operation-specific inputs in
    parameters and checks timestamp semantics and source freshness separately.
    """
    values = request_key(job)
    if values is None:
        return None
    status = job.get("status")
    if type(status) is not str or status != "ok":
        return None
    result = job.get("result")
    if type(result) is not str or not result.strip():
        return None
    return values


def self_test() -> None:
    """Check exactness, eligibility, and the boundary with conflict detection."""
    original = {
        "cycle": "Cycle-A", "requested_at": "2026-12-30T01:00:00Z",
        "market": "Pair-A", "size": "0.50", "source": "Source-A",
        "freshness": "Window-A", "operation": "Read",
        "parameters": '{"side":"Buy"}', "status": "ok", "result": "Summary-A",
    }
    expected = (
        "Cycle-A", "2026-12-30T01:00:00Z", "Pair-A", "0.50", "Source-A",
        "Window-A", "Read", '{"side":"Buy"}',
    )
    assert key(original) == expected
    assert request_key(dict(zip(FIELDS, expected, strict=True))) == expected
    assert key(dict(reversed(original.items()))) == expected
    assert key({**original, "worker": "analyst-B"}) == expected
    # Disagreeing successful results must meet in the same conflict check.
    assert key({**original, "result": "Summary-B"}) == expected
    changes = {
        "cycle": "Cycle-B", "requested_at": "2026-12-30T01:00:01Z",
        "market": "Pair-B", "size": "0.5", "source": "Source-B",
        "freshness": "Window-B", "operation": "Inspect",
        "parameters": '{"side":"Sell"}',
    }
    assert tuple(changes) == FIELDS
    for i, (field, change) in enumerate(changes.items()):
        altered = key({**original, field: change})
        assert altered == expected[:i] + (change,) + expected[i + 1:]
        assert request_key({**original, field: change}) == altered
        if original[field].swapcase() != original[field]:
            assert key({**original, field: original[field].swapcase()}) != expected
    # A delimiter-joined key would incorrectly merge these two requests.
    left = key({**original, "cycle": "A|B", "requested_at": "C"})
    right = key({**original, "cycle": "A", "requested_at": "B|C"})
    assert left and right and left != right

    class StringSubclass(str):
        pass

    for field in original:
        request_expected = None if field in FIELDS else expected
        missing = original.copy()
        del missing[field]
        assert key(missing) is None
        assert request_key(missing) == request_expected
        for invalid in (None, "", " \t\n", "\u2003", True, 1, 0.50, b"ok", [], {},
                        StringSubclass(original[field])):
            changed = {**original, field: invalid}
            assert key(changed) is None
            assert request_key(changed) == request_expected
    for status in ("OK", " ok", "ok ", "error", "pending", "timeout"):
        assert key({**original, "status": status}) is None
        assert request_key({**original, "status": status}) == expected
    for malformed in (None, [], "ok", True, 1, {}, (original,)):
        assert key(malformed) is None
        assert request_key(malformed) is None
    assert key(original) == expected


if __name__ == "__main__":
    self_test()
    print("PIP-441 identity checks passed")
