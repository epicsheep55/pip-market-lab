"""Synthetic full-order challenge for Python 3.12 -B. No prices or scoring."""
import ast
from collections import Counter
from itertools import product
from math import nextafter, inf
from pathlib import Path
import sys

from selector import order, choose

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
names = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
source = Path(__file__).resolve().parents[3] / "teams" / "quantity_hold" / "replay.py"
rank_def, = (x for x in ast.parse(source.read_text(encoding="utf8")).body
             if isinstance(x, ast.FunctionDef) and x.name == "rank")
scope = {}
exec(compile(ast.Module([rank_def], []), str(source), "exec"), scope)
rank = scope["rank"]
counts = Counter()
pick_counts = Counter()


def full_order(rows):
    # Disable just the winner's eligibility after each decision. Keeping its r24
    # untouched keeps all seven breadth votes identical at every rank.
    clone = rows.copy()
    original = rank(clone)[1:]
    result = []
    while True:
        ticker, regime, rising = rank(clone)
        assert (regime, rising) == original
        if ticker is None:
            return tuple(result)
        assert ticker not in result
        result.append(ticker)
        _, r24, _, z = clone[ticker]
        clone[ticker] = (0., r24, 1., z)


def compare(rows, label, expected=None):
    before = tuple(rows.items())
    reference = full_order(rows)
    actual = order(rows)
    assert tuple(rows.items()) == before and actual == reference, (label, actual, reference)
    if expected is not None:
        assert reference == expected, (label, reference, expected)
    counts[label] += 1
    pick_counts[len(actual)] += 1
    return actual


up = (.1, .1, .5, 1.)
down = (-.1, -.1, .2, -2.)
flat = (0., 0., .5, 0.)
for signs in product((False, True), repeat=7):
    tied, split, offset = {}, {}, {}
    for i in reversed(range(7)):
        name = names[i]
        positive = signs[i]
        tied[name] = up if positive else down
        # Some rising votes have nonpositive r6. Falling-regime candidates
        # may have a positive r24, independently of z and RSI.
        split[name] = ((i % 3 - 1) / 10, (.1 if positive else -.1) * (i+1),
                       .5 if i % 3 == 1 else .2, -2. - (i % 4) / 4)
        offset[name] = (.02, (1 if positive else -1) * (1 + i % 4) / 16,
                        .1, -2. - (6-i) / 8)
    compare(tied, "tied")
    compare(split, "mixed eligibility")
    compare(offset, "strict and partial ties")

for size in (3, 4):
    # All seven advance, yet only some pass the six-hour hurdle. Reverse
    # the test under the down regime with only some passing the RSI hurdle.
    for eligible, ineligible in ((up, (0., .5, .5, 1.)), (down, (-.1, -.1, .4, -3.))):
        rows = {s: eligible if s in names[-size:] else ineligible for s in reversed(names)}
        compare(rows, "partial field", names[-size:])


def neighbors(x):
    return nextafter(x, -inf), x, nextafter(x, inf)


for i, j in product(range(3), repeat=2):
    rows = dict.fromkeys(names, (0., .5, .4, 1.))
    rows["SOL"] = (neighbors(0.)[i], neighbors(0.)[j], .5, 1.)
    compare(rows, "positive cutoffs", ("SOL",) if i == j == 2 else ())
    rows = dict.fromkeys(names, flat)
    rows["TAO"] = (-.1, -.2, neighbors(.4)[i], neighbors(-1.75)[j])
    compare(rows, "reversal cutoffs", ("TAO",) if i == j == 0 else ())

# Removing three eligible names before ranking would change five advances
# out of seven into two out of four. Here the fourth name must still win.
for n, blocked, last, expected in (
    (5, {"BNB", "BTC"}, "ETH", "SOL"),
    (2, {"ETH", "SOL"}, "TAO", "XRP"),
    (4, {"TAO", "XRP"}, "ZEC", None),
    (3, {"BNB", "BTC"}, "ETH", None),
):
    rows = {name: up if i < n else down for i, name in enumerate(names)}
    ordered = compare(rows, "unchanged breadth")
    excluded = blocked.copy()
    assert choose(ordered, blocked, last) == expected
    assert blocked == excluded and order(rows) == ordered
    assert rank({k: v for k, v in rows.items() if k not in blocked and k != last})[0] != expected

assert choose((None, "SOL", None, "ETH", "TAO"), {"SOL"}, "ETH") == "TAO"
assert choose((None, "BNB", None), set(), "BNB") is None
assert set(pick_counts) == set(range(8))
print(sum(counts.values()), "full-order comparisons", dict(counts), "by length", dict(sorted(pick_counts.items())))
print("Four exclusions with a counterexample to recomputing breadth and two placeholder checks passed")

# These probes violate the complete-vector precondition. Record the pinned
# behavior separately to make clear that the caller has to reject missing data.
examples = [None, dict.fromkeys(names[:6], up)]
for incomplete in (None, (.1, .1), (.1, .1, None, -2.)):
    examples.append({**dict.fromkeys(names, up), "BNB": incomplete})
failures = []
for i, data in enumerate(examples):
    try:
        answer = order(data)
    except (TypeError, IndexError) as err:
        answer = type(err).__name__
    if answer != ():
        failures.append((i, answer))
print("Outside contract only. Incomplete input abstentions", len(examples)-len(failures),
      "/", len(examples), "failures", failures)
assert failures == [(2, "TypeError"), (3, names), (4, names)]
