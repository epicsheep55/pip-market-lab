from fractions import Fraction
from math import prod

from rule import choose


def padded(*prices):
    return tuple(float(p) for p in prices) + (float(prices[-1]),) * (168 - len(prices))


def independent(closes):
    factors = [Fraction(b) / Fraction(a) for a, b in zip(closes, closes[1:])]
    factors.remove(max(factors))
    return prod(factors) > 1


rise = tuple(float(i) for i in range(100, 268))
cases = [
    ("no original", None, rise, None),
    ("flat with rising peers", "ETH", padded(100), None),
    ("rising", "BTC", rise, "BTC"),
    ("falling", "SOL", rise[::-1], None),
    ("jump first", "XRP", padded(100, 150), None),
    ("jump middle", "BNB", (100.0,) * 84 + (150.0,) * 84, None),
    ("jump last", "ZEC", (100.0,) * 167 + (150.0,), None),
    ("reversed jump", "TAO", padded(100, 150, 100), None),
    ("two tied jumps", "XRP", padded(100, 150, 225), "XRP"),
    ("exactly zero", "SOL", padded(100, 125, 250, 200), None),
    ("just above zero", "SOL", padded(100, 125, 250, 200 + 1 / 1024), "SOL"),
    ("just below zero", "SOL", padded(100, 125, 250, 200 - 1 / 1024), None),
    ("positive sum, negative product gain", "ETH", padded(100, 200, 300, 195), None),
    ("largest dollar rise differs", "BTC", padded(100, 200, 350, 189), None),
    ("recovery retained", "TAO", padded(100, 75, 150, 210), "TAO"),
]

for label, original, closes, wanted in cases:
    history = dict.fromkeys(("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"), rise)
    if original is not None:
        history[original] = closes
    before = history.copy()
    assert len(closes) == 168 and all(p > 0 for p in closes), label
    reference = original if original is not None and independent(closes) else None
    assert reference == wanted, label
    assert choose(history, original) == wanted, label
    assert history == before, label

print(f"{len(cases)}/{len(cases)} synthetic scenarios passed")
