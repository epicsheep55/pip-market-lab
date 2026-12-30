"""PIP-408. Invented millisecond clocks only. No sources, decoder or live time."""
from collections import Counter
from copy import deepcopy


def check(fixture, classify):
    group = Counter()
    control = fixture()
    fields = ((None, "migration_ms"), (None, "market_ms"),
              ("buy", "requested_ms"), ("buy", "received_ms"),
              ("sale", "requested_ms"), ("sale", "received_ms"), (None, "review_ms"))
    base = (910000, 910000, 940000, 941000, 952000, 953000, 1000000)

    def section(row, side):
        return row if side is None else row[side]

    def probe(row, expected, label):
        before = deepcopy(row)
        result = classify(row)
        assert before == row, label
        assert result["live_authority"] is False
        assert result["official_credit"] == result["verified_trades"] == 0
        assert result["admissible"] is expected, label
        assert (result["state"] == "admissible") is expected, label
        assert type(result["reasons"]) is list
        if not expected:
            assert result["reasons"], label
        group[label] += 1

    def timeline(label, expected, *stamps):
        row = deepcopy(control)
        for (side, key), stamp in zip(fields, stamps, strict=True):
            section(row, side)[key] = stamp
        probe(row, expected, label)

    assert tuple(section(control, side)[key] for side, key in fields) == base
    timeline("valid", True, *base)
    timeline("valid", True, *(1000000,) * 7)
    timeline("valid", True, 910001, 920000, 940001, 947000, 952000, 1000000, 1000000)
    timeline("valid", True, 940000, 940000, 940000, 952000, 952000, 952000, 1000000)
    timeline("valid", True, 910000, 910001, 940000, 940001, 951999, 952000, 1000000)
    # No response-duration, client pacing or separate batch timeout in this projection.
    # Migration age, buy age and between-request distance tested independently.
    timeline("age", False, 909999, 910000, 940000, 941000, 952000, 953000, 1000000)
    timeline("age", False, 910000, 910000, 939999, 941000, 951999, 953000, 1000000)
    timeline("age", False, 910000, 910000, 939998, 939999, 939999, 940000, 1000000)
    timeline("age", False, 910000, 910000, 940000, 941000, 952001, 953000, 1000000)
    timeline("age", False, 910001, 910001, 940000, 941000, 952000, 953000, 1000001)
    # Invert each neighboring pair in an otherwise admissible chain.
    interior = (930000, 935000, 945000, 948000, 950000, 953000, 1000000)
    timeline("valid", True, *interior)
    for i in range(6):
        times = list(interior)
        times[i] = times[i + 1] + 1
        timeline("reversed", False, *times)
    timeline("future", False, 990000, 990000, 1000001, 1000002, 1000003, 1000004, 1000000)
    timeline("future", False, 990000, 990000, 999999, 1000000, 1000001, 1000002, 1000000)
    timeline("future", False, 990000, 990000, 999999, 1000000, 1000000, 1000001, 1000000)

    for side in ("buy", "sale"):
        for expiry, allowed in ((999999, False), (1000000, False), (1000001, True)):
            row = deepcopy(control)
            row[side]["expires_ms"] = expiry
            probe(row, allowed, "valid" if allowed else "expired")
    for side, field in (*fields, ("buy", "expires_ms"), ("sale", "expires_ms")):
        section0 = section(control, side)
        value = section0[field] if field != "expires_ms" else 1000001
        for bad in (True, str(value), float(value), -1, [], {}):
            row = deepcopy(control)
            section(row, side)[field] = bad
            probe(row, False, "malformed")
        if field != "expires_ms":
            row = deepcopy(control)
            section(row, side)[field] = None
            probe(row, False, "missing")
        row = deepcopy(control)
        del section(row, side)[field]
        probe(row, False, "missing")
    return dict(checks=group.total(), valid=group["valid"], holds=group.total()-group["valid"],
                groups=dict(sorted(group.items())))
