"""PIP-437. Synthetic signed point and basis-point receipt binding checks."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import json


def _changed_points(v):
    """All changes remain below the absolute cap. Only comparison can reject them."""
    x = Decimal(str(v))
    assert x.is_finite() and 0 < x.copy_abs() <= 1
    sign, digits, exponent = x.as_tuple()
    shifted = Decimal((sign, digits, exponent - 2))
    close = Decimal((sign, digits + (0,) * 18 + (1,), exponent - 19))
    assert Fraction(shifted) * 100 == Fraction(x)
    assert close != x and float(close) == float(x)
    yield "sign", format(x.copy_negate(), "f")
    yield "units", format(shifted, "f")
    yield "rounded", format(close, "f")


def _rounding_control():
    # A minimum quote alone cannot reveal which tolerance was requested.
    output, minimum = 1000, 993
    for bps in (73, 74, 75):
        assert abs(minimum * 10000 - output * (10000 - bps)) < 10000
        assert minimum * 10000 >= output * 9925
    return 3


def check(fixture, inspect):
    counts = Counter()

    def verify(packet, kind, expected=False):
        before = deepcopy(packet)
        result = inspect(packet)
        assert before == packet
        assert result["matched"] is expected, kind
        assert type(result["reasons"]) is list and bool(result["reasons"]) != expected
        assert result["trusted"] is result["admissible"] is result["live_authority"] is False
        assert result["verified_trades"] == result["official_credit"] == 0
        assert result["calls"] == result["delay_ms"] == 0
        counts[kind] += 1

    for n in (1, 2, 3):
        verify(fixture(n), "controls", True)
        for index, side in enumerate(("buy", "sale")):
            base = fixture(n)
            leg = base["receipt"][side]
            event = base["trace"]["events"][index]
            raw = json.loads(event["body"], parse_float=Decimal)
            assert Decimal(leg["impact_pp"]) == raw["priceImpact"] == Decimal("0.25")
            assert leg["reported_bps"] == leg["requested_bps"] == event["slip_bps"] == raw["slippageBps"] == 74
            p = fixture(n)
            p["receipt"][side]["impact_pp"] += "000"
            verify(p, "trailing_zero", True)
            for kind, changed in _changed_points(leg["impact_pp"]):
                p = fixture(n)
                p["receipt"][side]["impact_pp"] = changed
                verify(p, "receipt_" + kind)
                # Replace only the direct numeric token without a float round trip.
                p = fixture(n)
                target = p["trace"]["events"][index]
                data = json.loads(target["body"])
                data["priceImpact"] = "numeric_placeholder"
                text = json.dumps(data, separators=(",", ":"))
                assert text.count('"numeric_placeholder"') == 1
                target["body"] = text.replace('"numeric_placeholder"', changed).encode()
                verify(p, "raw_" + kind)
            for invalid in (None, 0.25, "25", "0.25%", "+0.25", "25e-2", "0.25" + "0"*61):
                p = fixture(n)
                p["receipt"][side]["impact_pp"] = invalid
                verify(p, "invalid_impact")
            for field in ("impact_pp", "requested_bps", "reported_bps"):
                p = fixture(n)
                del p["receipt"][side][field]
                verify(p, "missing_detail")
            p = fixture(n)
            target = p["trace"]["events"][index]
            data = json.loads(target["body"])
            del data["priceImpact"]
            data["priceImpactPct"] = "0.0025"
            target["body"] = json.dumps(data).encode()
            verify(p, "legacy_only")
            for key in ("requested_bps", "reported_bps"):
                for wrong in (73, 75, 74.0, "74", None):
                    p = fixture(n)
                    p["receipt"][side][key] = wrong
                    verify(p, key)
            p = fixture(n)
            p["receipt"][side].update(requested_bps=75, reported_bps=75)
            verify(p, "both_bps")
            p = fixture(n)
            p["trace"]["events"][index]["slip_bps"] = 75
            verify(p, "request_only")
            p = fixture(n)
            target = p["trace"]["events"][index]
            data = json.loads(target["body"])
            data["slippageBps"] = 75
            target["body"] = json.dumps(data).encode()
            verify(p, "response_only")
    matches = counts["controls"] + counts["trailing_zero"]
    assert matches == 9 and sum(counts.values()) == 189
    return dict(cases=sum(counts.values()), matches=matches, held=sum(counts.values())-matches,
                groups=dict(counts), compatible_bps_one_minimum=_rounding_control())
