"""Offline comparisons from staged live/admission.py:375-399 and
core/portfolio.py:249. These controls cannot establish funded eligibility.

Invented par case, with a six-decimal asset priced at one dollar. Its raw
purchase minimum happens to equal its worst mark in microdollars. All fees
and rent are already expressed in microdollars. No real conversion, balance,
entry cap, route, actual portfolio value or execution is evaluated.
"""


def _hard_stop(value100: int, cost: int) -> bool:
    # Compare a supplied position value in hundredths of a microdollar.
    return value100 <= 85 * cost


def _checks(p: int, minimum: int, reverse: int, fee: int, rent: int, sale_cap: int) -> dict:
    if any(type(x) is not int or not 0 < x < 2**64 for x in (minimum, reverse)):
        raise ValueError("Both raw minima must be positive and below 2**64")
    cost = p + fee + rent
    # Keep hundredths of a microdollar through both comparisons. The
    # opening mark limits the return independently of the 95% cost check.
    mark100 = min(100 * minimum, 97 * p, 100 * reverse)
    net100 = mark100 - 100 * sale_cap
    return {
        "cost": cost,
        "passes95": 100 * (reverse - fee - sale_cap) >= 95 * p,
        "opening": net100 > 85 * cost,
        "net100": net100,
    }


def tests() -> int:
    count = 0
    # At 515000 return, recovery after two charges is exactly 475000.
    # Cost including entry and rent is 540000. Its 85% value is 459000.
    for d in (-1, 0, 1):
        x = _checks(500_000, 479_001, 515_000 + d, 20_000, 20_000, 20_000)
        assert x["passes95"] is (d >= 0) and x["opening"]
        count += 1
        x = _checks(500_000, 479_000 + d, 515_000, 20_000, 20_000, 20_000)
        assert x["cost"] == 540_000 and x["net100"] == 100 * (459_000 + d)
        assert x["passes95"] and x["opening"] is (d > 0)
        # A separate position at that same value hits the stop at equality.
        assert _hard_stop(100 * (459_000 + d), 540_000) is (d <= 0)
        count += 1

    # Even a high reverse cannot improve a mark capped at 485000. Using
    # the uncapped purchase minimum would incorrectly clear the opening test.
    for reverse in (600_000, 900_000):
        x = _checks(500_000, 500_000, reverse, 20_000, 30_000, 20_000)
        assert x["passes95"] and not x["opening"]
        assert x["net100"] == 100 * 465_000 < 85 * x["cost"] < 100 * 480_000
        count += 1

    # Unequal charges keep entry cost and the sale allowance distinguishable.
    for d in (-1, 0):
        x = _checks(500_000, 479_000, 505_000 + d, 10_000, 30_000, 20_000)
        assert x["passes95"] is (d == 0)
        assert x["cost"] == 540_000 and x["net100"] == 45_900_000 and not x["opening"]
        count += 1

    # A nonintegral 97% mark must survive until comparison.
    x = _checks(500_001, 500_001, 600_000, 20_000, 27_058, 20_000)
    assert x["net100"] == 46_500_097 and 85 * x["cost"] == 46_500_015
    assert x["opening"] and not _hard_stop(x["net100"], x["cost"])
    count += 1
    for minimum, reverse in ((0, 515_000), (2**64, 515_000), (479_000, 0), (479_000, 2**64)):
        try:
            _checks(500_000, minimum, reverse, 20_000, 20_000, 20_000)
        except ValueError:
            count += 1
        else:
            raise AssertionError((minimum, reverse))
    return count
