"""Synthetic checks only. Run with Python 3.12 -B -I -S."""
import ast
from decimal import Decimal as D, localcontext
from pathlib import Path
from runpy import run_path
import sys

before = set(sys.modules)
h = run_path(str(Path(__file__).with_name("harness.py")))
impact, unavailable = h["impact"], h["Unavailable"]
assert __debug__ and h["MAX_SLIPPAGE_PCT"] == 1.0
assert not {name.split(".")[0] for name in set(sys.modules) - before} & {
    "agents", "core", "live", "data", "asyncio",
}

good = [
    ({"priceImpact": -1}, 1.0),
    ({"priceImpact": 0.0}, 0.0),
    ({"priceImpact": -0.5}, 0.5),
    ({"priceImpact": D("-1.0")}, 1.0),
    ({"priceImpactPct": "-0.01"}, 1.0),
    ({"priceImpactPct": "1e-3"}, 0.1),
    ({"priceImpact": 0.5, "priceImpactPct": "bogus"}, 0.5),
    ({"priceImpact": 1.01}, 1.01),
    ({"priceImpact": D("1.01")}, 1.01),
    ({"priceImpactPct": "1"}, 100.0),
]
for row, expected in good:
    prior = row.copy()
    result = impact(row)
    assert type(result) is float and result == expected and prior == row

bad = [
    {}, {"priceImpact": True}, {"priceImpact": "1"},
    {"priceImpact": None, "priceImpactPct": "0.001"},
    {"priceImpact": float("nan")}, {"priceImpact": float("-inf")},
    {"priceImpact": D("sNaN")}, {"priceImpact": -101},
    {"priceImpactPct": "1.01"}, {"priceImpactPct": 0.01},
    {"priceImpactPct": "0.01 "}, {"priceImpactPct": "0" * 41},
    {"priceImpactPct": "1e-1000"},
]
for row in bad:
    try:
        impact(row)
    except unavailable:
        continue
    raise AssertionError("accepted invalid value")

edge = [{"priceImpact": D("-1.00000000000000001")},
        {"priceImpactPct": "-0.0100000000000000001"}]
for row in edge:
    try:
        with localcontext(prec=3):
            impact(row)
    except unavailable as exc:
        assert "exceeds the 1% cap" in str(exc) and "1.00000000000000001" in str(exc)
        continue
    raise AssertionError("lost precision at boundary")

invalid_inputs = [None, {1: "x"}, {"priceImpact": object()}]
for row in invalid_inputs:
    try:
        impact(row)
    except ValueError:
        continue
    raise AssertionError("accepted malformed input")

# All mutations are in memory. They are reviewed, never compiled.
mutations = [
    "return 1", "return value.is_finite", "return value.copy_abs()",
    "return data.other()", "return unknown", "return int(value)",
    "return [x for x in data]", "import math", "def nested(): pass",
]
for statement in mutations:
    node = ast.parse("def _impact(data):\n    " + statement).body[0]
    try:
        h["_review"](node, "_impact")
    except ValueError:
        continue
    raise AssertionError("accepted changed syntax")

print(len(good), "parsed,", len(bad), "invalid,", len(edge), "boundary,",
      len(invalid_inputs), "input guards,", len(mutations), "source guards")
print(sum(map(len, (good, bad, edge, invalid_inputs, mutations))), "cases passed")
