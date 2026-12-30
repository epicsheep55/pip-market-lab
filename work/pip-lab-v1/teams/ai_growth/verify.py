"""Standalone PIP-227 synthetic audit. Python 3.12. No downloads or portfolio access."""
from pathlib import Path
from itertools import product, permutations
from fractions import Fraction
from math import nextafter, inf, ldexp
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import ast, sys, json, runpy

HERE = Path(__file__).resolve().parent
NAMES = ("GOOGL", "NVDA", "SPY")
MARKER = "bc738cb137aa2592303264e5da9f77469be991bcd71fecae573950faa584afbf"


def require(test, name):
    if not test:
        raise ValueError(name)


def digest(p):
    return sha256((HERE / p).read_bytes()).hexdigest()


def file(p):
    return json.loads((HERE / p).read_bytes())


def read_rule(p):
    path = HERE / p
    source = path.read_text(encoding="utf-8")
    require(len(source.splitlines()) < 150, p)
    for statement in ast.walk(ast.parse(source)):
        if isinstance(statement, ast.ImportFrom):
            require(statement.module in {"math", "statistics", "decimal"} and not statement.level, p)
        if isinstance(statement, ast.Import):
            require(all(x.name in {"math", "statistics", "decimal"} for x in statement.names), p)
    r = runpy.run_path(str(path))
    require(r["NAME"] == "Company strength" and r["SYMBOLS"] == NAMES, p)
    return r["weights"]


def path(a, b):
    return (a,) + (1.0,) * 11 + (b,)


def known(h):
    vals = {s: Fraction(x[-1]) / Fraction(x[0]) - 1 for s, x in h.items()}
    ok = [s for s in ("GOOGL", "NVDA") if vals[s] > max(0, vals["SPY"])]
    return {"SPY": 10000-1000*len(ok), **dict.fromkeys(ok, 1000)}


def malformed():
    class Symbol(str):
        pass
    class Tuple(tuple):
        pass
    class Dict(dict):
        pass
    class Float(float):
        pass
    good = dict.fromkeys(NAMES, (1.0,) * 13)
    yield from (None, list(good), tuple(good.items()), Dict(good), {**good, "GOOG": good["SPY"]}, {})
    for s in NAMES:
        sub = {k: v for k, v in good.items() if k != s}
        yield sub
        for key in ("GOOG", s.lower(), None, 3, " " + s, Symbol(s)):
            yield {**sub, key: good[s]}
        for x in (None, (), [1.0]*13, Tuple(good[s]), (1.0,)*12, (1.0,)*14, "1"*13):
            yield {**sub, s: x}
        for index, bad in product(range(13), (True, False, 1, 0.0, -0.0, -1.0, inf, -inf, float("nan"), "1", None, [], Decimal(1), Float(1.0))):
            values = list(good[s])
            values[index] = bad
            yield {**sub, s:tuple(values)}


def challenge(both):
    require(digest("Method.json") == MARKER, "lead seal")
    files = file("Method.json")["sha256"]
    for path_, h in files.items():
        require(digest(path_) == h, path_)
    rules = [read_rule("rule.py")]
    code = {"rule.py":digest("rule.py")}
    if both:
        name = "independent/rule.py"
        rules.append(read_rule(name))
        code[name] = digest(name)
    counts = Counter()
    freq = Counter()
    def verify(label, h, expected=None):
        initial = tuple(h.items())
        solution = known(h) if expected is None else expected
        for q in rules:
            ref = q(h)
            require(type(ref) is dict and solution == ref, (label, h, solution, ref))
            require(all(type(a) is str and type(b) is int for a, b in ref.items()), "output types")
            require(sum(ref.values()) == 10000 and min(ref.values()) > 0, "weight constraints")
            require(tuple(h.items()) == initial, "input mutation")
        counts[label] += 1
        freq[" ".join(sorted(solution))] += 1
    for h in malformed():
        for fn in rules:
            try:
                fn(h)
            except ValueError:
                continue
            raise ValueError("invalid input admitted")
        counts["rejected"] += 1
    up = tuple(float(i) for i in range(1,14))
    down = up[::-1]
    flat = (2.0,)*13
    for vals in product((up,down,flat),repeat=3):
        h = dict(zip(NAMES, vals))
        for names in permutations(NAMES):
            verify("directions_and_key_order", {s:h[s] for s in names})
    # Flat SPY and one outright loser, followed by near-equal prices.
    one_up = nextafter(1.0, inf)
    one_down = nextafter(1.0, 0.0)
    tiny = nextafter(0.0,inf)
    huge = sys.float_info.max
    cases = [
        path(1.0,1.0), path(1.0,2.0), path(1.0,3.0), path(3.0,1.0),
        path(0.5,1.0), path(3.0,6.0), path(2.0,3.0), path(1.0,one_up),
        path(one_down,1.0), path(1.0,one_down), path(tiny, huge), path(huge, tiny),
        path(tiny,1.0), path(tiny,2.0), path(huge/2,huge), path(tiny,2*tiny),
        path(huge/3,huge), path(1.0,huge), path(tiny,nextafter(huge,0.0)),
        path(1.0,1.5), path(1.0,nextafter(1.5,inf)), path(1.0,nextafter(1.5,0.0))
    ]
    for vals in product(cases,repeat=3):
        verify("exact_ratio_grid",dict(zip(NAMES, vals)))
    for vals in product((up,down,flat,path(1.0,one_up)),repeat=3):
        original = dict(zip(NAMES, vals))
        expected = known(original)
        for exps in product((-900,0,900),repeat=3):
            h = {s:tuple(ldexp(n, e) for n in original[s]) for s,e in zip(NAMES,exps)}
            verify("independent_scales",h,expected)
        h = {s:(x[0],)+(tiny,huge)*5+(tiny,x[-1]) for s,x in original.items()}
        verify("interior_values",h,expected)
    for fn in rules:
        h = dict(zip(NAMES,(up,up,flat)))
        out = fn(h)
        out.clear()
        require(fn(h) == {"SPY":8000,"NVDA":1000,"GOOGL":1000}, "shared mutable output")
    return dict(rules=code, method=MARKER, audit=digest("verify.py"),
                comparisons=dict(counts),accepted_weights=dict(freq),
                total_cases=sum(counts.values()), output_mutation_checks=len(rules))


def main():
    require(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site, "Use -B -I -S under 3.12")
    require(sys.argv[1:] in (["lead"],["both"]), "lead or both")
    both = sys.argv[1] == "both"
    row = challenge(both)
    body = (json.dumps(row, indent=2, sort_keys=True)+"\n").encode()
    output = HERE / ("Agreement.json" if both else "Synthetic.json")
    if not output.exists():
        with output.open("xb") as f:
            f.write(body)
    require(output.read_bytes() == body, "evidence changed")
    print(json.dumps(row,sort_keys=True))
    print(output.name, digest(output))


if __name__ == "__main__":
    main()
