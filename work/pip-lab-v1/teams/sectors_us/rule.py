"""PIP-228. Monthly sector allocation from completed month ends."""
from math import isfinite

NAME = "Four sector leaders"
SYMBOLS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")


def weights(history):
    """Hold up to four profitable sector trends, leaving unused quarters in cash."""
    if (type(history) is not dict or any(type(k) is not str for k in history)
            or tuple(sorted(history)) != SYMBOLS):
        raise ValueError("Expected the nine specified sector funds")

    # Insertion order within an exact tie is alphabetical. Keep the fractions
    # as integer pairs to preserve exact ranking at the limits of binary64.
    leaders = []
    for ticker in SYMBOLS:
        series = history[ticker]
        if (type(series) is not tuple or len(series) != 13
                or any(type(x) is not float or not isfinite(x) or x <= 0 for x in series)):
            raise ValueError("Each sector needs 13 positive, finite monthly prices")
        if series[11] <= series[0] or series[12] <= series[0]:
            continue
        n1, d1 = series[11].as_integer_ratio()
        n0, d0 = series[0].as_integer_ratio()
        n, d = n1 * d0, d1 * n0
        i = 0
        while i < len(leaders) and n * leaders[i][1] <= leaders[i][0] * d:
            i += 1
        leaders.insert(i, (n, d, ticker))
        if len(leaders) > 4:
            leaders.pop()
    return {ticker: 2500 for _, _, ticker in leaders}
