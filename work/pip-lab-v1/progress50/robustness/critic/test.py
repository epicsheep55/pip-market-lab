"""Independent synthetic diagnostics, never historical prices. Run using Python 3.12 -B."""
import ast
import builtins
from fractions import Fraction
from itertools import combinations, pairwise
from math import prod
from pathlib import Path
from statistics import median
import sys


TEAM = Path(__file__).resolve().parents[1]
ASSETS = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
RULES = "omit_jump median_day peer_drop drawdown extension concentration horizons breadth".split()
BUILTINS = {n: getattr(builtins, n) for n in
            "abs all any bool dict enumerate float int len list max min range round set sorted str sum tuple zip".split()}


def load_rule(name):
    path = TEAM / name / "rule.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    fn, = tree.body
    assert isinstance(fn, ast.FunctionDef) and fn.name == "choose"
    assert ast.unparse(fn.args) == "history, original" and not fn.decorator_list
    assert not fn.type_params and fn.returns is None
    for node in ast.walk(fn):
        assert not isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal,
                                     ast.Attribute, ast.Lambda, ast.ClassDef, ast.AsyncFunctionDef))
        if isinstance(node, ast.FunctionDef):
            assert node is fn
        if isinstance(node, ast.Call):
            assert isinstance(node.func, ast.Name) and node.func.id in BUILTINS
        if isinstance(node, ast.Constant):
            assert node.value is None or type(node.value) in (float, int, bool)
    env = {"__builtins__": BUILTINS.copy()}
    exec(compile(tree, str(path), "exec"), env)
    return env["choose"]


FLAT = (100.0,) * 168
UP = tuple(100.0 + i for i in range(168))
DOWN = UP[::-1]


def path(*points):
    return tuple(map(float, points)) + (float(points[-1]),) * (168 - len(points))


def daily(*points):
    out = list(FLAT)
    out[23::24] = map(float, points)
    return tuple(out)


def final(x):
    return FLAT[:-1] + (float(x),)


def samples(rule):
    yield "missing", (UP,) * 7, False
    yield "flat", (FLAT,) * 7, True
    yield "rising", (UP,) * 7, True
    yield "falling", (DOWN,) * 7, True
    yield "other winners", (DOWN,) + (UP,) * 6, True
    yield "isolated winner", (UP,) + (DOWN,) * 6, True
    if rule == "peer_drop":
        for end in (134, 135, 136):
            yield f"peer {end}", tuple(map(final, (160, 60, 100, 100, 105, end, 150))), True
    elif rule == "breadth":
        for count in (3, 4, 5):
            for day in range(3):
                peers = []
                for peer in range(6):
                    prices = [100, 100, 100, 100]
                    for k in range(3):
                        prices.append(prices[-1] + (day != k or peer < count))
                    peers.append(daily(*prices))
                yield f"{count} advances on day {day+1}", (UP, *peers), True
    elif rule == "horizons":
        for i in (0, 95, 143, 161):
            j = {0: 95, 95: 143, 143: 161, 161: 167}[i]
            for diff in (-1, 0, 1):
                series = list(UP)
                series[j] = series[i] + diff
                yield f"hour {j} step {diff}", (tuple(series),) + (UP,) * 6, True
    else:
        for step in (-1, 0, 1):
            series = {
                "omit_jump": path(100, 150, 300, 200 + step),
                "median_day": daily(400, 200, 100, 75, 150, 300, 375 + step),
                "drawdown": path(100, 200, 170 + step, 210),
                "extension": (100.0,) * 143 + (60.0, 140.0) * 12 + (105.0 + step,),
                "concentration": FLAT[:161] + (104., 108., 112., 115., 118., 121., 124. + step),
            }[rule]
            yield f"boundary {step}", (series,) + (UP,) * 6, True


