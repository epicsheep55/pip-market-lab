"""PIP-230 reviewer. Synthetic histories only. No other implementation is imported."""
import ast
from collections import Counter, UserDict
from decimal import Decimal
from fractions import Fraction
import hashlib
import itertools
import json
import math
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parent
PIN = '947be819e6e62af437f7f7a20afefee0feeb75ac769d4236da257c7a74754488'
SYM = ('GLD', 'IEF', 'SPY')
LITTLE = math.ulp(0.0)
LARGE = sys.float_info.max
FLAT = (1.0,) * 13
ABOVE = FLAT[:-1] + (math.nextafter(1.0, 2.0),)
BELOW = FLAT[:-1] + (math.nextafter(1.0, 0.0),)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def bind():
    assert (__debug__ and sys.dont_write_bytecode and sys.flags.no_site
            and sys.flags.isolated and sys.version_info[:2] == (3, 12))
    assert digest(ROOT / 'Seal.json') == PIN
    source = json.loads((ROOT / 'Seal.json').read_bytes())
    for name, pin in source['files'].items():
        assert digest(ROOT / name) == pin
    s = (ROOT / 'rule.py').read_text(encoding='utf8')
    assert len(s.splitlines()) < 150
    tree = ast.parse(s)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(a.name == 'math' for a in node.names)
        assert not isinstance(node, (ast.ImportFrom, ast.Global, ast.Nonlocal))
    sys.path.insert(0, str(ROOT))
    import rule
    assert Path(rule.__file__).resolve() == ROOT / 'rule.py'
    assert rule.SYMBOLS == SYM and rule.NAME == 'Stability mix'
    return rule


def exact(path):
    q = tuple(map(Fraction, path))
    return max(1200, sum(int(20000 * abs(b - a) / (a + b) + Fraction(1, 2))
                         for a, b in zip(q, q[1:])))


def oracle(history):
    raw = {k: Fraction(1, exact(history[k])) for k in SYM}
    value = sum(raw.values())
    target = {k: amt * 10_000 / value for k, amt in raw.items()}
    whole = {k: int(amt) for k, amt in target.items()}
    extras = sorted(SYM, key=lambda k: (whole[k] - target[k], k))
    for k in extras[:10000 - sum(whole.values())]:
        whole[k] += 1
    assert sum(whole.values()) == 10000
    return {k: min(5000, whole[k]) if history[k][-1] > history[k][0] else 0 for k in SYM}


def jump(k):
    # One exact k-bp move with a constant first twelve observations.
    return (float(20000 - k),) * 12 + (float(20000 + k),)


