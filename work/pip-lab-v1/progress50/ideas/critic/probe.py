"""Independent offline probes. Run from any directory using Python 3.12 -B."""
import ast
import builtins
import hashlib
import math
from pathlib import Path
import random
import symtable

TEAM = Path(__file__).resolve().parent.parent
RULES = "retest residual steady expansion recovery dip breadth downside".split()
NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
ALLOWED = dict((name, getattr(builtins, name)) for name in
    "abs all any bool dict enumerate float int len list max min range round set "
    "sorted str sum tuple zip".split())
FLAT = (100.0,) * 168


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)


def inspect_rule(name):
    path = TEAM / name / "rule.py"
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    tree = ast.parse(source)
    fn, = tree.body
    check(isinstance(fn, ast.FunctionDef) and fn.name == "choose"
          and ast.unparse(fn.args) == "history, original"
          and not fn.decorator_list and not fn.returns, name)
    for node in ast.walk(tree):
        check(not isinstance(node, (ast.Import, ast.ImportFrom, ast.Global,
              ast.Nonlocal, ast.ClassDef, ast.AsyncFunctionDef, ast.Lambda,
              ast.While, ast.Try, ast.With, ast.Yield, ast.YieldFrom, ast.Attribute)), node)
        if isinstance(node, ast.FunctionDef):
            check(node is fn, name)
        if isinstance(node, ast.Constant):
            check(node.value is None or
                  isinstance(node.value, (int, float)) and abs(node.value) <= 168,
                  node.value)
    tables = symtable.symtable(source, str(path), "exec").get_children()
    while tables:
        table = tables.pop()
        tables.extend(table.get_children())
        for symbol in table.get_symbols():
            if symbol.is_referenced() and symbol.is_global():
                check(symbol.get_name() in ALLOWED, symbol.get_name())
    scope = {"__builtins__": ALLOWED.copy()}
    exec(compile(tree, str(path), "exec"), scope)
    return scope["choose"], hashlib.sha256(raw).hexdigest()


class Prior(tuple):
    """Detect lookups beyond the window, even silently clamped slices."""
    def __getitem__(self, index):
        if isinstance(index, slice):
            for bound in (index.start, index.stop):
                check(bound is None or -168 <= bound <= 168, (index, len(self)))
        else:
            check(-168 <= index < 168, (index, len(self)))
        return super().__getitem__(index)


def fixture(name):
    # Recreate the hypotheses from their definitions with independent examples.
    prices, others = list(FLAT), list(FLAT)
    if name == "retest":
        prices[-3:] = [108., 102., 105.]
    elif name == "residual":
        prices[-7], prices[-1] = 82., 92.
    elif name == "steady":
        prices[-24:] = [100. + i * .25 for i in range(1, 25)]
    elif name == "expansion":
        prices[-18], prices[-10], prices[-1] = 112., 103., 106.
    elif name == "recovery":
        prices[-7], prices[-1] = 89., 104.
        others[-7], others[-1] = 89., 96.
    elif name == "dip":
        prices[-150:] = [90.] * 48 + [95.] * 48 + [100.] * 47 + [115.] + [106.] * 6
    elif name == "breadth":
        prices[-13], prices[-1] = 106., 114.
        others[-13], others[-1] = 101., 102.
    elif name == "downside":
        prices[-2], prices[-1] = 98., 105.
    else:
        raise ValueError(name)
    return tuple(prices), tuple(others)


def examples(name):
    yield "flat", dict.fromkeys(NAMES, FLAT), None
    signal, peer = fixture(name)
    for i, ticker in enumerate(NAMES):
        history = dict.fromkeys(NAMES, peer)
        history[ticker] = signal
        yield "solo", history, ticker
        second = NAMES[(i + 3) % 7]
        yield "tied", {**history, second: signal}, min(ticker, second)
    rng = random.Random(5029)
    for _ in range(16):
        data = {}
        for ticker in NAMES:
            prices = [320.]
            for _ in range(167):
                prices.append(prices[-1] + rng.choice((-1., 0., 1.)))
            data[ticker] = tuple(prices)
        yield "mixed", data, ...


def probe(name):
    choose, digest = inspect_rule(name)
    scenarios = calls = changes = nudges = mixed_changes = mixed_nudges = 0
    for label, data, expected in examples(name):
        scenarios += 1
        check(tuple(data) == NAMES and all(len(v) == 168 and min(v) > 0 and
              all(isinstance(x, float) for x in v) for v in data.values()), name)

        def run(input_data, original=None):
            nonlocal calls
            history = input_data.copy()
            result = choose(history, original)
            calls += 1
            check(result is None or result in NAMES, (name, label, result))
            check(tuple(history.items()) == tuple(input_data.items()), "mutation")
            return result

        base = run(data)
        check(expected is ... or base == expected, (name, label, expected, base))
        guarded = {k: Prior(v) for k, v in data.items()}
        reverse = dict(reversed(data.items()))
        scaled = {k: tuple(p * 2. ** (i - 3) for p in v)
                  for i, (k, v) in enumerate(data.items())}
        # No rule needs the first 18 closes, even the longest (dip) uses 150.
        early = {k: (1e6, .01) * 9 + v[18:] for k, v in data.items()}
        for variant in (guarded, reverse, scaled, early):
            check(run(variant) == base, (name, label, "input variant", base))
        for original in (*NAMES, None):
            check(run(data, original) == base, (name, label, "repeat", original))
        # Changed evidence, unlike replay checks. Never treat flips as failures.
        modify = (base,) if label == "tied" else NAMES if label == "mixed" else ()
        for ticker in modify:
            for toward in (0., math.inf):
                v = data[ticker]
                altered = v[:-1] + (math.nextafter(v[-1], toward),)
                changed = run({**data, ticker: altered}) != base
                if label == "tied":
                    changes += changed
                    nudges += 1
                else:
                    mixed_changes += changed
                    mixed_nudges += 1
    print(f"{name:10} {scenarios} cases  {calls} calls  "
          f"{changes:2}/{nudges} tie flips  {mixed_changes:2}/{mixed_nudges} mixed flips  "
          f"SHA256 {digest}")
    return scenarios, calls, changes, nudges, mixed_changes, mixed_nudges


if __name__ == "__main__":
    results = []
    missing = []
    for rule in RULES:
        if (TEAM / rule / "rule.py").is_file():
            results.append(probe(rule))
        else:
            missing.append(rule)
    print(f"{len(results)}/{len(RULES)} reviewed, cases/calls/tie flips/tie changes/mixed flips/mixed changes",
          tuple(map(sum, zip(*results))))
    check(not missing, missing)
