"""PIP-359 nomination using only the prior seven complete days of closes."""
from decimal import Context, Decimal, Inexact, localcontext

SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def scientific(value):
    digits = value.as_tuple().digits
    return value.adjusted(), Decimal((0, digits, 1 - len(digits)))


def product(a, b):
    # Keep exponents as integers. Only factors between 1 and 10 are multiplied.
    shift, mantissa = scientific(a[1] * b[1])
    return a[0] + b[0] + shift, mantissa


def rank(prices):
    # Positive denominators preserve order. Allow all digits from both factors.
    points = {i: scientific(prices[-i]) for i in range(1, 152, 6)}
    width = max(len(x[1].as_tuple().digits) for x in points.values())
    with localcontext(Context(prec=2 * width)) as ctx:
        ctx.traps[Inexact] = True
        return sum(product(points[i], points[7]) <= product(points[1], points[i + 6])
                   for i in range(7, 146, 6))


def evaluate(history):
    if not isinstance(history, dict) or set(history) != set(SYMS):
        raise ValueError("Expected exactly seven assets")
    risers = 0
    ranks = {}
    for s in SYMS:
        p = history[s]
        if not isinstance(p, (tuple, list)) or len(p) != 168:
            raise ValueError("Expected exactly 168 hourly closes")
        if any(not isinstance(x, Decimal) or not x.is_finite() or x <= 0 for x in p):
            raise ValueError("Nonpositive or invalid close")
        risers += p[-1] > p[-25]
        if p[-1] < p[-7]:
            ranks[s] = rank(p)
    lowest = min(ranks.values(), default="")
    tied = [s for s in ranks if ranks[s] == lowest]
    symbol = tied[0] if risers >= 4 and len(tied) == 1 else ""
    return dict(risers=risers, decliners=len(ranks), lowest=lowest, ties=len(tied), symbol=symbol)