def verify():
    rule = bind()
    summary = Counter()
    cases = {}

    def check(group, paths, known=None):
        h = dict(zip(SYM, paths, strict=True))
        prev = h.copy()
        got = rule.weights(h)
        assert type(got) is dict and list(got) == list(SYM)
        assert all(type(v) is int and 0 <= v <= 5000 for v in got.values())
        assert 0 <= sum(got.values()) <= 10000
        expect = oracle(h)
        assert got == expect, (group, got, expect)
        assert rule.weights(dict(reversed(list(h.items())))) == got
        assert h == prev
        if known is not None:
            assert list(got.values()) == list(known), (group, got, known)
            cases[group] = got
        summary[group] += 1
        return got

    # Closed-form stresses whose allocation can be checked by hand.
    check('flat', [FLAT] * 3, (0, 0, 0))
    check('one_float_above', [ABOVE] * 3, (3334, 3333, 3333))
    check('one_float_below', [BELOW] * 3, (0, 0, 0))
    check('trend_after_rounding', [FLAT, ABOVE, ABOVE], (0, 3333, 3333))
    check('one_name', [ABOVE, FLAT, BELOW], (3334, 0, 0))
    check('equal_but_rising', [tuple(float(i) for i in range(1, 14))] * 3,
          (3334, 3333, 3333))
    check('equal_but_falling', [tuple(float(i) for i in range(13, 0, -1))] * 3,
          (0, 0, 0))
    check('cap_equality', [jump(1200), jump(2400), jump(2400)], (5000, 2500, 2500))
    check('cap_and_equal_residue', [jump(1200), jump(6000), jump(6000)],
          (5000, 1429, 1428))
    check('dormant_sleeve', [FLAT, jump(6000), jump(6000)], (0, 1429, 1428))
    check('tiny_and_huge', [(LITTLE,) * 12 + (LARGE,)] * 3, (3334, 3333, 3333))
    check('huge_sum', [(math.nextafter(LARGE, 0.0),) * 12 + (LARGE,)] * 3,
          (3334, 3333, 3333))
    check('intrayear_crash', [(1.0,) * 11 + (LITTLE, 1.0)] * 3, (0, 0, 0))
    extremes = (LITTLE, 1.0, LARGE, 2.0, 0.5, 5e-200, 1e200, 0.875, 100.0, 0.1,
                10.0, 5.0, 0.5)
    check('extremes', [extremes, extremes[::-1], jump(2000)])
    for k in (0, 20, 1199, 1200, 1234, 7999, 9998, 15_000, 19_999):
        a, b = float(40000 - (2 * k + 1)), float(40000 + (2 * k + 1))
        p = (a,) * 12 + (b,)
        assert exact(p) == max(1200, k + 1)
        for v, expect in [(math.nextafter(b, 0.0), k), (b, k + 1),
                          (math.nextafter(b, math.inf), k + 1)]:
            path = p[:-1] + (v,)
            assert rule._score(path) == max(1200, expect) == exact(path)
            check('halfway', [jump(2000), path, jump(2500)])
    for triplet in itertools.product((FLAT, ABOVE, BELOW, jump(100), jump(-100),
                                     jump(2000), jump(9999), jump(19999)), repeat=3):
        check('products', triplet)

    rng = Random(52302026)
    for _ in range(250):
        paths = [tuple(rng.randrange(1, 100001) / 1024 for i in range(13)) for k in SYM]
        normal = check('random', paths)
        shifted = [tuple(math.ldexp(v, power) for v in path)
                   for path, power in zip(paths, (-900, 900, 10))]
        assert normal == check('rescaled', shifted)
    for _ in range(80):
        check('binary_range', [tuple(math.ldexp(rng.uniform(0.5, 1.0), rng.randrange(-1060, 1024))
                                     for i in range(13)) for k in SYM])

    class Spoof(str):
        pass
    class FP(float):
        pass
    class Prices(tuple):
        pass
    class Series(dict):
        pass
    d = dict.fromkeys(SYM, FLAT)
    faults = [[], {}, None, True, UserDict(d), Series(d), {**d, 'OTHER': FLAT},
              {Spoof('GLD'): FLAT, 'IEF': FLAT, 'SPY': FLAT}]
    for s in SYM:
        faults.append({k: v for k, v in d.items() if k != s})
        for bad in (list(FLAT), FLAT[1:], FLAT + (1.0,), Prices(FLAT), 'a', None, True):
            faults.append({**d, s: bad})
        for i in range(13):
            for bad in (0.0, -0.0, -0.1, math.nan, math.inf, -math.inf, '1', True,
                        1, 10**2000, Decimal(1), FP(1.0), complex(1), None):
                faults.append({**d, s: FLAT[:i] + (bad,) + FLAT[i+1:]})
    for item in faults:
        try:
            rule.weights(item)
        except ValueError:
            summary['rejections'] += 1
        else:
            raise AssertionError('malformed input was accepted')

    return dict(seal=PIN, test_sha256=digest(ROOT / 'challenge.py'), examples=cases,
                checks=dict(summary), total=sum(summary.values()), synthetic_only=True)


if __name__ == '__main__':
    obj = verify()
    output = ROOT / 'Checked.json'
    b = (json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=True) + '\n').encode()
    if not output.exists():
        with output.open('xb') as stream:
            stream.write(b)
    assert output.read_bytes() == b
    print(digest(output), obj['total'], obj['checks'])
