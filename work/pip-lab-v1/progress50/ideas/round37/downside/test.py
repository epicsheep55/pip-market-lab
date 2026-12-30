"""Adversarial synthetic inputs for PIP-359. Uses no price archive."""
from decimal import Decimal as D, localcontext
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from runpy import run_path

path = Path(__file__).resolve().parents[1] / "breadth" / "gate.py"
evaluate = run_path(str(path))["evaluate"]
print("gate SHA-256", sha256(path.read_bytes()).hexdigest())
symbols = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
A, B, *rest = symbols
checks = []


def sequence(points):
    # The first return starts 150 hours before the final completed close.
    series = [D(100)] * 168
    series[17::6] = list(map(D, points))
    assert len(series) == 168
    return tuple(series)


flat = sequence([100] * 26)
up = sequence([100] * 25 + [101])


def drop(k, unit=100, delta=0):
    # k prior halvings, then flat intervals, then one final halving.
    first = [unit * 2**j for j in range(k, -1, -1)]
    return sequence(first + [unit] * (24-k) + [unit//2 + delta])


def sample(a, b=flat, risers=4):
    return {A: a, B: b, **{s: up if i < risers else flat for i, s in enumerate(rest)}}


def match(label, data, expected):
    actual = evaluate(data)
    fields = ("risers", "decliners", "lowest", "ties", "symbol")
    if tuple(actual[k] for k in fields) != expected:
        raise AssertionError((label, expected, actual))
    checks.append(label)


# Compare observed ranks to exact fractions, using chronological forward indices.
for k in range(25):
    series = drop(k)
    endpoints = [Fraction(v) for v in series[17::6]]
    ratios = [y/x for x, y in zip(endpoints, endpoints[1:])]
    assert sum(r <= ratios[-1] for r in ratios[:-1]) == k
    match(f"inclusive rank {k}", sample(series), (4, 1, k, 1, A))

match("market below four", sample(drop(0), risers=3), (3, 1, 0, 1, ""))
match("all flat", dict.fromkeys(symbols, flat), (0, 0, "", 0, ""))
match("positive and flat returns excluded", sample(up), (5, 0, "", 0, ""))
match("decliner contributes fourth daily rise", sample(sequence([100]*24 + [120, 110]), risers=3),
      (4, 1, 0, 1, A))
small_drop = sequence([100]*25 + [99])
match("different losses tied at lowest", sample(drop(0), small_drop), (4, 2, 0, 2, ""))
match("rank outranks loss magnitude", sample(drop(1), small_drop), (4, 2, 0, 1, B))
match("minimum unique despite higher tie", sample(drop(3), drop(3)) | {rest[-1]: drop(2)},
      (4, 3, 2, 1, rest[-1]))

with localcontext() as context:
    context.prec = 4
    for delta, rank in ((-1, 0), (0, 24), (1, 24)):
        match(f"90-digit halving offset {delta}", sample(drop(24, 10**90, delta)),
              (4, 1, rank, 1, A))

outlier = list(drop(0))
outlier[16], outlier[18] = D("1e80"), D("1e-80")
match("off-grid extremes", sample(outlier), (4, 1, 0, 1, A))
outlier[17] = D("1e80")
match("oldest endpoint extreme", sample(outlier), (4, 1, 1, 1, A))

base = sample(drop(1), small_drop)
for i in range(7):
    remap = dict(zip(symbols, symbols[i:] + symbols[:i]))
    scaled = {remap[s]: tuple(p * D(2**j) for p in base[s])
              for j, s in enumerate(reversed(symbols))}
    match(f"permutation and rescaling {i}", scaled, (4, 2, 0, 1, remap[B]))

invalid = [{s: base[s] for s in symbols if s != absent} for absent in symbols]
invalid += [base | {A: series} for series in (flat[1:], flat + (D(1),))]
invalid += [base | {B: (x,) + flat[1:]} for x in (D(0), D(-1), D("NaN"), D("Infinity"), None)]
for i, data in enumerate(invalid):
    try:
        evaluate(data)
    except ValueError:
        checks.append(f"malformed {i}")
    else:
        raise AssertionError(f"malformed input accepted {i}")

# Histories overlap exactly. Four assets always rise, two are flat, one always falls.
for decision in range(0, 600, 6):
    changes = (-1, 1, 1, 1, 1, 0, 0)
    history = {s: tuple(D(2000 + m*t) for t in range(decision - 168, decision))
               for s, m in zip(symbols, changes)}
    match(f"repeat {decision}", history, (4, 1, 0, 1, A))
assert len(checks) == len(set(checks))
print(len(checks), "checks passed, including", len(invalid), "invalid histories")
print("All 25 ranks reproduced and one coin chosen at 100 consecutive reviews")
