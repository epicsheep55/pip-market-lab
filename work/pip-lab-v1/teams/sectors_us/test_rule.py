"""Offline fixtures for PIP-228. All paths use imaginary observations."""
import ast
from decimal import Decimal
from fractions import Fraction
from itertools import product
import math
from pathlib import Path
import random
import runpy
import sys
import unittest

HERE = Path(__file__).resolve().parent
CODE = HERE / 'rule.py'
SOURCE = runpy.run_path(str(CODE))
weights = SOURCE['weights']
NAMES = tuple('XLB XLE XLF XLI XLK XLP XLU XLV XLY'.split())
SMALL = math.ulp(0.0)
GREAT = sys.float_info.max


def path(start=1., rank=1., last=1.):
    return (start,) + (1.,) * 10 + (rank, last)


def panel(default=path()):
    return dict.fromkeys(NAMES, default)


def oracle(data):
    pool = {t: Fraction(s[-2]) / Fraction(s[0]) for t, s in data.items()
            if min(s[-1], s[-2]) > s[0]}
    return {t: 2500 for t, r in pool.items()
            if sum(u > r or (u == r and k < t) for k, u in pool.items()) < 4}


def valid_probes():
    for take in product((False, True), repeat=9):
        yield {t: path(rank=2. if yes else 1., last=3.) for t, yes in zip(NAMES, take)}
    rng = random.Random(228)
    options = [SMALL, SMALL * 2, .125, math.nextafter(1., 0.), 1.,
               math.nextafter(1., 2.), 3., 4., GREAT / 2, GREAT]
    names = list(NAMES)
    for i in range(2500):
        rng.shuffle(names)
        def scalar():
            return rng.choice(options) if i % 2 == 0 else math.ldexp(
                rng.uniform(.5, 1.), rng.randint(-1000, 1000))
        yield {t: path(scalar(), scalar(), scalar()) for t in names}


def invalid_probes():
    class H(dict):
        pass
    class K(str):
        pass
    class Q(tuple):
        pass
    bad = panel()
    bad[K("XLB")] = bad.pop("XLB")
    yield from (None, [], (), True, {}, dict(XLB=path()), H(panel()), bad,
                {**panel(), 'XLRE': path()}, {**panel(), 'XLC': path()},
                {**panel(), 3: path()})
    for name in NAMES:
        yield {s: path() for s in NAMES if s != name}
        for value in (None, (), Q(path()), list(path()), path()[:-1], path() + (1.,)):
            yield {**panel(), name: value}
    for i in range(13):
        for value in (None, 1, True, False, Decimal('4'), -1., 0., -0., math.nan,
                      math.inf, -math.inf, '3.0', 1j):
            series = list(path())
            series[i] = value
            yield {**panel(path(rank=2., last=3.)), 'XLY': tuple(series)}


class Sector(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(SOURCE['NAME'], 'Four sector leaders')
        self.assertEqual(SOURCE['SYMBOLS'], NAMES)
        src = CODE.read_text(encoding='utf8')
        self.assertLess(len(src.splitlines()), 150)
        self.assertEqual([n.module for n in ast.walk(ast.parse(src))
                          if isinstance(n, ast.ImportFrom)], ['math'])
        self.assertFalse(any(isinstance(n, ast.Import) for n in ast.walk(ast.parse(src))))

    def test_rising_falling_flat(self):
        up = tuple(float(n) for n in range(1, 14))
        self.assertEqual(weights(panel(up)), dict.fromkeys(NAMES[:4], 2500))
        self.assertEqual(weights(panel(up[::-1])), {})
        self.assertEqual(weights(panel()), {})

    def test_gate_opposition_and_skipped_return(self):
        d = panel()
        d.update(XLY=path(1., .5, 100.), XLB=path(1., 100., .9),
                 XLK=path(1., 1., 7.), XLF=path(1., 2., 1.),
                 XLU=path(1., 8., 1.01), XLE=path(1., 2., 100.))
        self.assertEqual(weights(d), {'XLU': 2500, 'XLE': 2500})
        for t in ('XLI', 'XLP', 'XLV'):
            d[t] = path(1., 3., 3.)
        self.assertEqual(weights(d), dict.fromkeys(('XLI','XLP','XLU','XLV'), 2500))

    def test_ties_skip_order_and_levels(self):
        d = {t: path(float(i), float(i)*3, float(i)*4)
             for i, t in enumerate(NAMES[::-1], 1)}
        self.assertEqual(weights(d), dict.fromkeys(NAMES[:4], 2500))
        d['XLY'] = path(1., math.nextafter(3., 4.), 1.001)
        self.assertEqual(weights(d), dict.fromkeys(NAMES[:3]+('XLY',), 2500))

    def test_extreme_ratios(self):
        d = {t: path(SMALL, GREAT*math.ldexp(1., i-8), 1.) for i,t in enumerate(NAMES)}
        self.assertEqual(weights(d), dict.fromkeys(NAMES[-4:], 2500))
        f = math.ulp(1.)
        # Both ratios round to 1+f. The exact lower one is (1+2f)/(1+f).
        d = panel(path(1.+f, 1.+2*f, 3.))
        d['XLY'] = path(1., 1.+f, 3.)
        self.assertEqual((1.+2*f)/(1.+f), 1.+f)
        self.assertLess(Fraction(1.+2*f)/Fraction(1.+f), Fraction(1.+f))
        self.assertEqual(weights(d), dict.fromkeys(NAMES[:3]+('XLY',), 2500))

    def test_independent_scale(self):
        d = {t: path(1., float(i), 2.) for i,t in enumerate(NAMES)}
        d["XLB"] = path(rank=.25)
        q = {t:tuple(math.ldexp(x, i*100-400) for x in s)
             for i,(t,s) in enumerate(d.items())}
        self.assertEqual(weights(d), weights(q))

    def test_no_middle_leak(self):
        d = {t: path(1., float(i+1), 9.) for i,t in enumerate(NAMES)}
        q = {t:(v[0],)+(GREAT,SMALL)*5+v[11:] for t,v in d.items()}
        self.assertEqual(weights(d), weights(q))

    def test_invalid(self):
        items = list(invalid_probes())
        self.assertGreater(len(items), 200)
        for x in items:
            with self.assertRaises(ValueError):
                weights(x)

    def test_sweep(self):
        for h in valid_probes():
            before = h.copy()
            ans = weights(h)
            self.assertIs(type(ans), dict)
            self.assertEqual(ans, oracle(h))
            self.assertEqual(h, before)
            self.assertEqual(ans, weights(dict(reversed(tuple(h.items())))))
            self.assertTrue(all(type(v) is int for v in ans.values()))
            self.assertIn(sum(ans.values()), (0,2500,5000,7500,10000))


if __name__ == '__main__':
    print('invented valid cases', sum(1 for _ in valid_probes()))
    print('invalid cases', sum(1 for _ in invalid_probes()))
    unittest.main(verbosity=2)
