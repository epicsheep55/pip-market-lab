"""Synthetic raw-quantity compatibility. No input or output files, identifiers or archived bodies."""
from collections import Counter
from fractions import Fraction
import json


def _wire(q):
    return json.dumps(q, separators=(",", ":"), allow_nan=False).encode("ascii")


def _input(t, index, value):
    event = t["events"][index]
    q = json.loads(event["body"])
    q["inAmount"] = q["routePlan"][0]["swapInfo"]["inAmount"] = str(value)
    event.update(raw=value, body=_wire(q))


def _change(t, side, reported, out, floor):
    c = t["candidates"][-1]
    event = t["events"][c[side]]
    assert event["slip_bps"] == 74
    q = json.loads(event["body"])
    q["outAmount"] = q["routePlan"][-1]["swapInfo"]["outAmount"] = str(out)
    q.update(slippageBps=reported, otherAmountThreshold=str(floor))
    event["body"] = _wire(q)
    if side == "buy":
        c["tokens"] = floor
        _input(t, c["sale"], floor)
    else:
        c["back"] = floor


def _verdict(bps, out, floor):
    # PIP-394: declared movement may differ from expected by less than one atom.
    old = (0 <= bps <= 75 and 1 <= floor <= out < 2**64 and
           Fraction(floor, out) >= Fraction(397, 400) and
           abs(floor - Fraction(out * (10000-bps), 10000)) < 1)
    # PIP-408 applies the requested 74-bp floor without that rounding allowance.
    return old, old and Fraction(floor, out) >= Fraction(4963, 5000)


def check(fixture, seal, adapt):
    counts = Counter()

    def probe(t, group, kept, body_ok):
        result = adapt(t, seal(t))
        assert result["calls"] == result["delay_ms"] == 0
        assert result["official_credit"] == result["verified_trades"] == 0
        assert result["live_authority"] is result["admissible"] is False
        if result["rows"]:
            assert len(result["rows"]) == len(t["candidates"])
            row = result["rows"][-1]
            assert row["kept"] is kept and row["body_ok"] is body_ok, group
            assert row["state"] in ("unavailable", "pair_incomplete", "provisional")
            assert type(row["reasons"]) is list and row["reasons"]
            if body_ok:
                c = t["candidates"][-1]
                assert row["amounts"] == {"principal":"500000", "units":str(c["tokens"]),
                                          "back":str(c["back"])}
                assert row["state"] == "provisional"
            else:
                assert not row.get("amounts")
        else:
            assert not kept and not body_ok
        counts[group] += 1

    probe(fixture(), "unchanged", True, True)
    for side in ("buy", "sale"):
        for reason, bps, out, floor in (
            ("reported_75", 75, 10000, 9925),
            ("fractional_floor", 74, 10001, 9926),
            ("fractional_ceiling", 74, 10001, 9927),
            ("exact_74", 74, 10000, 9926),
            ("full_atom_gap", 74, 10000, 9925),
            ("reported_over_limit", 76, 10000, 9924),
            ("one_unit", 74, 1, 1),
            ("uint64_high", 74, 2**64-1, 18310238167564100934),
            ("uint64_overflow", 74, 2**64, 18310238167564100935)):
            t = fixture()
            _change(t, side, bps, out, floor)
            probe(t, reason, *_verdict(bps, out, floor))

        for field in ("inAmount", "outAmount", "otherAmountThreshold"):
            for malformed in (0, 1, True, 1.0, None, "0", "01", "1e3", "+1", "１２", str(2**64)):
                t = fixture()
                c = t["candidates"][-1]
                event = t["events"][c[side]]
                q = json.loads(event["body"])
                # Preserve nominal value for spelling/type checks when possible.
                v = q[field]
                q[field] = (int(v) if type(malformed) is int and malformed == 1 else
                            float(v) if type(malformed) is float else
                            "0"+v if malformed == "01" else malformed)
                event["body"] = _wire(q)
                probe(t, "malformed_raw", False, False)

        for request in (75, 74.0, True):
            t = fixture()
            c = t["candidates"][-1]
            t["events"][c[side]]["slip_bps"] = request
            probe(t, "bad_requested_profile", False, False)

    for key, amount in (("principal",499999), ("principal",500001), ("tokens",992599),
                        ("tokens",992601), ("tokens",1000000), ("tokens",993)):
        t = fixture()
        c = t["candidates"][-1]
        c[key] = amount
        _input(t, c["buy" if key == "principal" else "sale"], amount)
        probe(t, "wrong_entry_or_lot", False, False)
    for key, value in (("principal",500000.0), ("tokens",True), ("back",486374.0)):
        t = fixture()
        t["candidates"][-1][key] = value
        probe(t, "wrong_receipt_type", False, False)
    return dict(checks=sum(counts.values()), groups=dict(counts),
                stricter_holds=counts["reported_75"]+counts["fractional_floor"],
                admissible=0, live_authority=False, verified_trades=0)
