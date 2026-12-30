"""PIP-235. Exact ratios of the thirteen supplied month-end prices."""
from math import isfinite

NAME = "Downside resilience"
SYMBOLS = ("COST", "JNJ", "JPM", "KO", "SPY", "WMT", "XOM")


def _units(values):
    # Every binary float denominator is a power of two. A common denominator
    # per ticker gives integers whose ratios remain exact, even at extremes.
    if type(values) is not tuple or len(values) != 13:
        raise ValueError("Expected thirteen month ends")
    if not all(type(x) is float and isfinite(x) and x > 0 for x in values):
        raise ValueError("Invalid month-end price")
    parts = [x.as_integer_ratio() for x in values]
    scale = max(d for _, d in parts)
    return [n * (scale // d) for n, d in parts]


def _retention(series):
    peak = series[0]
    low, high = 1, 1
    for value in series:
        peak = max(peak, value)
        if value * high < peak * low:
            low, high = value, peak
    return low, high


def _before(a, b):
    difference = a[0] * b[1] - b[0] * a[1]
    if difference:
        return difference > 0
    if a[2] != b[2]:
        return a[2] > b[2]
    return a[3] < b[3]


def weights(history):
    """Return target basis points. All unallocated basis points stay in cash."""
    if (type(history) is not dict or any(type(k) is not str for k in history)
            or sorted(history) != list(SYMBOLS)):
        raise ValueError("Expected all seven symbols exactly once")
    data = {name: _units(history[name]) for name in SYMBOLS}
    market = data["SPY"]
    floor, top = _retention(market)
    down = [i for i in range(1, 13) if market[i] < market[i - 1]]
    ranked = []
    for name, series in data.items():
        if name == "SPY" or series[-1] <= series[0]:
            continue
        low, high = _retention(series)
        if low * top <= high * floor:
            continue
        wins = sum(series[i] * market[i - 1] > series[i - 1] * market[i]
                   for i in down)
        if wins * 2 <= len(down):
            continue
        entry = (low, high, wins, name)
        pos = next((i for i, old in enumerate(ranked) if _before(entry, old)),
                   len(ranked))
        ranked.insert(pos, entry)
    result = {name: 1000 for _, _, _, name in ranked[:3]}
    if market[-1] > market[0]:
        result["SPY"] = 10000 - sum(result.values())
    return result
