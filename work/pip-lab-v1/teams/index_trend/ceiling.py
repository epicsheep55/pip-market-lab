"""Impossible foresight for one long-only SPY allocation. Never a signal."""
from fractions import Fraction
from math import isfinite


def _validate(closes, single):
    if type(closes) is not tuple or len(closes) < 13 or (single and len(closes) != 13):
        raise ValueError("Expected complete month-end intervals")
    if any(type(x) is not float or not isfinite(x) or x <= 0 for x in closes):
        raise ValueError("Every endpoint must be a positive finite float")


def _maximum(points):
    result = Fraction(40000)
    for left, right in zip(points, points[1:]):
        if right > left:
            result *= Fraction(right) / Fraction(left)
    return result


def upper_bound(closes):
    """Exact USD ceiling for 12 intervals. Dates must be validated upstream."""
    _validate(closes, True)
    return _maximum(closes)


def rolling(closes):
    """Exact USD ceilings for all overlapping years, each starting at $40,000."""
    _validate(closes, False)
    return tuple(_maximum(closes[i:i + 13]) for i in range(len(closes) - 12))
