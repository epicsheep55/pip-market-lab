"""PIP-226 reviewer. Strict ten-month test on exact binary64 values."""
from decimal import Context, Decimal
from math import isfinite

NAME = "S&P 500 trend"
SYMBOLS = ("SPY",)


def weights(history):
    if type(history) is not dict or len(history) != 1:
        raise ValueError("one market required")
    key, = history
    if type(key) is not str or key != "SPY":
        raise ValueError("expected SPY")
    closes = history[key]
    if type(closes) is not tuple or len(closes) != 13:
        raise ValueError("expected thirteen monthly closes")
    if any(type(x) is not float or not isfinite(x) or x <= 0.0 for x in closes):
        raise ValueError("expected finite positive floats")

    # A positive binary64 spans at most 309 whole and 1074 fractional digits.
    # Summing ten values adds at most one whole digit. No rounding is needed.
    ctx = Context(prec=1400, Emin=-2000, Emax=2000)
    total = Decimal(0)
    for close in closes[-10:]:
        total = ctx.add(total, Decimal.from_float(close))
    average = ctx.divide(total, Decimal(10))
    return {"SPY": 10000} if Decimal.from_float(closes[-1]) > average else {}
