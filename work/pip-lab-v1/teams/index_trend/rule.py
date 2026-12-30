"""Return a monthly SPY target using completed month ends only."""

from math import isfinite

NAME = "S&P 500 trend"
SYMBOLS = ("SPY",)


def weights(history):
    """Target SPY strictly above its ten-month average, otherwise cash."""
    if type(history) is not dict or len(history) != 1:
        raise ValueError("Expected a single SPY series")
    symbol = next(iter(history))
    if type(symbol) is not str or symbol != "SPY":
        raise ValueError("Expected the SPY ticker")
    closes = history[symbol]
    if type(closes) is not tuple or len(closes) != 13:
        raise ValueError("Expected thirteen completed month ends")
    if any(type(x) is not float or not isfinite(x) or x <= 0 for x in closes):
        raise ValueError("Every close must be a positive finite float")

    # Convert the last ten prices to exact common units. All denominators are
    # powers of two, so the greatest denominator is divisible by every other.
    ratios = [x.as_integer_ratio() for x in closes[-10:]]
    scale = max(d for _, d in ratios)
    units = [n * (scale // d) for n, d in ratios]
    return {"SPY": 10000} if 10 * units[-1] > sum(units) else {}
