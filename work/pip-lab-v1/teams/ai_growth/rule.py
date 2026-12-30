"""PIP-227. Independent of the portfolio engine and all external data."""

from math import isfinite

NAME = "Company strength"
SYMBOLS = ("GOOGL", "NVDA", "SPY")


def _growth(path):
    """Exact endpoint growth factor for positive floats as an integer ratio."""
    first_num, first_den = path[0].as_integer_ratio()
    last_num, last_den = path[-1].as_integer_ratio()
    return last_num * first_den, last_den * first_num


def weights(history):
    """Buy each direct sleeve only if its trailing year beats cash and SPY."""
    if type(history) is not dict or len(history) != len(SYMBOLS):
        raise ValueError("Three complete series required")
    if any(type(key) is not str or key not in SYMBOLS for key in history):
        raise ValueError("Expected GOOGL, NVDA and SPY")
    for path in history.values():
        if type(path) is not tuple or len(path) != 13:
            raise ValueError("Thirteen month ends required")
        if any(type(x) is not float or not isfinite(x) or x <= 0 for x in path):
            raise ValueError("Price must be a positive finite float")
    ref_num, ref_den = _growth(history["SPY"])
    target = {}
    for symbol in SYMBOLS[:2]:
        num, den = _growth(history[symbol])
        if num > den and num * ref_den > ref_num * den:
            target[symbol] = 1000
    target["SPY"] = 10000 - 1000 * len(target)
    return target
