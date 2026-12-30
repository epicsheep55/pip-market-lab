"""PIP-371. Forward-index exact oracle and adversarial invented prices."""
from collections import Counter
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from runpy import run_path


gate = Path(__file__).resolve().parents[1] / "breadth" / "gate.py"
pin = sha256(gate.read_bytes()).hexdigest()
assert pin == "389e139cab6fa4b4e7c83eb20f6acb96531f92f8c4b20d012f407613d7a67d33"
evaluate = run_path(str(gate))["evaluate"]
print("gate SHA-256", pin)
names = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
A, B = names[:2]
counts = Counter()


def score(series):
    # Direct ratio of exact prices, forward from array index 143 (D-25).
    closes = list(map(F, series[143:]))
    return sum((y/x - 1)**2 for x, y in zip(closes, closes[1:]))


def check(group, data, winner, minimum=None, ties=None, risers=None):
    scores = {s: score(p) for s, p in data.items()}
    low = min(scores.values())
    count = sum(x == low for x in scores.values())
    positive = sum(p[167] > p[143] for p in data.values())
    expected = dict(risers=positive, minimum_numerator=low.numerator,
                    minimum_denominator=low.denominator, ties=count, symbol=winner)
    if minimum is not None:
        assert minimum == low
    if ties is not None:
        assert ties == count
    if risers is not None:
        assert risers == positive
    before = dict(data)
    actual = evaluate(data)
    assert actual == expected and data == before, (group, expected, actual)
    counts[group] += 1


def step(old, new, interval=24):
    return (D(old),)*(143+interval) + (D(new),)*(25-interval)


up = step(100, 110)
down = step(100, 90)
flat = step(100, 100)


def market(candidate, other_risers=4):
    return {A: candidate, **{s: up if i < other_risers else down for i, s in enumerate(names[1:])}}


check("market and ties", market(flat), A, 0, 1, 4)
check("market and ties", market(flat, 3), "", 0, 1, 3)
check("market and ties", market(step(100, 99)), A, F(1, 10000), 1, 4)
check("market and ties", market(step(100, 101), 3), A, F(1, 10000), 1, 4)
check("market and ties", market(flat, 5) | {B: flat}, "", 0, 2, 4)
check("market and ties", dict.fromkeys(names, flat), "", 0, 7, 0)
check("market and ties", market(step(100, 99)) | {B: step(200, 202)},
      "", F(1, 10000), 2, 4)
check("market and ties", market(up), "", F(1, 100), 7, 5)

# A single positive or negative move in every possible interval.
for i in range(1, 25):
    for sign in (-1, 1):
        p = list(step(100, 100 + sign, i))
        p[142] = D("1e50")  # D-26 cannot contribute to the score or breadth.
        check("intervals", market(tuple(p)), A, F(1, 10000), 1, 4 + (sign > 0))

# Two separate changes with different denominators, despite a flat endpoint.
round_trip = (D(100),)*166 + (D(50), D(100))
check("formula", dict.fromkeys(names, step(100, 300)) | {A: round_trip}, A, F(5, 4), 1, 6)
# Constant halving has zero centered variance but a sum of squares of six.
halving = (D(2**24),)*143 + tuple(D(2**i) for i in range(24, -1, -1))
assert score(halving) == 6
check("formula", market(halving) | {B: step(100, 101)}, B, F(1, 10000), 1, 4)

for j, target in enumerate(names):
    # Dollar move of 1 versus only 0.001, yet lower relative movement.
    data = dict.fromkeys(names, up)
    data[target] = step(10000, 10001)
    data[names[(j+1) % 7]] = step(".01", ".011")
    check("scale and permutation", data, target, F(1, 10**8), 1, 7)
    changed = {}
    for i, s in enumerate(reversed(names)):
        changed[s] = tuple(x.scaleb(40*(i-3)) for x in data[s])
    check("scale and permutation", changed, target, F(1, 10**8), 1, 7)

with localcontext() as ctx:
    ctx.prec = 3
    base = 10**90
    for delta, winner in ((-1, B), (0, ""), (1, A)):
        data = market(step(base, base + base//100), 6)
        data[B] = step(base, base + base//100 + delta)
        check("near equality", data, winner, F(base//100 + min(delta, 0), base)**2,
              2 if delta == 0 else 1, 7)


def reject(data):
    try:
        evaluate(data)
    except ValueError:
        counts["invalid"] += 1
        return
    raise AssertionError("Malformed history accepted")


valid = market(flat)
for absent in names:
    reject({s: p for s, p in valid.items() if s != absent})
reject(valid | {"EXTRA": up})
for p in (up[:-1], up+(D(1),)):
    reject(valid | {A: p})
for i in range(168):
    reject(valid | {A: flat[:i] + (None,) + flat[i+1:]})
for bad in (D(0), D(-1), D("NaN"), D("Infinity"), 1.0):
    reject(valid | {names[-1]: (bad,) + flat[1:]})

# Continuous histories. Even the repeated winner is declining, not stale.
for d in range(0, 600, 6):
    hours = range(d-168, d)
    candidate = tuple(D(1000000-t) for t in hours)
    rising = tuple(D(1000+t) for t in hours)
    falling = tuple(D(1000-t) for t in hours)
    data = {A: candidate, **dict.fromkeys(names[1:5], rising),
            **dict.fromkeys(names[5:], falling)}
    check("repeated falling winner", data, A, ties=1, risers=4)

assert sha256(gate.read_bytes()).hexdigest() == pin
for group, n in counts.items():
    print(group, n)
print("Total synthetic cases passed", sum(counts.values()))
