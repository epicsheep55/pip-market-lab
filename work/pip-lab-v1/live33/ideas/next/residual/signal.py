"""Frozen PIP-388 nomination and PIP-440 scheduled hold for one feed."""
from decimal import Decimal

SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def choose(history):
    """Return (symbol, hours) or ('', 0). The caller supplies consecutive D-168 through D-1."""
    if type(history) is not tuple or len(history) != 168:
        raise ValueError("Expected exactly 168 rows in a tuple")
    for i, row in enumerate(history):
        if type(row) is not tuple or len(row) != 7:
            raise ValueError(f"Expected a tuple of seven closes at row {i}")
        for j, value in enumerate(row):
            if type(value) is not Decimal or not value.is_finite() or value <= 0:
                raise ValueError(f"Expected a finite positive Decimal at row {i}, column {j}")

    daily = sum(history[-1][j] > history[-25][j] for j in range(7))
    points = [0] * 7
    for a, b in zip(history[-25:-1], history[-24:], strict=True):
        if sum(b[j] < a[j] for j in range(7)) >= 4:
            for j in range(7):
                points[j] += b[j] > a[j]
    best = max(points)
    if daily < 4 or best == 0 or points.count(best) != 1:
        return "", 0
    return SYMBOLS[points.index(best)], 72 if daily == 7 else 24
