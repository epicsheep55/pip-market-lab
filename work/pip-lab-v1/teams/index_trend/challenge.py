"""Deterministic PIP-226 synthetic checks only. No saved or current prices."""
from pathlib import Path
import ast
from decimal import Decimal
from fractions import Fraction
import math
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rule

IN = {"SPY": 10000}
OUT = {}
LO = math.ulp(0.0)
HI = sys.float_info.max


def rising():
    return tuple(float(i) for i in range(1, 14))


class Checks(unittest.TestCase):
    def check(self, seq, expected):
        original = {"SPY": seq}
        result = rule.weights(original)
        self.assertIs(type(result), dict)
        self.assertEqual(result, expected)
        self.assertTrue(all(type(value) is int for value in result.values()))
        self.assertEqual(original, {"SPY": seq})
        self.assertIs(original["SPY"], seq)
        result["SPY"] = -1
        self.assertEqual(rule.weights(original), expected)

    def test_contract(self):
        self.assertEqual(rule.NAME, "S&P 500 trend")
        self.assertEqual(rule.SYMBOLS, ("SPY",))
        source = (HERE / "rule.py").read_text(encoding="utf-8")
        self.assertLess(len(source.splitlines()), 150)
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom):
                self.assertIn(node.module, ("math", "statistics", "decimal"))
            self.assertNotIsInstance(node, ast.Import)

    def test_rising_falling_flat(self):
        self.check(rising(), IN)
        self.check(rising()[::-1], OUT)
        self.check((11.0,) * 13, OUT)

    def test_ratio_not_latest_change(self):
        # The latest close fell but remains above the mean, and vice versa.
        self.check((1.0,) * 11 + (10.0, 9.0), IN)
        self.check((10.0,) * 11 + (1.0, 2.0), OUT)
        # One large outlier overrules a majority of lower closes.
        self.check((1.0,) * 11 + (50.0, 5.0), OUT)

    def test_exact_boundary(self):
        # The immediately preceding nine sum to 45. Equal, higher, lower.
        history = (9.0,) * 3 + tuple(float(x) for x in range(1, 10))
        for last, expected in [(5.0, OUT), (math.nextafter(5.0, HI), IN),
                               (math.nextafter(5.0, 0.0), OUT)]:
            self.check(history + (last,), expected)
        for prior, expected in [(1.0, OUT), (math.nextafter(1.0, HI), OUT),
                                (math.nextafter(1.0, 0.0), IN)]:
            self.check((1.0,) * 3 + (prior,) + (1.0,) * 9, expected)

    def test_influence_each_observation(self):
        for column in range(13):
            for candidate in (0.5, 2.0):
                h = [1.0] * 13
                h[column] = candidate
                take = (column == 12 and candidate > 1) or (3 <= column < 12 and candidate < 1)
                self.check(tuple(h), IN if take else OUT)

    def test_exact_scale(self):
        for seq, expected in ((rising(), IN), (rising()[::-1], OUT),
                              (rising()[:-1] + (8.0,), OUT)):
            for scale in (-1074, -1022, -311, 0, 253, 1020):
                self.check(tuple(math.ldexp(n, scale) for n in seq), expected)

    def test_extreme_span(self):
        self.check((LO,) * 12 + (HI,), IN)
        self.check((HI,) * 12 + (LO,), OUT)
        self.check((HI,) * 13, OUT)
        self.check((LO,) * 13, OUT)
        self.check((HI,) * 3 + (LO,) + (HI,) * 9, IN)
        self.check((LO,) * 12 + (LO + LO,), IN)
        # A conventional average can round an exact near tie to equality.
        self.check((1.0,) * 3 + (LO,) + (LO * 2,) * 9, IN)
        # The nine previous closes sum to nine plus one subnormal.
        self.check((1.0,) * 3 + (2.0, LO) + (1.0,) * 7 + (1.0,), OUT)
        self.check((1.0,) * 3 + (8.0, LO) + (1.0,) * 7 + (1.0,), OUT)

    def test_shape(self):
        class SubDict(dict):
            pass

        class SubTuple(tuple):
            pass

        class SubString(str):
            pass

        for h in (None, (), "SPY", [], {}, {"spy": rising()}, {"SPY ": rising()},
                  {1: rising()}, {SubString("SPY"): rising()}, {"SPY": list(rising())},
                  {"SPY": rising(), "QQQ": rising()}, SubDict(SPY=rising()),
                  {"SPY": SubTuple(rising())}, {"SPY": None}, {"SPY": ()},
                  {"SPY": rising()[:-1]}, {"SPY": rising() * 2}):
            with self.assertRaises(ValueError):
                rule.weights(h)

    def test_invalid_every_slot(self):
        class SubFloat(float):
            pass

        invalid = (True, 1, None, "1", -1.0, -0.0, 0.0, float("nan"), float("inf"),
                   -float("inf"), Decimal("1"), Fraction(1), SubFloat(1), object())
        for x in invalid:
            for pos in range(13):
                seq = rising()
                with self.assertRaises(ValueError):
                    rule.weights({"SPY": seq[:pos] + (x,) + seq[pos + 1:]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
