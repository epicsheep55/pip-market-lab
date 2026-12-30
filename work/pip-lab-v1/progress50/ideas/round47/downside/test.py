"""Adversarial PIP-388 fixtures, no archive reads or economic outcomes."""
from collections import Counter
from decimal import Decimal as D, localcontext
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path

gate = Path(__file__).resolve().parents[1] / "breadth" / "gate.py"
pin = sha256(gate.read_bytes()).hexdigest()
assert pin == "07b458375ed1eb5749756bc5505aa48716ac67ca3d1c7dd2ada403673bed91bb"
evaluate = run_path(str(gate))["evaluate"]
print("gate SHA-256", pin)
names = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
counts = Counter()


def verify(section, history, rising, down, points, top, ties, winner):
    expected = dict(rising=rising, down_hours=down, **dict(zip(names, points, strict=True)),
                    maximum=top, ties=ties, winner=winner)
    before = history.copy()
    actual = evaluate(history)
    assert actual == expected and history == before, (section, counts[section], expected, actual)
    counts[section] += 1


def last_step(prior, move):
    # 100 at D-25, then 23 constant closes, then the final transition.
    return (D(100),)*144 + (D(prior),)*23 + (D(prior + move),)


# All seven rise over the day, so the market condition cannot hide a ranking bug.
cases = {sign: last_step(102, sign) for sign in (-1, 0, 1)}
distribution = Counter()
for signs in product(cases, repeat=7):
    rows = {s: cases[m] for s, m in zip(names, signs)}
    loss_count, rise_count = signs.count(-1), signs.count(1)
    qualified = loss_count >= 4
    awards = tuple(int(qualified and sign == 1) for sign in signs)
    top = int(qualified and rise_count > 0)
    ties = rise_count if top else 7
    winner = names[signs.index(1)] if ties == 1 else ""
    verify("all signs", rows, 7, int(qualified), awards, top, ties, winner)
    category = "unique" if winner else "positive tie" if top else "down without rises" if qualified else "no down"
    distribution[category] += 1
assert distribution == {"unique": 154, "positive tie": 161,
                        "down without rises": 64, "no down": 1808}

# The final hour always awards only A. Vary which assets pass the daily test.
signal = (1, -1, -1, -1, -1, 0, 0)
single = (1, 0, 0, 0, 0, 0, 0)
for mask in range(128):
    n = mask.bit_count()
    history = {s: last_step(102 if mask & (1 << i) else 98 if i == 0 else 100, signal[i])
               for i, s in enumerate(names)}
    verify("daily masks", history, n, 1, single, 1, 1, names[0] if n >= 4 else "")
    if mask == 30:
        assert history[names[0]][-1] == D(99) < history[names[0]][-25]

# Isolate each admissible transition. A fabricated D-26 to D-25 would instead
# award BTC a point, tying BNB if a 25th transition slipped into the calculation.
for slot in range(1, 25):
    rows = {}
    for j, s in enumerate(names):
        values = [D(100)] * 168
        values[142] = D(90 if j == 1 else 120)
        for i in range(1, 25):
            move = signal[j] if i == slot else 2 if i == (1 if slot == 24 else 24) else 0
            values[143+i] = values[142+i] + move
        rows[s] = tuple(values)
    verify("transition positions", rows, 7, 1, single, 1, 1, names[0])

# Exact tiny signs must survive a deliberately small ambient arithmetic context.
with localcontext() as ctx:
    ctx.prec = 3
    prices = {1: D("102."+"0"*79+"1"), -1: D("101."+"9"*80), 0: D(102)}
    for i in range(7):
        moves = signal[i:] + signal[:i]
        scores = single[i:] + single[:i]
        data = {s: cases[0][:-1]+(prices[m],) for s, m in zip(names, moves)}
        verify("tiny changes", dict(reversed(data.items())), 7, 1, scores, 1, 1,
               names[moves.index(1)])

# All hours have five strict falls. The six rotating rebounds each earn four.
data = {}
for j, s in enumerate(names):
    values = [D(100)]*144
    for k in range(24):
        step = 1 if j == 0 else 7 if k % 6 == j-1 else -1
        values.append(values[-1]+step)
    data[s] = tuple(values)
verify("full count", data, 7, 24, (24,4,4,4,4,4,4), 24, 1, names[0])
verify("flat", dict.fromkeys(names, (D(100),)*168), 0, 0, (0,)*7, 0, 7, "")


def reject(history):
    try:
        evaluate(history)
    except ValueError:
        counts["invalid inputs"] += 1
        return
    raise AssertionError("Malformed input accepted")


for missing in names:
    reject({s: p for s, p in data.items() if s != missing})
reject(data | {"unexpected": cases[0]})
for values in (cases[0][1:], cases[0]+(D(100),)):
    reject(data | {names[0]: values})
for i in range(168):
    row = cases[0][:i] + (None,) + cases[0][i+1:]
    reject(data | {names[i%7]: row})
for bad in (D(0), D(-1), D("NaN"), D("Infinity"), 0.1):
    reject(data | {names[0]: (bad,) + cases[0][1:]})

assert sha256(gate.read_bytes()).hexdigest() == pin
print("Final-hour distribution", dict(distribution))
for section, n in counts.items():
    print(section, n)
print("Total synthetic cases passed", sum(counts.values()))
