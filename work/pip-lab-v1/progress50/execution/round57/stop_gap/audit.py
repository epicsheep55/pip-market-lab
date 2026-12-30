"""PIP-415. Pure synthetic elapsed-time checks. Only aggregate counts leave this function."""
from collections import Counter
from copy import deepcopy
import json


def check(fixture, seal, adapt):
    groups = Counter()

    def single():
        t = fixture()
        t["candidates"] = t["candidates"][:1]
        t["events"] = t["events"][:2]
        return t

    def probe(t, group, expected_kept, expected_body, prior_pin=None):
        before = deepcopy(t)
        result = adapt(t, seal(t) if prior_pin is None else prior_pin)
        assert t == before, group
        assert result["admissible"] is result["live_authority"] is False
        assert result["calls"] == result["delay_ms"] == result["verified_trades"] == result["official_credit"] == 0
        rows = result["rows"]
        assert type(rows) is list and len(rows) <= 1
        if expected_kept:
            assert len(rows) == 1, group
        for r in rows:
            assert r["kept"] is expected_kept and r["body_ok"] is expected_body, group
            assert r["state"] in ("unavailable", "pair_incomplete", "provisional")
            assert type(r["reasons"]) is list and r["reasons"]
            if expected_body:
                assert r["state"] == "provisional" and r["amounts"] == {
                    "principal": "500000", "units": "992600", "back": "486374"}
            else:
                assert r.get("amounts") is None
        groups[group] += 1

    # No absolute receipt, market or review timestamp is available. The first zero is legitimate.
    bounds = (
        (0, 100, 2100, 2200, True),
        (0, 0, 2100, 2100, True),
        (0, 2100, 2100, 2101, True),
        (0, 100, 2099, 2200, False),
        (0, 2101, 2100, 2200, False),
        (0, 4499, 4600, 4700, True),
        (0, 4500, 4600, 4700, False),
        (0, 4501, 4600, 4700, False),
        (0, 100, 2100, 6599, True),
        (0, 100, 2100, 6600, False),
        (0, 100, 2100, 6601, False),
        (0, 100, 8000, 11999, True),
        (0, 100, 8000, 12000, True),
        (0, 100, 8000, 12001, False),
        (10000, 10100, 16000, 19999, True),
        (10000, 10100, 16000, 20000, False),
        (10000, 10100, 16000, 20001, False),
        (10000, 10100, 20000, 20000, False),
        (0, 100, 2100, 2099, False),
        (100, 99, 2200, 2300, False),
        (2000, 2100, 1000, 1100, False),
        (-1, 0, 2100, 2200, False),
    )
    for begin, received, reverse, end, ok in bounds:
        t = single()
        t["events"][0].update(start_ms=begin, end_ms=received)
        t["events"][1].update(start_ms=reverse, end_ms=end)
        probe(t, "relative_ok" if ok else "relative_held", ok, ok)

    for leg in (0, 1):
        for field in ("start_ms", "end_ms"):
            value = single()["events"][leg][field]
            for invalid in (None, False, True, str(value), float(value), 2**54):
                t = single()
                t["events"][leg][field] = invalid
                probe(t, "invalid_ms", False, False)
            t = single()
            del t["events"][leg][field]
            probe(t, "invalid_ms", False, False)

    for leg in (0, 1):
        for name in ("expiresAt", "expires_at", "expires_ms", "expiry", "expiration"):
            for value in (None, 0, 50000):
                t = single()
                event = t["events"][leg]
                body = json.loads(event["body"])
                assert name not in body
                body[name] = value
                event["body"] = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
                probe(t, "unsupported_expiry", True, False)

    t = single()
    pin = seal(t)
    for event in t["events"]:
        event["start_ms"] += 1
        event["end_ms"] += 1
    probe(t, "post_seal_shift", False, False, pin)
    # A separately invented control with the same intervals supplies no absolute time either.
    probe(t, "relative_ok", True, True)
    return dict(checks=groups.total(), groups=dict(sorted(groups.items())),
                credited_observations=0, inferred_utc_times=0)
