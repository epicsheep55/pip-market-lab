"""Independent monthly company targets. No data access."""
from math import isfinite

NAME = "Company strength"
SYMBOLS = ("GOOGL", "NVDA", "SPY")


def _atoms(x):
    """Represent an exact float as a count of the smallest binary64 units."""
    n, d = x.as_integer_ratio()
    return n << (1075 - d.bit_length())


def weights(history):
    if type(history) is not dict or len(history) != 3:
        raise ValueError("Three histories required")
    pairs = {}
    for asset, series in history.items():
        if type(asset) is not str or asset not in SYMBOLS:
            raise ValueError("Unrecognized key")
        if type(series) is not tuple or len(series) != 13:
            raise ValueError("Expected a 13-price tuple")
        for p in series:
            if type(p) is not float or not isfinite(p) or p <= 0:
                raise ValueError("Expected a finite positive float")
        pairs[asset] = (_atoms(series[0]), _atoms(series[-1]))

    start, end = pairs["SPY"]
    hurdle = max(start, end)
    result = {"SPY": 10000}
    for symbol in SYMBOLS[:2]:
        first, last = pairs[symbol]
        if last * start > first * hurdle:
            result[symbol] = 1000
            result["SPY"] -= 1000
    return result
