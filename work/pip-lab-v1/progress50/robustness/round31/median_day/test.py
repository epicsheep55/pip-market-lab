"""Offline synthetic tests for a single distribution. No ledger inputs."""
import json
import runpy
from decimal import localcontext
from fractions import Fraction as F
from itertools import combinations_with_replacement
from math import ceil
from pathlib import Path
from statistics import median

analyze = runpy.run_path(str(Path(__file__).with_name("module.py")))["analyze"]
unit = 10**12


def verify(values, observed):
    original = list(reversed(values))
    result = analyze(original, observed)
    assert original == list(reversed(values))
    assert result == json.loads(json.dumps(result))
    n = len(values)
    for label, amount in (("median", median(list(map(F, values)))),
                          ("p10", values[ceil(F(n, 10)) - 1]),
                          ("p90", values[ceil(F(9 * n, 10)) - 1])):
        assert F(result[label]) == amount / F(unit)
    assert abs(F(result["mean"]) - F(sum(values), unit * n)) < F(1, 10**55)
    assert result["wins"] == len([x for x in values if x > 0])
    assert result["below"] == sum(1 for x in values if x < observed)
    assert result["ties"] == values.count(observed)
    midrank = F(sum(100 if x < observed else 50 if x == observed else 0 for x in values), n)
    assert abs(F(result["rank_pct"]) - midrank) < F(1, 10**55)


tested = 0
with localcontext() as ctx:
    ctx.prec = 3
    for length in range(1, 8):
        for values in combinations_with_replacement((-2, 0, 1, 2), length):
            for observed in range(-3, 4):
                verify(values, observed)
                tested += 1
    for length in (10, 11, 8192):
        verify(tuple(i * unit for i in range(length)), (length // 2) * unit)
        tested += 1
for values, observed, error in (([], 0, ValueError), ([1.0], 0, TypeError), ([0], True, TypeError)):
    try:
        analyze(values, observed)
    except error:
        tested += 1
    else:
        raise AssertionError("invalid input accepted")
print(tested, "synthetic configurations passed")
