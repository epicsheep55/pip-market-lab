"""Fixed-lot USDC sensitivity. All amounts are exact microdollars at fixed SOL.

Only the best opening mark is inverted. An open interval cannot establish a
route, sizing decision, admissible order or price. The separate inclusive
floor and paid-cap checks use the unchanged raw lot and exclude reservations.
"""
from fractions import Fraction


_LOW = Fraction(995, 1000)
_HIGH = Fraction(1005, 1000)


def evaluate(c):
    principal = Fraction(c["principal"])
    if principal <= 0:
        raise ValueError("a positive fixed principal is required")
    unit = Fraction(c["sol"]) / 1000
    extras = (c["rent"] + c["entry"]) * unit
    sale_fee = c["exit"] * unit
    max_mark = principal * 97 / 100
    stop_principal = principal * 85 / 100
    margin = max_mark - sale_fee - stop_principal - extras * 85 / 100
    # Below par only proceeds fall. Above par only principal debit rises.
    # Nonpositive margin reverses or collapses the two strict bounds.
    lower = 1 - margin / max_mark
    upper = 1 + margin / stop_principal

    # Inclusive, separate necessary checks from archived admission.py:375–387.
    # A below-par rate cannot reduce the paid principal below its raw amount.
    floor_lower = c["floor"] / principal
    paid_cap_upper = (c["cap"] - extras) / principal
    return {
        "lower": lower,
        "upper": upper,
        "par_margin": margin,
        "par_possible": margin > 0,
        "all_band": lower < _LOW and upper > _HIGH,
        "any_band": max(lower, _LOW) < min(upper, _HIGH),
        "floor_lower": floor_lower,
        "paid_cap_upper": paid_cap_upper,
        "floor_cap_any_band": floor_lower <= 1 <= paid_cap_upper,
    }


def tests():
    """Check inverse boundaries against forward marks without saved cases."""
    base = dict(principal=400_000, sol=Fraction(40), rent=150_000, entry=50_000,
                exit=50_000, floor=400_000, cap=800_000)
    count = 0

    def verify(ok, label):
        nonlocal count
        if not ok:
            raise AssertionError(label)
        count += 1

    reference = evaluate(base)
    verify(reference["lower"] == Fraction(436, 485), "hand lower")
    verify(reference["upper"] == Fraction(474, 425), "hand upper")
    verify(reference["par_margin"] == 39_200, "hand margin")
    verify(reference["floor_lower"] == 1 and reference["paid_cap_upper"] == Fraction(99, 50),
           "independent floor and cap")

    step = Fraction(1, 1_000_000)
    # On this fixture entry extras are 200 * SOL and the sale allowance is
    # 50 * SOL. Par margin is 48,000 - 220 * SOL. The band ends consume
    # 1,940 and 1,700 microdollars respectively.
    for margin in (-1, 0, 1, 1699, 1700, 1701, 1939, 1940, 1941):
        sol = Fraction(48_000 - margin, 220)
        result = evaluate(dict(base, sol=sol))
        lo, hi = result["lower"], result["upper"]
        verify(result["par_margin"] == margin, ("par", margin))
        verify(result["par_possible"] == result["any_band"] == (margin > 0), ("any", margin))
        verify(result["all_band"] == (margin > 1940), ("all", margin))
        for rate in (_LOW, _HIGH, Fraction(1), lo - step, lo, lo + step, hi - step, hi, hi + step):
            debit = 400_000 * max(rate, 1) + 200 * sol
            net_mark = 388_000 * min(rate, 1) - 50 * sol
            verify((100 * net_mark > 85 * debit) == (lo < rate < hi), (margin, rate))

    # The weak bounds can coincide at par even when the opening mark fails.
    for offset in (-1, 0, 1):
        result = evaluate(dict(base, sol=Fraction(250), rent=1_550_000 + offset))
        verify(result["floor_cap_any_band"] == (offset <= 0), ("paid cap", offset))
        verify(not result["any_band"], ("separate mark", offset))
    verify(not evaluate(dict(base, principal=399_999))["floor_cap_any_band"], "raw floor")
    return count
