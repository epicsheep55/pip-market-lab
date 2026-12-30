"""PIP-371. Exact squared simple returns over the last 24 hourly intervals."""
from decimal import Decimal
from fractions import Fraction

SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def parts(value):
    # Keep the power of ten separate so common price scales cancel.
    _, digits, exponent = value.as_tuple()
    return int(Decimal((0, digits, 0))), exponent


def squared_moves(prices):
    previous, prior_power = parts(prices[-25])
    total = Fraction(0)
    for price in prices[-24:]:
        current, power = parts(price)
        shift = power - prior_power
        top = current * 10 ** max(shift, 0)
        bottom = previous * 10 ** max(-shift, 0)
        total += Fraction((top - bottom) ** 2, bottom ** 2)
        previous, prior_power = current, power
    return total


def evaluate(history):
    if not isinstance(history, dict) or set(history) != set(SYMS):
        raise ValueError("Expected the seven original symbols")
    sums = {}
    risers = 0
    for symbol in SYMS:
        prices = history[symbol]
        if not isinstance(prices, (tuple, list)) or len(prices) != 168:
            raise ValueError("Expected 168 hourly closes")
        if any(not isinstance(x, Decimal) or not x.is_finite() or x <= 0 for x in prices):
            raise ValueError("Invalid close")
        risers += prices[-1] > prices[-25]
        sums[symbol] = squared_moves(prices)
    low = min(sums.values())
    owners = [name for name in sums if sums[name] == low]
    selected = owners[0] if risers >= 4 and len(owners) == 1 else ""
    return dict(risers=risers, minimum_numerator=low.numerator,
                minimum_denominator=low.denominator, ties=len(owners), symbol=selected)
