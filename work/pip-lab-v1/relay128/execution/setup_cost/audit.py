"""PIP-437. Change only receipt status, completeness or unsupported labels."""
from copy import deepcopy


def check(fixture, inspect):
    counts = dict(controls=0, partial=0, statuses=0, flags=0, labels=0, unknown=0)
    fixed = dict(trusted=False, live_authority=False, official_credit=0,
                 verified_trades=0, admissible=False, calls=0, delay_ms=0)
    delete = object()

    def test(group, edits=(), n=1):
        packet = fixture(n)
        receipt = packet["receipt"]
        for side, field, value in edits:
            target = receipt[side] if side else receipt
            if value is delete:
                del target[field]
            else:
                target[field] = value
        before = deepcopy(packet)
        result = inspect(packet)
        expected = group == "controls"
        assert packet == before, group
        assert result["matched"] is expected, (group, counts[group])
        assert type(result["reasons"]) is list and bool(result["reasons"]) is not expected
        assert all(type(result[k]) is type(v) and result[k] == v for k, v in fixed.items())
        counts[group] += 1

    for n in (1, 2, 3):
        test("controls", n=n)
    for side in ("buy", "sale"):
        for value in (delete, None, {}):
            test("partial", [(None, side, value)])
        for value in (delete, None, "", "neutral", "rejected", "failed", "pending",
                      "OK", "ok ", 200, "200", True, False, 0):
            test("statuses", [(side, "status", value)])
        for value in (delete, "neutral", "rejected"):
            test("statuses", [(side, "status", value), (side, "http_status", 200)])
        for value in (delete, "unavailable", "verified"):
            test("labels", [(side, "expires_ms", value)])
        for value in ("unavailable", "verified"):
            test("labels", [(side, "expiry_status", value)])
        for value in (delete, False, None, 1, "ok"):
            test("flags", [(side, "route_ok", value)])
        test("unknown", [(side, "http_status", 200)])
        test("unknown", [(side, "extra", None)])
    test("partial", [("buy", "status", delete), ("sale", "status", delete)])
    for field in ("strict_pair", "pair_complete"):
        for value in (delete, False, None, 1, 1.0, "true"):
            test("flags", [(None, field, value)])
    test("flags", [(None, "strict_pair", False), (None, "pair_complete", False)])
    for field, value in (("status", "ok"), ("verified", True), ("extra", None)):
        test("unknown", [(None, field, value)])
    assert counts == dict(controls=3, partial=7, statuses=34, flags=23, labels=10, unknown=7)
    return dict(**counts, withheld=sum(counts.values()) - counts["controls"])
