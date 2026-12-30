"""Synthetic independent challenge, no market or strategy-lead inputs."""
from contextlib import redirect_stdout, redirect_stderr
import copy
import decimal
from fractions import Fraction
import io
import json
import math
from pathlib import Path
import random
import sys
import unittest

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import rule

NAMES = tuple("XLB XLE XLF XLI XLK XLP XLU XLV XLY".split())
LOW = math.ulp(0.0)
HIGH = sys.float_info.max
NEXT = math.nextafter(1., 2.)
SEED = 228
RANDOM = 1500


def sample(base=1., prior=2., last=3.):
    return (base,) + (1.,) * 10 + (prior, last)


def constant(*v):
    return dict.fromkeys(NAMES, sample(*v))


def outcome(h):
    scores = [(Fraction.from_float(v[-2]) / Fraction.from_float(v[0]), k)
              for k, v in h.items() if v[0] < v[-2] and v[0] < v[-1]]
    return dict.fromkeys([k for _, k in sorted(scores, key=lambda a: (-a[0], a[1]))[:4]], 2500)


class Challenge(unittest.TestCase):
    def check(self, h, expected=None):
        copy_h = copy.deepcopy(h)
        truth = outcome(h)
        if expected is not None:
            self.assertEqual({k: 2500 for k in expected}, truth)
        out = rule.weights(h)
        self.assertEqual(out, truth)
        self.assertEqual(list(out), list(truth))
        self.assertIs(type(out), dict)
        self.assertTrue(all(type(x) is int and x == 2500 for x in out.values()))
        self.assertLessEqual(sum(out.values()), 10000)
        self.assertEqual(list(copy_h.items()), list(h.items()))
        return out

    def test_metadata(self):
        self.assertEqual(rule.NAME, "Four sector leaders")
        self.assertEqual(rule.SYMBOLS, NAMES)

    def test_rising_and_falling(self):
        up = tuple(float(i) for i in range(1, 14))
        self.check(dict.fromkeys(NAMES, up), NAMES[:4])
        self.check(dict.fromkeys(NAMES, up[::-1]), [])
        self.check(constant(1., 1., 1.), [])

    def test_alphabetical_proportional_tie(self):
        h = {k: sample(i * 1., i * 2., i * 4.) for i, k in enumerate(reversed(NAMES), 1)}
        self.check(h, NAMES[:4])

    def test_latest_veto_and_not_a_score(self):
        h = constant(1., 1., 2.)
        h["XLY"] = sample(1., HIGH, 1.)
        h["XLU"] = sample(1., 2., HIGH)
        h["XLP"] = sample(1., 3., NEXT)
        self.assertEqual(list(self.check(h, ["XLP", "XLU"])), ["XLP", "XLU"])

    def test_eligibility_boundaries(self):
        h = constant(2., 1., HIGH)
        h["XLI"] = sample(1., NEXT, NEXT)
        h["XLB"] = sample(1., 1., NEXT)
        h["XLE"] = sample(1., NEXT, 1.)
        h["XLF"] = sample(1., HIGH, math.nextafter(1., 0.))
        self.check(h, ["XLI"])

    def test_cutoff_rounding(self):
        # 1+eps and (1+2eps)/(1+eps) are one step apart at both endpoints.
        # Their float quotients collide, though the first exact ratio is larger.
        next2 = math.nextafter(NEXT, 2.)
        self.assertEqual(NEXT, next2 / NEXT)
        h = constant(1., 1., 1.)
        for k in NAMES[:3]:
            h[k] = sample()
        h["XLI"] = sample(NEXT, next2, 2.)
        h["XLY"] = sample(1., NEXT, 2.)
        self.check(h, ["XLB", "XLE", "XLF", "XLY"])

    def test_extreme_quotient(self):
        h = {k: sample((9-i) * LOW, HIGH, 1.) for i, k in enumerate(NAMES)}
        self.assertTrue(all(math.isinf(v[11]/v[0]) for v in h.values()))
        self.check(h, NAMES[-4:])

    def test_extreme_products(self):
        for factor in (LOW, math.ldexp(1., 1020)):
            h = {k: sample(factor, (2+i) * factor, 2 * factor) for i,k in enumerate(NAMES)}
            self.check(h, NAMES[-4:])
        edge = math.nextafter(math.ldexp(1., -1021), 0.)
        self.check(constant(edge, math.nextafter(edge, 1.), 1.), NAMES[:4])

    def test_cash_when_no_additional_positions(self):
        h = constant(1., .5, .5)
        for n in range(5):
            self.assertEqual(sum(self.check(h).values()), n * 2500)
            h[NAMES[n]] = sample()

    def test_scale_and_ignore_middle_prices(self):
        h = {k: sample(1., 1. + i, 4.) for i,k in enumerate(NAMES)}
        scaled = {k: tuple(math.ldexp(v, 150*i-600) for v in prices)
                  for i,(k, prices) in enumerate(h.items())}
        h2 = {k: (v[0],) + (HIGH, LOW) * 5 + v[11:] for k,v in h.items()}
        self.assertEqual(self.check(h), self.check(scaled))
        self.assertEqual(self.check(h), self.check(h2))

    def test_decimal_context_isolation(self):
        with decimal.localcontext() as ctx:
            ctx.prec = 2
            ctx.Emax, ctx.Emin = 2, -2
            ctx.rounding = decimal.ROUND_DOWN
            for x in ctx.traps:
                ctx.traps[x] = True
            ctx.clear_flags()
            before = str(ctx)
            self.check(constant(LOW, HIGH, 1.))
            self.assertEqual(before, str(ctx))

    def test_invalid_type(self):
        class Map(dict):
            pass
        class Label(str):
            pass
        class Sequence(tuple):
            pass
        h = constant()
        for bad in [None, Map(h), [], tuple(h.items()), {}, {**h, "Q": sample()},
                    {k:v for k,v in h.items() if k != "XLI"},
                    {Label(k): v for k,v in h.items()}, {**h,"XLY": list(sample())},
                    {**h,"XLY": Sequence(sample())}, {**h, "XLY": sample()[:12]},
                    {**h, "XLY": sample() + (1.,)}, {**h,"XLY": None}]:
            with self.assertRaises(ValueError):
                rule.weights(bad)

    def test_each_observation(self):
        class Price(float):
            pass
        for k in NAMES:
            for i in range(13):
                for x in (None, 0., -0., -1., 1, True, "1", math.inf, -math.inf, math.nan, Price(1.)):
                    h = constant()
                    h[k] = sample()[:i] + (x,) + sample()[i+1:]
                    with self.assertRaises(ValueError):
                        rule.weights(h)

    def test_rational_crosscheck(self):
        rng = random.Random(SEED)
        def pick():
            if rng.randrange(3):
                return math.ldexp(1. + rng.random(), rng.randrange(-1074, 1024))
            return rng.choice((LOW, HIGH, 1., NEXT, 2., .5, 3.))
        for _ in range(RANDOM):
            h = {k: sample(pick(), pick(), pick()) for k in rng.sample(NAMES, 9)}
            self.check(h)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Use Python 3.12 without optimization")
    report = io.StringIO()
    with redirect_stdout(report), redirect_stderr(report):
        trial = unittest.TextTestRunner(stream=report, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Challenge))
    if not trial.wasSuccessful() or trial.skipped:
        raise RuntimeError(report.getvalue())
    print(json.dumps(dict(seed=SEED, rational_comparisons=RANDOM, passed=trial.testsRun,
                         invalid_price_checks=9*13*11, failures=0, skipped=0), sort_keys=True))
