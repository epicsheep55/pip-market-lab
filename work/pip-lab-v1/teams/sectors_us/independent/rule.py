"""Independent monthly allocation for the PIP-228 research comparison."""
import decimal
import math

NAME = "Four sector leaders"
SYMBOLS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")


def weights(history):
    """Count competitors that win an exact ratio comparison or an alphabetical tie."""
    if (type(history) is not dict or len(history) != len(SYMBOLS)
            or any(type(k) is not str or k not in SYMBOLS for k in history)):
        raise ValueError("Expected exactly nine sector symbols")
    eligible = {}
    for symbol in SYMBOLS:
        prices = history[symbol]
        if (type(prices) is not tuple or len(prices) != 13
                or not all(type(x) is float and math.isfinite(x) and x > 0 for x in prices)):
            raise ValueError("Expected thirteen finite positive floats")
        if prices[0] < min(prices[11], prices[12]):
            eligible[symbol] = (decimal.Decimal.from_float(prices[0]),
                                decimal.Decimal.from_float(prices[11]))

    # A binary64 value has an exact decimal coefficient of at most 767 digits.
    # Two factors require at most 1534, including subnormal inputs.
    arithmetic = decimal.Context(prec=1600, Emin=-9999, Emax=9999, flags=[], clamp=0,
                                 rounding=decimal.ROUND_HALF_EVEN,
                                 traps=[decimal.Inexact, decimal.InvalidOperation,
                                        decimal.Overflow, decimal.Underflow])
    order = {}
    for name, (base, end) in eligible.items():
        better = 0
        for other, (denominator, numerator) in eligible.items():
            left = arithmetic.multiply(numerator, base)
            right = arithmetic.multiply(end, denominator)
            if left > right or (left == right and other < name):
                better += 1
        if better < 4:
            order[better] = name
    return {order[i]: 2500 for i in range(len(order))}
