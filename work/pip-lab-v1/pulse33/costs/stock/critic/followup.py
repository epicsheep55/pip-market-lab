"""Post-score sensitivity, preregistered before its own calculation.

Use all 20 eligible tickets and the original 1/entry_ask units. Replace both
execution prices by their corresponding midpoint. Charge 5 basis points on
each new gross leg. Sum only the net dollar difference, excluding idle cash
and reinvestment. A positive total reverses the aggregate loss, zero covers
costs exactly, and a negative total falsifies the proposed rescue.
"""
from fractions import Fraction as F


def no_spread(tickets):
    """Return an exact aggregate for the given complete matched sample."""
    if len(tickets) != 20 or len({x["day"] for x in tickets}) != 20:
        raise ValueError("complete sample of 20 distinct eligible sessions required")
    debit = credit = F(0)
    charge = F(5, 10_000)
    for t in tickets:
        a, b, c, d = (F(t[key]) for key in ("entry_bid", "entry_ask", "exit_bid", "exit_ask"))
        if not (0 < a < b and 0 < c < d):
            raise ValueError("strict positive uncrossed quotes required")
        if 800 * (b-a) > a+b or 800 * (d-c) > c+d:
            raise ValueError("unsupported spread")
        units = 1 / b
        buy = units * (a+b) / 2
        sell = units * (c+d) / 2
        debit += buy * (1+charge)
        credit += sell * (1-charge)
    return credit - debit
