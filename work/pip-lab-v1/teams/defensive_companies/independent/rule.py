"""PIP-235. Exact pairwise loss and ordinal selection on supplied month ends."""
from math import isfinite


NAME = "Downside resilience"
SYMBOLS = ("COST", "JNJ", "JPM", "KO", "SPY", "WMT", "XOM")


def _units(row):
    if type(row) is not tuple or len(row) != 13:
        raise ValueError("Requires thirteen completed month ends")
    if any(type(x) is not float or x <= 0 or not isfinite(x) for x in row):
        raise ValueError("Requires positive finite floats")
    ratios = tuple(x.as_integer_ratio() for x in row)
    # Native floats have power-of-two denominators even in the subnormal range.
    denominator = max(q for _, q in ratios)
    return tuple(p * (denominator // q) for p, q in ratios)


def _loss(prices):
    numerator, denominator = 0, 1
    for k, origin in enumerate(prices):
        for later in prices[k:]:
            loss = origin - later
            if loss * denominator > numerator * origin:
                numerator, denominator = loss, origin
    return numerator, denominator


def _precedes(left, right):
    loss, basis, wins, ticker = left
    other_loss, other_basis, other_wins, other_ticker = right
    return ((loss * other_basis, -wins, ticker)
            < (other_loss * basis, -other_wins, other_ticker))


def weights(history):
    if (type(history) is not dict or any(type(k) is not str for k in history)
            or tuple(sorted(history)) != SYMBOLS):
        raise ValueError("Unexpected symbols")
    rows = {s: _units(history[s]) for s in SYMBOLS}
    market = rows.pop("SPY")
    falls = [i for i in range(1, 13) if market[i] < market[i - 1]]
    base_loss, base_origin = _loss(market)
    selected = []
    for symbol, company in rows.items():
        loss, origin = _loss(company)
        if company[-1] <= company[0] or loss * base_origin >= base_loss * origin:
            continue
        wins = sum(company[i] * market[i - 1] > market[i] * company[i - 1]
                   for i in falls)
        if 2 * wins <= len(falls):
            continue
        rank = (loss, origin, wins, symbol)
        where = sum(_precedes(existing, rank) for existing in selected)
        selected.insert(where, rank)
        selected = selected[:3]
    target = {symbol: 1000 for _, _, _, symbol in selected}
    if market[-1] > market[0]:
        target["SPY"] = 10000 - 1000 * len(selected)
    return target