def reference(rule, series, decimal=False):
    # Rational arithmetic applied to exact binary inputs, or separately their decimal spellings.
    q = (lambda x: Fraction(str(x))) if decimal else Fraction
    c = tuple(map(q, series[0]))
    if rule == "omit_jump":
        factors = [b / a for a, b in pairwise(c)]
        factors.remove(max(factors))
        return prod(factors) > 1
    if rule == "median_day":
        return median(b / a - 1 for a, b in pairwise(c[23::24])) > 0
    if rule == "peer_drop":
        moves = [q(h[167]) / q(h[143]) - 1 for h in series[1:]]
        return c[167] > c[143] and min(sum(subset) for subset in combinations(moves, 5)) > 0
    if rule == "drawdown":
        return c[-1] > c[0] and min(x / max(c[:i+1]) for i, x in enumerate(c)) > Fraction(85, 100)
    if rule == "extension":
        return 1 < c[167] / median(c[143:167]) <= Fraction(105, 100)
    if rule == "concentration":
        increments = sorted((max(b - a, 0) for a, b in pairwise(c[119:])), reverse=True)
        return c[167] > c[119] and sum(increments[:3]) <= sum(increments[3:])
    if rule == "horizons":
        return all(c[b] > c[a] for a, b in pairwise((0, 95, 143, 161, 167)))
    if rule == "breadth":
        return c[167] > c[95] and all(
            sum(h[a] >= h[b] for h in series[1:]) <= 2 for a, b in pairwise((95, 119, 143, 167)))
    raise ValueError(rule)


def exercise(choose, series, nominated):
    assert len(series) == 7 and all(len(p) == 168 and min(p) > 0 for p in series)
    results = []
    for i in range(7):
        h = {k: series[(j - i) % 7] for j, k in enumerate(ASSETS)}
        before = tuple(h.items())
        original = ASSETS[i] if nominated else None
        selected = choose(h, original)
        assert selected in (None, original) and tuple(h.items()) == before
        assert choose(h, original) == selected and tuple(h.items()) == before
        results.append(selected is not None)
    assert len(set(results)) == 1, "ticker-dependent result"
    return results[0]


def main():
    assert sys.version_info[:2] == (3, 12) and __debug__
    rules = {name: load_rule(name) for name in RULES}
    count = 0
    for name, choose in rules.items():
        cases = 0
        for label, series, nominated in samples(name):
            result = exercise(choose, series, nominated)
            expected = nominated and reference(name, series)
            assert result == expected, (name, label, result, expected)
            cases += 1
        print(name, cases, "ordinary cases matched across seven ticker rotations")
        count += cases
    print("Source reviews", len(rules), "ordinary fixtures", count, "ticker decisions", count * 7)

    # Retain discrepancies against exact boundaries. A changed implementation must trigger a new review.
    for ends in ((110, 70, 100, 100, 110, 120, 150), (160, 70, 95, 105, 110, 120, 150)):
        seq = tuple(map(final, ends))
        advances = sum(x > 100 for x in ends)
        momentum = advances >= 5 and ends[0] == max(ends) and ends[0] > seq[0][161]
        assert momentum == (ends[0] == 160)
        exact = min(sum(Fraction(x - 100, 100) for x in s) for s in combinations(ends[1:], 5))
        residual = sum(sorted((x - 100) / 100 for x in ends[1:])[:5])
        actual = exercise(rules["peer_drop"], seq, True)
        assert exact == 0 and residual > 0 and not reference("peer_drop", seq) and actual
        print("peer_drop mismatch", ends, "momentum nomination", momentum, "exact", exact, "float", residual)
    probes = {
        "drawdown": path(3.4, 2.89, 4),
        "extension": (3.8,) * 167 + (3.99,),
        "concentration": (0.01,) * 162 + (0.02, 0.03, 0.04, 0.05, 0.06, 0.07),
        "median_day": daily(10, 5, 2.5, 2.25, 4.5, 9, 9.9),
        "omit_jump": path(1, 1.1, 1.65, 1.5),
    }
    for name, seq in probes.items():
        series = (seq,) + (UP,) * 6
        actual = exercise(rules[name], series, True)
        binary = reference(name, series)
        decimal = reference(name, series, decimal=True)
        assert actual == binary and actual != decimal, (name, actual, binary, decimal)
        print(name, "exact decimal", decimal, "exact binary inputs", binary, "rule", actual)
    print("Retained two integer-input failures and five decimal sensitivities, seven rotations each.")
    print("Exact binary-input agreement", count + len(probes), "/", count + len(probes) + 2)


if __name__ == "__main__":
    main()
