"""Invented examples for the retrospective monthly bound. No market files."""
from pathlib import Path
from fractions import Fraction
from itertools import product
import math
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ceiling import upper_bound, rolling

HUGE = sys.float_info.max
SMALL = math.ulp(0.0)


class CeilingTests(unittest.TestCase):
    def test_never_lose(self):
        self.assertEqual(upper_bound((31.0,) * 13), 40000)
        self.assertEqual(upper_bound(tuple(map(float, range(13, 0, -1)))), 40000)

    def test_annual_boundary(self):
        start = (5.0,) * 12
        exact = upper_bound(start + (11.0,))
        self.assertIs(type(exact), Fraction)
        self.assertEqual(exact, 88000)
        self.assertLess(upper_bound(start + (math.nextafter(11.0, 0.0),)), 88000)
        self.assertGreater(upper_bound(start + (math.nextafter(11.0, HUGE),)), 88000)

    def test_alternating(self):
        self.assertEqual(upper_bound((7.0, 9.0) * 6 + (7.0,)), 40000 * Fraction(9, 7) ** 6)

    def test_span(self):
        points = (SMALL, HUGE) * 6 + (SMALL,)
        expected = Fraction(40000 * (int(HUGE) << 1074) ** 6)
        self.assertEqual(upper_bound(points), expected)

    def test_overlap(self):
        points = (5.0, 11.0) + (10.0,) * 11 + (13.0, 9.0, 18.0)
        self.assertEqual(rolling(points), (88000, 52000, 52000, 104000))
        self.assertEqual(rolling((5.0,) * 13), (40000,))
        self.assertIs(type(rolling(points)), tuple)
        self.assertEqual(rolling(points), rolling(tuple(4 * v for v in points)))

    def test_all_or_nothing(self):
        points = (1.0,) * 13
        for function in (upper_bound, rolling):
            for malformed in (None, [], {}, list(points), points[:12], (), 0):
                with self.assertRaises(ValueError):
                    function(malformed)
            for v in (False, 3, -1.0, "1.0", 0.0, -0.0, math.inf, -math.inf, math.nan, None):
                for i in range(13):
                    with self.assertRaises(ValueError):
                        function(points[:i] + (v,) + points[i+1:])
        with self.assertRaises(ValueError):
            upper_bound(points + (1.0,))
        with self.assertRaises(ValueError):
            rolling(points * 6 + (math.nan,))

    def test_partial_allocations(self):
        # All possible allocations of 0, 25, 50, 75 and 100 percent in
        # five nonflat intervals, then seven idle intervals. No price files.
        p = (4, 6, 2, 5, 1, 3)
        best = 0
        for weights in product(range(5), repeat=5):
            wealth = Fraction(40000)
            for q, a, b in zip(weights, p, p[1:]):
                wealth *= 1 + Fraction(q * (b - a), 4 * a)
            best = max(best, wealth)
        self.assertEqual(upper_bound(tuple(map(float, p)) + (3.0,) * 7), best)


if __name__ == "__main__":
    unittest.main(verbosity=2)
