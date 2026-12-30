"""Lead's offline, synthetic cross-check. Python 3.12 -B, standard library only."""
import ast
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from statistics import median, fmean
import sys

ROOT = Path(__file__).resolve().parent
SYMBOLS = "BNB BTC ETH SOL TAO XRP ZEC".split()
RULES = "impulse efficiency churn range_room breadth distance reversal separation".split()
ALLOWED = "abs all any bool dict enumerate float int len list max min range round set sorted str sum tuple zip".split()


def load(name):
    path = ROOT / name / "rule.py"
    source = path.read_bytes()
    tree = ast.parse(source)
    function, = tree.body
    assert isinstance(function, ast.FunctionDef) and function.name == "choose"
    assert [p.arg for p in function.args.args] == ["history", "original"]
    assert not function.decorator_list
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal))
        if isinstance(node, ast.Call):
            assert isinstance(node.func, ast.Name) and node.func.id in ALLOWED
    context = {"__builtins__": {key: vars(sys.modules["builtins"])[key] for key in ALLOWED}}
    exec(compile(tree, str(path), "exec"), context)
    print(name, sha256(source).hexdigest())
    return context["choose"]


def expected(raw, symbol):
    if symbol is None:
        return (False,) * len(RULES)
    p = raw[symbol]
    hurdle = Fraction(1, 200)
    ret = lambda a, b: Fraction(b, a) - 1
    six = [ret(p[i - 6], p[i]) for i in range(156, 168)]
    nonzero = [x > 0 for x in six if x]
    switches = sum(a != b for a, b in zip(nonzero, nonzero[1:]))
    hourly = [b - a for a, b in zip(p[-25:], p[-24:])]
    smooth = all(sum(block) / Fraction(sum(map(abs, block)) or 1) > Fraction(1, 3)
                 for block in [hourly[:12], hourly[12:]])
    gap = max(p[-25:]) - min(p[-25:]) - hurdle * p[-1]
    day = {key: ret(values[-25], values[-1]) for key, values in raw.items()}
    daily = [abs(ret(p[i - 24], p[i])) for i in range(71, 168, 24)]
    return (six[-1] > hurdle,
            smooth,
            six[-1] > 0 and switches < 2,
            gap > 4 * median(list(map(Fraction, map(abs, hourly)))),
            day[symbol] > hurdle and sum(x > hurdle for x in day.values()) >= 4,
            median(daily) > 2 * hurdle,
            p[-1] > p[-2] and ret(max(p[-4:]), p[-1]) > -hurdle,
            day[symbol] > 0 and day[symbol] - max(day[k] for k in day if k != symbol) > hurdle)


def examples():
    # Integer reference values make an exact rational oracle possible.
    for step in (0, 1, -1, 2, -3):
        yield {k: [2000 + step * i for i in range(168)] for k in SYMBOLS}
    for n in (1, 2, 3, 4, 5, 6, 7):
        yield {k: [2000] * 167 + [2011 if j < n else 2010] for j, k in enumerate(SYMBOLS)}
    for n in range(1, 9):
        yield {k: [2000 + ((i * (n + j)) % (7 * n + j)) + (j - 3) * i
                   for i in range(168)] for j, k in enumerate(SYMBOLS)}


def nomination(raw):
    """Reconstruct just the two original branches from the quantity study protocol."""
    day = {k: p[-1] / p[-25] - 1 for k, p in raw.items()}
    rising = sum(r > 0 for r in day.values())
    picks = []
    for k, p in raw.items():
        if rising >= 5 and day[k] > 0 and p[-1] > p[-7]:
            picks.append((-day[k], k))
        if rising <= 2:
            recent = p[-24:]
            center = fmean(recent)
            sigma = fmean((x - center) ** 2 for x in recent) ** 0.5
            z = (p[-1] - center) / sigma if sigma else 0
            steps = [b - a for a, b in zip(p[-15:], p[-14:])]
            magnitude = sum(map(abs, steps))
            rsi = sum(max(0, step) for step in steps) / magnitude if magnitude else 0.5
            if z < -1.75 and rsi < 0.4:
                picks.append((z, k))
    return min(picks)[1] if picks else None


def nominated_examples():
    yield from examples()
    for end, peer in [([2040], 2002), ([2002], 2001), ([2041, 2040], 2002),
                      ([2040], 2034), ([2020, 1990, 1990, 2010, 2040], 2002),
                      (list(range(2001, 2025)), 2023), ([1960], 1998)]:
        raw = {k: [2000] * 167 + [peer] for k in SYMBOLS}
        raw["TAO"] = [2000] * (168 - len(end)) + end
        yield raw


def main():
    assert sys.version_info[:2] == (3, 12)
    rules = {name: load(name) for name in RULES}
    masks = {name: [] for name in RULES}
    for raw in examples():
        for symbol in [None] + SYMBOLS:
            reference = expected(raw, symbol)
            for scale in (1.0, 1 / 128):
                history = {key: tuple(x * scale for x in values) for key, values in raw.items()}
                for (name, choose), keep in zip(rules.items(), reference, strict=True):
                    actual = choose(history.copy(), symbol)
                    assert actual == (symbol if keep else None), (name, symbol, scale, len(masks[name]))
                    masks[name].append(actual is not None)
    assert all(any(mask) and not all(mask) for mask in masks.values())
    assert len(set(map(tuple, masks.values()))) == len(rules)
    for name, mask in masks.items():
        print(name, len(mask), "exact matches,", sum(mask), "retained")
    print("All eight outcome patterns differ on invented data.")
    conditional = {name: [] for name in RULES}
    for raw in nominated_examples():
        symbol = nomination(raw)
        if symbol is None:
            continue
        history = {k: tuple(map(float, v)) for k, v in raw.items()}
        for (name, choose), keep in zip(rules.items(), expected(raw, symbol), strict=True):
            actual = choose(history.copy(), symbol)
            assert actual == (symbol if keep else None)
            conditional[name].append(actual is not None)
    for name, mask in conditional.items():
        print(name, len(mask), "original nominations,", sum(mask), "retained")
    assert all(any(mask) and not all(mask) for mask in conditional.values())
    assert len(set(map(tuple, conditional.values()))) == len(rules)
    print("All eight also differ after synthetic original nomination.")


if __name__ == "__main__":
    main()
