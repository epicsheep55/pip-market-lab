"""PIP-395. Compare each coin's rise frequency across its own peer-defined hours."""
from decimal import Decimal
from fractions import Fraction

SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def evaluate(history):
    if not isinstance(history, dict) or set(history) != set(SYMS):
        raise ValueError("Expected all seven symbols")
    for seq in history.values():
        if not isinstance(seq, (tuple, list)) or len(seq) != 168:
            raise ValueError("Expected 168 completed hourly closes")
        if any(not isinstance(x, Decimal) or not x.is_finite() or x <= 0 for x in seq):
            raise ValueError("Invalid close")
    rising = sum(seq[-1] > seq[-25] for seq in history.values())
    falls = [{s for s in SYMS if history[s][i] < history[s][i-1]} for i in range(-24, 0)]
    counts = {}
    scores = {}
    for s in SYMS:
        w = a = b = 0
        for i, down in enumerate(falls, -24):
            up = history[s][i] > history[s][i-1]
            if len(down - {s}) >= 4:
                w += 1
                a += up
            else:
                b += up
        counts[s] = f"{w}/{a}/{b}"
        if 0 < w < 24:
            scores[s] = Fraction(a, w) - Fraction(b, 24-w)
    top = max(scores.values(), default=None)
    tied = [s for s in scores if scores[s] == top]
    winner = tied[0] if rising >= 4 and len(tied) == 1 and top > 0 else ""
    maximum = "" if top is None else f"{top.numerator}/{top.denominator}"
    return dict(rising=rising, **counts, maximum=maximum, ties=len(tied), winner=winner)
