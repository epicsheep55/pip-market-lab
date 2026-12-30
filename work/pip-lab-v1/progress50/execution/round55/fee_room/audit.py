"""PIP-408. Only invented signed percentage-point values. No retained inputs."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction


def _points():
    for sign in ("", "-"):
        for text in ("0", "0.000001", "0.999999", "0.99999999999999999",
                     "1", "1.000000", "1.00000000000000001", "1.0000000000000001",
                     "1.000001", "2.0"):
            value = sign + text
            yield value, abs(Fraction(value)) <= 1


def _boundaries():
    values = list(_points())
    assert len(values) == 20 and sum(ok for _, ok in values) == 12
    assert all((Decimal(v).copy_abs() <= 1) == ok for v, ok in values)
    assert sum(abs(float(v)) <= 1 and not ok for v, ok in values) == 4


def check(fixture, classify):
    _boundaries()
    counts = Counter()
    impacts = {"buy_impact", "sale_impact"}

    def verify(p, expected, category):
        saved = deepcopy(p)
        result = classify(p)
        assert p == saved
        assert result["live_authority"] is False
        assert result["verified_trades"] == result["official_credit"] == 0
        assert result["admissible"] is (expected == "admissible"), (category, result)
        assert type(result["reasons"]) is list
        if expected != "admissible":
            assert result["reasons"]
        if expected is not None:
            assert result["state"] == expected, (category, expected, result)
        else:
            assert result["state"] not in impacts | {"admissible"}, (category, result)
        counts[category] += 1

    for side in ("buy", "sale"):
        for value, allowed in _points():
            p = fixture()
            p[side]["impact_pp"] = value
            state = "admissible" if allowed else side + "_impact"
            verify(p, state, "within" if allowed else "over")
            if not allowed:
                # A verified pre-submission refusal does not require a later sale.
                p[side]["status"] = "impact"
                p["pair_complete"] = False
                if side == "buy":
                    p["sale"] = None
                verify(p, state, "side_specific")
        for sign in ("", "-"):
            for whole, digit, ok in (("0", "9", True), ("1", "0", True), ("1", "0", False)):
                p = fixture()
                field = sign + whole + "." + digit * (62 - len(sign))
                if not ok:
                    field = field[:-1] + "1"
                assert len(field) == 64 and (abs(Fraction(field)) <= 1) == ok
                p[side]["impact_pp"] = field
                verify(p, "admissible" if ok else side + "_impact", "length_boundary")
                p[side]["impact_pp"] += "0"
                verify(p, None, "too_long")
        for value in ("+1.02", "1.01e0", " -1.01", "1.01\n", "NaN", "Infinity", "−1.2",
                      "1,02", "1.2%", "", None, False, True, 1, -2, 1.02, [], {}):
            p = fixture()
            p[side]["impact_pp"] = value
            verify(p, None, "malformed")
        for status in ("impact", "rejected", "unavailable"):
            for missing in ("absent", "null", "inside"):
                p = fixture()
                p[side]["status"] = status
                if missing == "absent":
                    del p[side]["impact_pp"]
                elif missing == "null":
                    p[side]["impact_pp"] = None
                verify(p, None, "label_without_excess")
    for buy in ("-1", "1"):
        for sale in ("-1", "1"):
            p = fixture()
            p["buy"]["impact_pp"], p["sale"]["impact_pp"] = buy, sale
            verify(p, "admissible", "sign_combinations")
    return dict(cases=sum(counts.values()), groups=dict(counts), float_hidden_per_side=4,
                verified_trades=0, official_credit=0, live_authority=False)
