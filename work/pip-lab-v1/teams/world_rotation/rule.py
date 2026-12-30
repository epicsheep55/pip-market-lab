"""PIP-229 monthly targets. Invalid data never silently becomes a cash signal."""

import math

NAME = "Global breadth"
SYMBOLS = ("EEM", "EFA", "GLD", "IEF", "IWM", "SPY")


def _annual_ratio(series):
    """Exact numerator and denominator for the ratio of the two input floats."""
    end_n, end_d = series[-1].as_integer_ratio()
    start_n, start_d = series[0].as_integer_ratio()
    return end_n * start_d, end_d * start_n


def weights(history):
    """Choose qualifying regional leaders, then allocate remaining capital."""
    if (type(history) is not dict or any(type(k) is not str for k in history)
            or tuple(sorted(history)) != SYMBOLS):
        raise ValueError("Six exact ticker keys required")
    eligible = set()
    for symbol in SYMBOLS:
        values = history[symbol]
        if (type(values) is not tuple or len(values) != 13
                or any(type(x) is not float or not math.isfinite(x) or x <= 0
                       for x in values)):
            raise ValueError("Each history requires thirteen positive finite floats")
        if values[12] > max(values[0], values[9]):
            eligible.add(symbol)

    areas = {}
    for pair in (("IWM", "SPY"), ("EEM", "EFA")):
        choices = [symbol for symbol in pair if symbol in eligible]
        if not choices:
            continue
        first = choices[0]
        if len(choices) == 2:
            second = choices[1]
            n1, d1 = _annual_ratio(history[first])
            n2, d2 = _annual_ratio(history[second])
            if n2 * d1 > n1 * d2:  # Exact ties stay with the earlier ticker.
                first = second
        areas[first] = 2000 * len(choices)

    half = (10000 - sum(areas.values())) // 2
    for symbol in ("GLD", "IEF"):
        if symbol in eligible:
            areas[symbol] = half
    return {symbol: areas[symbol] for symbol in SYMBOLS if symbol in areas}
