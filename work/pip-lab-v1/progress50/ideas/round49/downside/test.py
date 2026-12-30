"""PIP-395. Synthetic-only challenges of the frozen R49 and prior R47 functions."""
from collections import Counter
from decimal import Decimal as D
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path


base = Path(__file__).resolve().parents[2]
names = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
A, B = names[:2]
counts = Counter()


def load(round_name, pin):
    code = base / round_name / "breadth" / "gate.py"
    assert sha256(code.read_bytes()).hexdigest() == pin
    print(round_name, "gate.py SHA-256", pin)
    return run_path(str(code))["evaluate"]


evaluate = load("round49", "7d498f1046a2250b2bf8205e61bbec36d5146fc05f40eef95cbcf963dbfa244b")
previous = load("round47", "07b458375ed1eb5749756bc5505aa48716ac67ca3d1c7dd2ada403673bed91bb")


def path(moves):
    seq = [D(100)] * 144
    for move in moves:
        seq.append(seq[-1] + move)
    assert len(seq) == 168
    return tuple(seq)


def market(rows):
    return dict(zip(names, map(path, zip(*rows, strict=True)), strict=True))


def expect(group, data, rising, cells, maximum, ties, winner):
    expected = dict(rising=rising, **dict(zip(names, cells, strict=True)),
                    maximum=maximum, ties=ties, winner=winner)
    actual = evaluate(data)
    assert actual == expected, (group, counts[group], expected, actual)
    counts[group] += 1


# Every feasible (weak hours, rises while weak, rises otherwise) triple for A.
# B through E always fall together, so excluding the subject leaves three
# declining peers for each of those four assets. Two other assets are flat.
flat = path([0]*24)
for w in range(25):
    n = 24 - w
    other = path([-1]*w + [25]*n)
    for a in range(w + 1):
        for b in range(n + 1):
            candidate = path([1]*a + [0]*(w-a) + [1]*b + [0]*(n-b))
            inputs = {A: candidate, **dict.fromkeys(names[1:5], other),
                      **dict.fromkeys(names[5:], flat)}
            cells = [f"{w}/{a}/{b}"] + [f"0/0/{n}"]*4 + [f"{w}/0/0"]*2
            risers = 4 * (n > 0) + (a+b > 0)
            if w*n:
                # Integer determinant checks strict positivity without division.
                delta = a*n - b*w
                high = Q(max(0, delta), w*n)
                maximum = f"{high.numerator}/{high.denominator}"
                ties = 1 if delta > 0 else 3 if delta == 0 else 2
            else:
                maximum, ties = "", 0
            expect("all count triples", inputs, risers, cells, maximum, ties,
                   A if ties == 1 else "")

# A single final-hour sign vector after all assets have already risen by two.
paths = {m: path([2]+[0]*22+[m]) for m in (-1, 0, 1)}
for signs in product(paths, repeat=7):
    declines = signs.count(-1)
    rises = signs.count(1)
    cells = []
    for m in signs:
        weak = declines > 4 or (declines == 4 and m != -1)
        cells.append(f"1/{int(m==1)}/1" if weak else f"0/0/{1+(m==1)}")
    if declines < 4:
        maximum, ties, winner = "", 0, ""
    elif rises:
        maximum, ties = "22/23", rises
        winner = names[signs.index(1)] if rises == 1 else ""
    else:
        maximum, ties, winner = "-1/23", 3 if declines == 4 else 7, ""
    expect("all final-hour signs", {s: paths[m] for s, m in zip(names, signs)},
           7, cells, maximum, ties, winner)

# Equal positive maxima with different denominators. A loses on two hours
# when only three *other* coins fall. B sees six weak hours, A sees four.
rows = [(int(i < 3), 1, -1, -1, -1, -1, 0) for i in range(4)]
rows += [(-1, 0, -1, -1, -1, 0, 0)]*2
rows += [(int(i < 5), int(i < 3), 1, 1, 1, 1, 0) for i in range(18)]
expect("unequal denominators", market(rows), 6,
       ["4/3/5", "6/4/3"] + ["0/0/18"]*3 + ["2/0/18", "6/0/0"], "1/2", 2, "")

# Nonpositive scores are reported even with four or more daily rises.
for b, maximum, tied in ((19, "-19/20", 1), (0, "0/1", 1), (20, "-1/1", 7)):
    data = dict.fromkeys(names, path([-1]*4+[1]*20))
    data[A] = path([-1]*4+[1]*b+[0]*(20-b))
    expect("nonpositive", data, 6+(b > 4), [f"4/0/{b}"]+["4/0/20"]*6,
           maximum, tied, "")

# The earlier point-count winner rises frequently regardless of conditions.
comparison = market([(int(i < 3), int(i < 2), -1, -1, -1, -1, 0) for i in range(4)]
                    + [(int(i < 15), 0, 1, 1, 1, 1, 0) for i in range(20)])
old = previous(comparison)
assert old["winner"] == A and (old[A], old[B]) == (3, 2)
expect("counterexample", comparison, 6, ["4/3/15", "4/2/0"] + ["0/0/20"]*4 + ["4/0/0"],
       "1/2", 1, B)
print("Point count", old["winner"], 3, "vs", B, 2)
print("Conditional rate winner", evaluate(comparison)["winner"], "1/2 vs 0")

# A wins with a net loss if and only if the fourth peer rises over the day.
for k in (3, 4):
    data = market([(1,-1,-1,-1,-1,0,0), (-2,2,2,2,2 if k == 4 else 1,0,0)]+[(0,)*7]*22)
    expect("breadth", data, k, ["1/1/0"] + ["0/0/1"]*4 + ["1/0/0"]*2,
           "1/1", 1, A if k == 4 else "")
expect("flat", dict.fromkeys(names, flat), 0, ["0/0/0"]*7, "", 0, "")

for slot in range(24):
    first = [2]*7
    signs = (1,-1,-1,-1,-1,0,0)
    rows = [(0,)*7]*24
    rows[slot], rows[(slot+1)%24] = signs, first
    data = market(rows)
    for j, s in enumerate(names):
        values = list(data[s])
        values[142] = D(80 if j == 1 else 130)
        data[s] = tuple(values)
    expect("boundary", data, 7, ["1/1/1"]+["0/0/1"]*4+["1/0/1"]*2,
           "22/23", 1, A)


def reject(data):
    try:
        evaluate(data)
    except ValueError:
        counts["invalid"] += 1
        return
    raise AssertionError("Invalid data accepted")


for s in names:
    reject({k:v for k,v in comparison.items() if k != s})
for bad in (D(0), D("-1"), D("Infinity"), D("NaN"), None):
    reject(comparison | {B: (bad,) + flat[1:]})
for row in (flat[:-1], flat+(D(1),)):
    reject(comparison | {A: row})
for group, n in counts.items():
    print(group, n)
print("Total cases passed", sum(counts.values()))
