"""PIP-409. Six chronological wins against the other six hourly histories."""
from decimal import Decimal
from fractions import Fraction

SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def simple(earlier, later):
    # Cancel common powers of ten before any division or subtraction.
    _, x, i = earlier.as_tuple()
    _, y, j = later.as_tuple()
    base = int(Decimal((0, x, 0))) * 10 ** max(0, i - j)
    end = int(Decimal((0, y, 0))) * 10 ** max(0, j - i)
    return Fraction(end - base, base)


def evaluate(history):
    if not isinstance(history, dict) or set(history) != set(SYMS):
        raise ValueError("Expected seven symbols")
    for seq in history.values():
        if not isinstance(seq, (tuple, list)) or len(seq) != 168:
            raise ValueError("Expected 168 complete closes")
        if any(not isinstance(v, Decimal) or not v.is_finite() or v <= 0 for v in seq):
            raise ValueError("Invalid close")
    rising = sum(p[-1] > p[-25] for p in history.values())
    bits = dict.fromkeys(SYMS, "")
    for i in range(-25, -1, 4):
        returns = {s: simple(history[s][i], history[s][i+4]) for s in SYMS}
        for s in SYMS:
            peers = sorted(returns[k] for k in SYMS if k != s)
            median = (peers[2] + peers[3]) / 2
            bits[s] += "1" if returns[s] > median else "0"
    maximum = max(value.count("1") for value in bits.values())
    tied = [s for s in SYMS if bits[s].count("1") == maximum]
    winner = tied[0] if rising >= 4 and maximum > 0 and len(tied) == 1 else ""
    return dict(rising=rising, **bits, maximum=maximum, ties=len(tied), winner=winner)
