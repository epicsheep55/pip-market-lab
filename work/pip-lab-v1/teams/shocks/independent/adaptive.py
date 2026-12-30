"""Existing one-position control, reconstructed from the written rule in exact ratios."""
from fractions import Fraction
from itertools import pairwise
from math import fsum, sqrt

from source import NAMES, SCALE


def nominate(data, t, binary=False):
    ready = {}
    for ticker in NAMES:
        prices = data[ticker]
        if any(h not in prices for h in range(t - 168, t)):
            continue
        history = [prices[h].cl for h in range(t - 25, t)]
        ready[ticker] = history if not binary else [c / SCALE for c in history]
    if len(ready) < 4:
        return None
    up = sum(closes[-1] > closes[0] for closes in ready.values())
    scores = {}
    for name, c in ready.items():
        if 5 * up >= 3 * len(ready):
            if c[-1] > max(c[-7], c[0]):
                scores[name] = (c[-1] / c[0] - 1) if binary else Fraction(c[-1], c[0])
        elif 5 * up <= 2 * len(ready):
            changes = [r - l for l, r in pairwise(c[-15:])]
            ups = sum(d for d in changes if d > 0)
            movement = sum(abs(d) for d in changes)
            if binary:
                if not movement or ups / movement >= 0.4:
                    continue
                mu = fsum(c[1:]) / 24
                stdev = sqrt(fsum((v - mu) ** 2 for v in c[1:]) / 24)
                if stdev and (c[-1] - mu) / stdev < -1.75:
                    scores[name] = (mu - c[-1]) / stdev
            else:
                if 5 * ups >= 2 * movement:
                    continue
                total = sum(c[1:])
                residual = total - 24 * c[-1]
                denom = 24 * sum(v * v for v in c[1:]) - total * total
                if residual > 0 and 16 * residual * residual > 49 * denom:
                    scores[name] = Fraction(residual * residual, denom)
    if not scores:
        return None
    return min(scores, key=lambda name: (-scores[name], name))


def synthetic():
    from source import Bar, need
    def regular(c):
        return Bar(c * SCALE, c * SCALE, c * SCALE, c * SCALE, 100 * SCALE, 1, 60 * SCALE)
    books = {name: {h: regular(100) for h in range(-168, 0)} for name in NAMES}
    def check(symbol):
        for variant in [False, True]:
            need(nominate(books, 0, variant) == symbol, "adaptive fixture")
    check(None)
    books["XRP"][-1] = regular(95)
    check("XRP")
    books["BTC"][-1] = regular(95)
    check("BTC")
    for name in NAMES[:4]:
        books[name][-1] = regular(110)
    check(None)
    books["TAO"][-1] = regular(110)
    check("BNB")
    books["ETH"][-1] = regular(111)
    check("ETH")
    books["ETH"][-7] = regular(112)
    check("BNB")
    books["TAO"][0] = regular(200)
    books["BTC"][1] = regular(200)
    check("BNB")
    for name in NAMES[:4]:
        del books[name][-168]
    check(None)
    return 18
