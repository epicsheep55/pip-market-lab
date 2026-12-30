"""PIP-388. Rank rises during broadly declining hours, before checking admission."""
from decimal import Decimal

SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def evaluate(history):
    if not isinstance(history, dict) or set(history) != set(SYMS):
        raise ValueError("Expected the original seven symbols")
    for prices in history.values():
        if not isinstance(prices, (tuple, list)) or len(prices) != 168:
            raise ValueError("Expected 168 complete hourly closes")
        if any(not isinstance(x, Decimal) or not x.is_finite() or x <= 0 for x in prices):
            raise ValueError("Invalid close")
    rising = sum(history[s][-1] > history[s][-25] for s in SYMS)
    points = dict.fromkeys(SYMS, 0)
    down = 0
    for i in range(-24, 0):
        if sum(history[s][i] < history[s][i - 1] for s in SYMS) >= 4:
            down += 1
            for s in SYMS:
                points[s] += history[s][i] > history[s][i - 1]
    maximum = max(points.values())
    tied = [s for s in SYMS if points[s] == maximum]
    winner = tied[0] if rising >= 4 and maximum > 0 and len(tied) == 1 else ""
    return dict(rising=rising, down_hours=down, **points, maximum=maximum, ties=len(tied), winner=winner)
