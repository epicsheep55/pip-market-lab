"""PIP-415. Synthetic provider and response status checks. Persist no event fields."""
from collections import Counter
import json


def check(fixture, seal, adapt):
    counts = Counter()

    def test(index, group, old, allowed=False, *, fields=None, place="root",
             http=200, no_body=False, legacy_only=False):
        trace = fixture()
        event = trace["events"][index]
        event["code"] = http
        if no_body:
            event["body"] = None
        elif fields is not None:
            obj = json.loads(event["body"])
            if legacy_only:
                del obj["priceImpact"]
            target = obj
            if place != "root":
                target = obj["routePlan"][0]
                if place == "hop":
                    target = target["swapInfo"]
            target.update(fields)
            event["body"] = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()
        out = adapt(trace, seal(trace))
        assert out["calls"] == out["delay_ms"] == 0
        assert out["verified_trades"] == out["official_credit"] == 0
        assert out["admissible"] is False and out["live_authority"] is False
        rows = out["rows"]
        assert len(rows) == 3, group
        for row in rows:
            assert row["state"] in ("unavailable", "pair_incomplete", "provisional")
            assert type(row["reasons"]) is list and row["reasons"]
            if row["body_ok"]:
                assert row["kept"] is True and row["state"] == "provisional"
                assert row["amounts"] == dict(principal="500000", units="992600", back="486374")
            else:
                assert row.get("amounts") is None
        assert all(row["body_ok"] is True for row in rows[:2]), group
        assert rows[2]["kept"] is old and rows[2]["body_ok"] is allowed, group
        counts[group] += 1
        counts["tested"] += 1
        counts["permitted_controls" if allowed else "withheld"] += 1
        counts["strict_survivors_held"] += int(old and not allowed)

    test(4, "ordinary", True, True)
    for index in (4, 5):
        test(index, "legacy", True, True, fields={"priceImpactPct": "0.0025"})
        test(index, "legacy", True, False, fields={"priceImpactPct": "0.0025"}, legacy_only=True)
        for status in ("failed", "success", "pending", "", None, False, 200, [], {}):
            test(index, "unknown_status", True, fields={"status": status})
        for field, value in (("statusCode", 503), ("httpStatus", 400), ("success", False),
                             ("errors", []), ("metadata", {}), ("providerStatus", "unknown")):
            test(index, "unrecognized_metadata", True, fields={field: value})
        for place in ("step", "hop"):
            for value in ("failed", ""):
                test(index, "nested_status", True, fields={"status": value}, place=place)
        for key, bad in (("error", "failed"), ("errorCode", 0), ("errorMessage", "failed")):
            test(index, "explicit_error", False, fields={key: bad})
            test(index, "empty_error", True, fields={key: None})
        for key in ("error", "errorMessage"):
            for value in ("", [], {}, 0, False):
                test(index, "empty_error", True, fields={key: value})
        for code in (100, 201, 204, 301, 400, 429, 500, None, "200", 200.0, True):
            test(index, "invalid_http", False, http=code)
        for code in (None, 429, 200):
            test(index, "absent_body", False, http=code, no_body=True)
    assert counts["tested"] == 103 and counts["permitted_controls"] == 3
    assert counts["withheld"] == 100 and counts["strict_survivors_held"] == 66
    return dict(counts)
