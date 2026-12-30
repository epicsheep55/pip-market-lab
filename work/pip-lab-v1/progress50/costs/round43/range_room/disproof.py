"""Synthetic counterexamples to the 95% test as a guarantee of recovered cash.

See ../../round35/separation/sale.py for the inclusive inequality and
../../round31/churn/screen.py for the distinction between supplied charges
and scanner allowances. Here buy and sell are supplied whole micro-units
at par, with no further rounding. Held is still tied up, with no refund
credited. A cash shortfall can include held funds, not just trading losses.
The test says nothing about actual quotes, admission or execution.
"""


def witnesses(principal, buy, sell, held):
    """Return whole-unit gross thresholds and positive cash shortfalls.

    The lowest passing gross is fees + principal - floor(principal / 20).
    All passing losses run from that amount through break_even - 1. The
    interval may be empty. Keep the failed neighbor even in that case.
    """
    if any(type(x) is not int or x < 0 for x in (principal, buy, sell, held)) or not principal:
        raise ValueError("Positive principal and nonnegative whole charges required")
    fees = buy + sell
    minimum = fees + principal - principal // 20
    break_even = fees + principal + held
    nearest = break_even - 1
    below = minimum - 1
    return dict(
        break_even=break_even,
        nearest=nearest,
        nearest_passes=nearest >= minimum,
        nearest_loss=break_even - nearest,
        minimum=minimum,
        minimum_loss=break_even - minimum,
        below_minimum=below,
        below_minimum_loss=break_even - below,
        below_minimum_passes=below >= minimum,
        passing_loss_count=break_even - minimum,
    )


def tests():
    """Count complete synthetic threshold comparisons against the forward rule."""
    from json import dumps, loads

    cases = (
        # principal, buy, sell, held, lowest passing, break even, passing losses
        (1, 0, 0, 0, 1, 1, 0),
        (1, 0, 0, 1, 1, 2, 1),
        (19, 0, 0, 0, 19, 19, 0),
        (20, 0, 0, 0, 19, 20, 1),
        (21, 2, 3, 0, 25, 26, 1),
        (39, 5, 0, 2, 43, 46, 3),
        (40, 0, 3, 2, 41, 45, 4),
        (500_000, 3_000, 3_000, 0, 481_000, 506_000, 25_000),
        (500_001, 3_000, 700, 47_100, 478_701, 550_801, 72_100),
    )
    for p, b, s, h, least, even, count in cases:
        result = witnesses(p, b, s, h)
        assert loads(dumps(result)) == result
        assert result["break_even"] == even
        assert result["passing_loss_count"] == count
        assert result["minimum"] == least
        assert result["minimum_loss"] == count
        assert result["below_minimum_passes"] is False
        assert result["nearest_passes"] is (count > 0)
        for label, gross, passes in (
            ("nearest", even - 1, count > 0),
            ("minimum", least, True),
            ("below_minimum", least - 1, False),
        ):
            assert result[label] == gross
            assert (100 * (gross - b - s) >= 95 * p) is passes
            assert result[label + "_loss"] == (p + b + h) - (gross - s)
        assert result["nearest_loss"] == 1
        assert even - s == p + b + h
    return len(cases)
