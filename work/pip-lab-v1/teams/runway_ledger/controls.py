"""PIP-283 synthetic tests. All input values here are invented."""
from collections import Counter
from fractions import Fraction as Q
from random import Random
import unittest

from exact import (Market, TESTS, certify, change, checkpoints, forward, generate,
                   gross, maxima, parse, reverse_sum, schedule, survives, unpack)


def exhaustive(capital, principal, factors):
    """Trial every monthly cent up to failure on small synthetic accounts."""
    results = [None, None, None]
    # The first payment must fit, so one cent above this bound always fails.
    for x in range(int(capital * 100 / 12) + 2):
        balance = capital
        post_payment = []
        for r in factors:
            balance -= Q(12*x, 100)
            post_payment.append(balance)
            balance *= r
        worst = min(*post_payment, balance)
        for k, ok in enumerate((worst >= 0, worst >= principal,
                                worst >= principal and balance >= capital)):
            if ok:
                results[k] = x
    return tuple(results)


class TestLedger(unittest.TestCase):
    def check(self, opening, principal, factors, expected):
        limits = maxima(opening, principal, checkpoints(factors))
        self.assertEqual(limits, expected)
        certify(opening, principal, factors, limits, Counter())

    def test_flat(self):
        self.check(40_000, 40_000, (Q(1),) * 10, (33_333, 0, 0))

    def test_no_growth_but_savings(self):
        flat = (Q(1),) * 15
        self.assertEqual(forward(flat, Q(1), 1_000), 220_000)
        self.assertEqual(forward(flat, Q(998, 1000), 1_000), 219_560)
        self.check(219_560, 220_000, (Q(1),) * 10, (182_966, None, None))

    def test_last_deposit_misses_final_gain(self):
        acc, entry = (Q(2), Q(3)), Q(99, 100)
        self.assertEqual(reverse_sum(acc, entry), (6*entry, 4*entry))
        self.assertEqual(forward(acc, entry, 500, opening=0), 23_760)
        self.assertEqual(forward(acc, entry, 500), 261_360)

    def test_negative_first_year(self):
        self.check(60_000, 40_000, (Q(1, 2), Q(8)), (166_666, None, None))

    def test_first_payment_before_growth(self):
        self.check(12, 11, (Q(1_000_000),), (100, 8, 8))

    def test_final_crash(self):
        self.check(90, 60, (Q(1, 2),), (750, None, None))
        self.check(90, 40, (Q(1, 2),), (750, 83, None))

    def test_terminal_exactly_no_growth(self):
        self.check(120, 40, (Q(2), Q(1, 2)), (666, 444, 0))

    def test_above_target(self):
        self.check(1_000_000, 40_000, (Q(2),), (8_333_333, 8_000_000, 4_166_666))

    def test_cents_at_and_either_side(self):
        for gap in (-1, 0, 1):
            tiny = Q(gap, 10**60)
            self.check(120 + tiny, 0, (Q(1),),
                       (1_000 - int(gap < 0), 1_000 - int(gap < 0), 0))
            self.check(120 + tiny, 120, (Q(1),),
                       (1_000 - int(gap < 0), None if gap < 0 else 0, None if gap < 0 else 0))

    def test_tie_and_improvement(self):
        original = (Q(1, 2), Q(3, 4), Q(3, 4), Q(1, 2))
        out, year = change(original, 1980, {1981: Q(11, 10)})
        self.assertEqual(year, 1981)
        self.assertGreater(forward(out, Q(99, 100), 500), forward(original, Q(99, 100), 500))
        self.assertEqual(out[2:], original[2:])

    def test_cash_and_mix_rates(self):
        toy = Market(Q(2), Q(1), Q(1, 2), Q(3, 2), Q(5, 6))
        for cost in ("Base", "Stress"):
            self.assertEqual(schedule(toy, "Cash", cost), (1, Q(5, 6), Q(5, 6)))
        self.assertEqual(schedule(toy, "Reserve", "Base"),
                         (Q("0.998"), Q("1.995"), Q("1.6932")))
        self.assertEqual(schedule(toy, "Balanced", "Stress"),
                         (Q("0.99"), Q("1.530625"), Q("1.530625")))
        self.assertEqual(schedule(toy, "NoEquity", "Base"),
                         (Q("0.998"), Q("0.996"), Q("0.996")))
        self.assertEqual(schedule(toy, "Equity", "Stress"),
                         (Q("0.99"), Q("1.98"), Q("1.98")))

    def test_source_error(self):
        good = ["1930"] + ["0.00%"] * 23
        self.assertEqual(unpack(good, 1930), Market(1, 1, 1, 1, 1))
        with self.assertRaises(ValueError):
            unpack(good, 1931)
        with self.assertRaises(ValueError):
            unpack(good[:-1], 1930)
        for col, bad in ((17, "-100.00%"), (18, "2.00%"), (20, ""), (4, "x%")):
            row = list(good)
            row[col] = bad
            with self.assertRaises(ValueError):
                unpack(row, 1930)
        for bad in ("", "-104.00%", "1.0%", "2.5", "nan", "1.02%%"):
            with self.assertRaises(ValueError):
                gross(bad)
        with self.assertRaises(ValueError):
            parse("<table></table>")
        with self.assertRaises(ValueError):
            next(generate({}, Counter()))

    def test_bad_payments(self):
        for seq in ([], [Q(0)], [Q(-1)]):
            with self.assertRaises(ValueError):
                checkpoints(seq)
        for amount in (-1, Q(1, 2), 0.1):
            with self.assertRaises(ValueError):
                survives(120, 10, (Q(1),), TESTS[1], amount)

    def test_randomized_exhaustive(self):
        rand = Random(283)
        for i in range(640):
            capital = Q(rand.randrange(0, 1501), 100)
            principal = rand.randrange(0, 17)
            factors = tuple(Q(rand.randrange(1, 25), 10)
                            for _ in range(rand.randrange(1, 8)))
            expected = exhaustive(capital, principal, factors)
            with self.subTest(draw=i):
                self.check(capital, principal, factors, expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
