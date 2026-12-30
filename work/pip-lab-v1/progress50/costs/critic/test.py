"""Independent, offline checks. Python 3.12 -B. No outcome data."""
import ast
import builtins
from fractions import Fraction as F
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
NAMES = "breadth churn distance efficiency impulse range_room reversal separation".split()
SYMBOLS = "BNB BTC ETH SOL TAO XRP ZEC".split()
ALLOWED = "abs all any bool dict enumerate float int len list max min range round set sorted str sum tuple zip"
P = F(42, 100)
ADVERSE = F(1, 1000)
FEE = F(1, 1000)


def round_trip(bp, fixed, principal=P):
    # Simulate a unit-price reference purchase with no tick or quantity rounding.
    units = principal / (1 + ADVERSE)
    outlay = principal + principal * FEE + fixed
    gross = units * (1 + bp / 10_000) * (1 - ADVERSE)
    return gross - gross * FEE - fixed - outlay


def cost_checks():
    # Derive a closed form and substitute back into cash flows exactly.
    for micro, positive in [(0, True), (200, True), (310, False), (3100, False)]:
        fixed = F(micro, 10**6)
        ratio = (1 + FEE + 2 * fixed / P) * (1 + ADVERSE) / ((1 - FEE) * (1 - ADVERSE))
        bp = (ratio - 1) * 10_000
        assert round_trip(bp, fixed) == 0
        assert round_trip(bp - 1, fixed) < 0 < round_trip(bp + 1, fixed)
        net = round_trip(F(50), fixed)
        assert (net > 0) == positive and net
        print(f"{micro:4} microdollars/side, break-even {bp} = {float(bp):.7f} bp, "
              f"net at +50 bp = {float(net):+.10f} dollars")
    assert round_trip(F(49), F(200, 10**6)) < 0
    # Even granting the entire all-in cap as principal cannot save +50 bp here.
    assert round_trip(F(50), F(310, 10**6), F(62, 100)) < 0
    flat = round_trip(F(0), F(200, 10**6))
    assert flat < 0
    print(f"Unchanged reference loses {float(-flat):.10f} dollars at 200 microdollars/side")


def load(name):
    source = ROOT / name / "rule.py"
    tree = ast.parse(source.read_bytes())
    fn, = tree.body
    assert isinstance(fn, ast.FunctionDef) and fn.name == "choose"
    assert ast.unparse(fn.args) == "history, original" and not fn.decorator_list
    assert fn.returns is None and not fn.type_params
    scope = {"__builtins__": {key: getattr(builtins, key) for key in ALLOWED.split()}}
    for node in ast.walk(fn):
        assert not isinstance(node, (ast.Global, ast.Nonlocal, ast.Import, ast.ImportFrom,
                                     ast.Attribute, ast.Delete, ast.Lambda, ast.AsyncFunctionDef))
        if isinstance(node, ast.FunctionDef):
            assert node is fn
        if isinstance(node, ast.Subscript):
            assert isinstance(node.ctx, ast.Load)
        if isinstance(node, ast.Call):
            assert isinstance(node.func, ast.Name) and node.func.id in scope["__builtins__"]
        if isinstance(node, ast.Constant):
            assert not isinstance(node.value, (str, bytes))
    exec(compile(tree, str(source), "exec"), scope)
    return scope["choose"]


def fixtures(leader):
    values = {
        "flat": lambda i, top: 1000,
        "fall": lambda i, top: 1000 - i,
        "whipsaw": lambda i, top: 1000 + (-1)**i * (20 if top else 10),
        "dip": lambda i, top: 1000 - (50 if top and i == 166 else 0),
        "trend": lambda i, top: 1000 + (3 if top else 1) * i,
    }
    for label, price in values.items():
        yield label, {k: tuple(float(price(i, k == leader)) for i in range(168)) for k in SYMBOLS}


def rule_checks():
    functions = {name: load(name) for name in NAMES}
    seen = {}
    for original in [None, *SYMBOLS]:
        for label, data in fixtures(original or SYMBOLS[0]):
            for name, choose in functions.items():
                history = data.copy()
                result = choose(history, original)
                assert result is None or (type(result) is str and result == original)
                assert tuple(history.items()) == tuple(data.items())
                if label == "flat":
                    assert result is None
                if label == "trend":
                    # The leader is the unique highest positive 24h return, with
                    # seven rising assets and a positive 6h return. All pass together.
                    assert result == original
                seen[name, original, label] = (data, result)
    for (name, original, _), (data, expected) in reversed(seen.items()):
        history = data.copy()
        assert functions[name](history, original) == expected
        assert tuple(history.items()) == tuple(data.items())
    print(f"{len(functions)} rules, {len(seen)} synthetic cases repeated in reverse order")


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    cost_checks()
    rule_checks()
