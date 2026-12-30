"""Independent PIP-229 allocation. Positive weights are integer basis points."""
from math import isfinite

NAME = "Global breadth"
SYMBOLS = ("EEM", "EFA", "GLD", "IEF", "IWM", "SPY")


def _ratio(points):
    """Represent end/start exactly, even when a float division overflows."""
    a, b = points[-1].as_integer_ratio()
    c, d = points[0].as_integer_ratio()
    return a * d, b * c


def weights(history):
    if type(history) is not dict or len(history) != 6:
        raise ValueError("Expected six histories")
    if any(type(symbol) is not str or symbol not in SYMBOLS for symbol in history):
        raise ValueError("Unknown symbol")
    strength = {}
    for symbol, points in history.items():
        if type(points) is not tuple or len(points) != 13:
            raise ValueError("Expected thirteen month ends")
        for v in points:
            if type(v) is not float or not isfinite(v) or v <= 0:
                raise ValueError("Expected a finite positive float")
        if points[-1] > points[-4] and points[-1] > points[0]:
            strength[symbol] = _ratio(points)

    targets = {}
    for left, right in (("EEM", "EFA"), ("IWM", "SPY")):
        if left in strength and right in strength:
            a, b = strength[left]
            c, d = strength[right]
            targets[left if a * d >= b * c else right] = 4000
        elif left in strength or right in strength:
            targets[left if left in strength else right] = 2000

    part = (10000 - sum(targets.values())) // 2
    for hedge in ("GLD", "IEF"):
        if hedge in strength:
            targets[hedge] = part
    return dict(sorted(targets.items()))
