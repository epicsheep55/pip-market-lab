"""Synthetic challenge of the actual peer filter, with no market or account inputs."""
from decimal import Decimal
from itertools import product
from pathlib import Path
from runpy import run_path


gate = Path(__file__).resolve().parents[1] / "breadth" / "gate.py"
screen = run_path(str(gate))["screen"]
names = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
hour = 3600
decision = 6000 * hour


def series(last):
    # Comparing against D-168 or ending at D-2 would turn a rise into a fall.
    prices = [100, 120] + [100] * 165 + [80, last]
    return tuple((decision - h * hour, Decimal(p))
                 for h, p in zip(range(169, 0, -1), prices, strict=True))


paths = {s: series(100 + s) for s in (-1, 0, 1)}
passed = 0
for signs in product(paths, repeat=7):
    data = {s: paths[change] for s, change in zip(names, signs)}
    positive = signs[1:].count(1)
    expected = names[0] if positive >= 4 else ""
    assert screen(names[0], decision, data) == (expected, positive)
    passed += bool(expected)
assert passed == 219  # 3 * (15*4 + 6*2 + 1)

for nominee in names:
    others = [s for s in names if s != nominee]
    data = {s: paths[1 if s in others[:3] or s == nominee else 0] for s in names}
    assert screen(nominee, decision, data) == ("", 3)
    data[nominee] = paths[-1]
    data[others[3]] = series("100.00000000000000000001")
    assert screen(nominee, decision, data) == (nominee, 4)

valid = dict.fromkeys(names, paths[1])
full = paths[1]
bad_rows = (
    full[1:],                                      # D-169 missing
    full[:-1],                                     # D-1 missing
    full[:80] + full[81:],                         # interior gap
    full[:80] + full[79:-1],                       # duplicate at fixed length
    full[1:] + ((decision, Decimal(200)),),         # shifted into the future
    full[:-1] + ((decision - hour, Decimal("NaN")),),
)
invalid = [valid | {s: rows} for s in (names[0], names[-1]) for rows in bad_rows]
invalid += [{s: full for s in names if s != absent} for absent in names]
for data in invalid:
    try:
        screen(names[0], decision, data)
    except ValueError:
        continue
    raise AssertionError("Malformed history accepted")
assert screen("", decision, None) == ("", None)

# A single consistent hourly series per asset, even across overlapping lookbacks.
for k in range(100):
    d = decision + 30 * k * hour
    times = range(d - 169 * hour, d, hour)
    rising = tuple((t, Decimal(t // hour)) for t in times)
    flat = tuple((t, Decimal(100)) for t in times)
    data = {s: rising if s in names[1:5] else flat for s in names}
    data[names[0]] = tuple((t, Decimal(t // hour - 5000)) for t in times)
    assert screen(names[0], d, data) == (names[0], 4)

print("2,187 direction patterns checked, 219 accepted")
print("14 threshold and self-vote cases, 1 blank and", len(invalid), "invalid histories checked")
print("100 of 100 repeated nominations retained for one symbol")
