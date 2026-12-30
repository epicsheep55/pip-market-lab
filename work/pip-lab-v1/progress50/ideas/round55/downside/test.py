"""PIP-409. Invented intervals and an integer comparison independent of the gate."""
from collections import Counter
from decimal import Decimal as D, localcontext
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path


here = Path(__file__).resolve().parent
gate = here.parent / "breadth" / "gate.py"
pin = sha256(gate.read_bytes()).hexdigest()
assert pin == "9e0ae2db04eadf72e8b8108e452761b06319d91088249101cb7ecb32fc3a19f0"
assert sha256((here.parent / "Plan.md").read_bytes()).hexdigest() == (
    "9c33f3bc9fef619382e87f357d2680b1bb15c9903b21d95e933fe5a1fd14ab52")
print("Gate SHA-256", pin)
gate_api = run_path(str(gate))
evaluate = gate_api["evaluate"]
names = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
A, B = names[:2]
checks = Counter()


def trajectory(changes, denominator=100, level=1):
    # Each endpoint has enough factors for exact integer division. All series
    # are in chronological order. The four-hour gain is change/denominator.
    price = level * denominator**6
    closes = [D(price)]*144
    for move in changes:
        assert price % denominator == 0
        price = (price // denominator)*(denominator+move)
        closes.extend([D(price)]*4)
    assert len(closes) == 168
    return tuple(closes)


def check(label, rows, winner=None, denominator=100, scale=False):
    levels = [10**(j*8) if scale else 1 for j in range(7)]
    data = {s: trajectory(col, denominator, levels[j])
            for j, (s, col) in enumerate(zip(names, zip(*rows, strict=True), strict=True))}
    if scale:
        data = dict(reversed(data.items()))
    # Determine both peer order statistics from their empirical CDFs.
    bits = [""]*7
    for vector in rows:
        levels_present = sorted(set(vector))
        for j, candidate in enumerate(vector):
            peers = vector[:j]+vector[j+1:]
            lower, upper = [next(v for v in levels_present if sum(p <= v for p in peers) >= k)
                            for k in (3, 4)]
            bits[j] += str(int(2*candidate > lower+upper))
    rising = sum(series[-1] > series[143] for series in data.values())
    scores = [int(x, 2).bit_count() for x in bits]
    top = max(scores)
    ties = scores.count(top)
    predicted = names[scores.index(top)] if rising > 3 and top and ties == 1 else ""
    if winner is not None:
        assert predicted == winner, (label, predicted, winner)
    expected = dict(rising=rising, **dict(zip(names, bits)), maximum=top, ties=ties, winner=predicted)
    observed = evaluate(data)
    assert expected == observed, (label, expected, observed)
    checks[label] += 1
    return observed, data


# One last-hour-of-block vector after a common positive block.
flat = (0,)*7
first = (3,)*7
for vector in product((-1, 0, 1), repeat=7):
    check("single-block signs", [first]+[flat]*4+[vector])


def rotate(center):
    return [(center,)+tuple(4 if (j+i)%6 < 3 else 0 for j in range(6)) for i in range(6)]


# The middle-ranked asset beats the midpoint of six peers each time. A full
# median that includes that same asset instead awards zero to it.
middle = rotate(3)
actual, _ = check("median exclusion", middle, A)
assert actual[A] == "111111" and actual["ties"] == 1
wrong = [sum(v[j] > sorted(v)[3] for v in middle) for j in range(7)]
assert wrong == [0,3,3,3,3,3,3]
print("Six-peer scores", [actual[s].count("1") for s in names], "full-median error", wrong)

# At 2%, equality to the arithmetic mean of 0% and 4% is not a win. Replacing
# simple returns by log returns would incorrectly award the middle coin.
actual, _ = check("arithmetic midpoint", rotate(2), "")
assert actual[A] == "000000" and actual["ties"] == 6
assert 102**2 > 100*104
check("zero", [flat]*6, "")
check("zero", [first]*6, "")
check("tie", [(2, 2, 1, 1, 1, 1, 1)]*6, "")
declines = [(-1,)+(-2,)*6]*5 + [(-1,)+(20,)*6]
negative, data = check("falling winner", declines, A)
assert negative[A] == "111110" and negative["rising"] == 6 and data[A][-1] < data[A][-25]
print("Falling winner", negative["winner"], negative[A], "daily risers", negative["rising"])

burst = [(2,0,1,1,1,1,1)]*5 + [(2,100,1,1,1,1,1)]
regular, values = check("peak counterexample", burst, A)
assert regular[A] == "111111" and regular[B] == "000001"
assert values[B][-1] > values[A][-1] and max(v[1] for v in burst) > max(v[0] for v in burst)
print("Largest jump", B, "100% once, winner", A, "2% six times")

for offset in range(7):
    vectors = [v[offset:]+v[:offset] for v in middle]
    check("scaled and permuted", vectors, names[-offset], scale=True)
    check("scaled and permuted", [tuple(-x for x in v) for v in vectors], "", scale=True)
for score in range(1, 7):
    check("positive scores", [(2,1,1,1,1,1,1)]*score + [first]*(6-score), A)
for n in (3, 4):
    last = (2,)+(1,)*(n-1)+(-10,)*(7-n)
    check("market threshold", [(2,1,1,1,1,1,1)]*5 + [last], A if n == 4 else "")

with localcontext() as ctx:
    ctx.prec = 3
    unit = 10**80
    for delta in (-1, 0, 1):
        changes = [tuple(x*unit + (delta if j == 0 else 0) for j, x in enumerate(v))
                   for v in rotate(2)]
        r, scaled = check("near equality", changes, A if delta == 1 else "", 100*unit)
        assert r[A] == ("111111" if delta == 1 else "000000")
        assert gate_api["simple"](scaled[A][-5], scaled[A][-1]) == Q(2*unit + delta, 100*unit)


def reject(history):
    try:
        evaluate(history)
    except ValueError:
        checks["invalid"] += 1
        return
    raise AssertionError("Malformed input accepted")


for name in names:
    reject({s: row for s, row in data.items() if s != name})
for bad in (None, D("NaN"), D("Infinity"), D(0), D(-1)):
    reject(data | {A: (bad,)+data[A][1:]})
for row in (data[A][1:], data[A]+(D(1),)):
    reject(data | {A: row})

assert sha256(gate.read_bytes()).hexdigest() == pin
for group, n in checks.items():
    print(group, n)
print("Total synthetic cases passed", sum(checks.values()))
