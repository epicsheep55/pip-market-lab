"""Synthetic comparisons only. No replay data, dates, positions or prices."""
from collections import Counter
from itertools import product
from math import inf, nextafter
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
here = Path(__file__).resolve()
sys.path[:0] = [str(here.parents[2] / "round3"), str(here.parents[4] / "teams" / "quantity_hold")]
from nominations import rank_without
from replay import rank

names = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
up = (0.05, 0.10, 0.8, 1.5)
down = (-0.07, -0.20, 0.2, -2.0)
flat = (0., 0., 0.5, 0.)
counts = Counter()


def compare(rows, omitted, expected, label):
    before = None if rows is None else tuple(rows.items())
    answer = rank_without(rows, omitted)
    reference = rank(rows, omitted)[0]
    assert answer == expected == reference and answer != omitted, (label, answer, expected, reference)
    if rows is not None:
        assert tuple(rows.items()) == before
    counts[label] += 1


# Exhaust all signs and exclusions. Reversed input order challenges both alphabetical ties.
changes = Counter()
for signs in product((False, True), repeat=7):
    rows = dict(reversed(list(zip(names, (up if flag else down for flag in signs)))))
    for omitted in names:
        kept = [s for s in names if s != omitted]
        winners = [s for s in kept if rows[s] == up]
        losers = [s for s in kept if rows[s] == down]
        n = len(winners)
        expected = winners[0] if n >= 4 else losers[0] if n <= 2 else None
        compare(rows, omitted, expected, f"{n} of 6")
        if rank(rows)[0] is None and expected is not None:
            changes[rank(rows, omitted)[1]] += 1
assert changes == {"up": 105, "down": 105}


def around(x):
    return nextafter(x, -inf), x, nextafter(x, inf)


# No other eligible candidate. Four positive 24h returns with zero 6h change fix the up regime.
for i, j in product(range(3), repeat=2):
    rows = dict.fromkeys(names, flat)
    for s in names[1:5]:
        rows[s] = (0., 0.25, 0.4, 0.)
    rows["BNB"] = (around(0.)[i], around(0.)[j], 0.5, 0.)
    compare(rows, "ZEC", "BNB" if i == j == 2 else None, "up cutoffs")
    rows = dict.fromkeys(names, flat)
    rows["XRP"] = (-0.1, -0.2, around(0.4)[i], around(-1.75)[j])
    compare(rows, "ZEC", "XRP" if i == j == 0 else None, "down cutoffs")

for default, special in ((up, (0.02, 0.11, 0.9, 1.)), (down, (-0.02, -0.10, 0.3, -2.1))):
    rows = dict.fromkeys(names, default)
    rows["SOL"] = special
    compare(rows, "BNB", "SOL", "strict leader")
    compare(rows, "SOL", "BNB", "removed leader")
compare(None, "ZEC", None, "missing history")

# Malformed rows are outside replay.history's normal contract. Test defensive abstention separately.
guarded = 0
for omitted in ("BNB", "ZEC"):
    for incomplete in (None, (), (0., 0., 0.), (None, 0., 0., 0.)):
        rows = dict.fromkeys(names, up)
        rows["BNB"] = incomplete
        assert rank_without(rows, omitted) is None
        guarded += 1
for keys, omitted in ((names[1:], "BNB"), (names[1:], "ZEC"), (names, "OTHER")):
    assert rank_without(dict.fromkeys(keys, up), omitted) is None
    guarded += 1
print(dict(sorted(counts.items())))
print(sum(counts.values()), "rank comparisons,", guarded, "separate missing-input checks")
print("Neutral to eligible after one omission", dict(changes))
