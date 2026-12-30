"""Monthly target weights for PIP-230. No prices beyond the supplied histories."""
from math import isfinite

NAME = "Stability mix"
SYMBOLS = ("GLD", "IEF", "SPY")


def _move(a, b):
    """Absolute change / midpoint in basis points, half rounded upward."""
    x, y = a.as_integer_ratio()
    z, w = b.as_integer_ratio()
    left, right = x * w, z * y
    denominator = left + right
    return (40000 * abs(left - right) + denominator) // (2 * denominator)


def weights(history):
    """Return target integers, with any unassigned basis points kept in cash."""
    if (type(history) is not dict or len(history) != len(SYMBOLS)
            or any(type(k) is not str or k not in SYMBOLS for k in history)):
        raise ValueError("Three exact symbols required")

    scores = {}
    for symbol in SYMBOLS:
        prices = history[symbol]
        if (type(prices) is not tuple or len(prices) != 13
                or any(type(p) is not float or not isfinite(p) or p <= 0
                       for p in prices)):
            raise ValueError("Thirteen positive finite floats required")
        total = sum(_move(a, b) for a, b in zip(prices, prices[1:]))
        scores[symbol] = max(1200, total)

    # A common denominator makes the remainder ranking exact.
    multiple = scores["GLD"] * scores["IEF"] * scores["SPY"]
    inverse = {s: multiple // scores[s] for s in SYMBOLS}
    scale = sum(inverse.values())
    whole, residual = {}, {}
    for s in SYMBOLS:
        whole[s], residual[s] = divmod(10000 * inverse[s], scale)
    order = sorted(SYMBOLS, key=lambda s: (-residual[s], s))
    for s in order[:10000 - sum(whole.values())]:
        whole[s] += 1

    return {s: min(5000, whole[s]) if history[s][-1] > history[s][0] else 0
            for s in SYMBOLS}
