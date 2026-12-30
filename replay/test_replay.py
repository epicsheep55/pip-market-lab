"""Auditable controls for the teaching fixture. Run python -m unittest replay.test_replay."""
from dataclasses import replace
from fractions import Fraction as F
from math import prod
import unittest

from .example import CRYPTO, STOCKS, compare, replay, select


class ReplayTests(unittest.TestCase):
    def test_gross_matches_hand_calculation(self):
        stock = (10050, 9980, 10170, 9920)
        coin = (10100, 9950, 10000, 10600, 9800)
        self.assertEqual(replay(STOCKS, charge=False)[-1].cash,
                         1000 * prod(F(p, 10000) for p in stock))
        self.assertEqual(replay(CRYPTO, charge=False)[-1].cash,
                         8 * prod(F(9, 10) + F(p, 100000) for p in coin))

    def test_joint_worst_day_and_ties(self):
        self.assertEqual([r.columns for r in replay(STOCKS)],
                         [(0, 1), (0, 2), (1, 2), (0, 1)])
        tied = tuple(replace(bar, closes=(100, 100, 100)) for bar in STOCKS.bars[:4])
        self.assertEqual(select("Stocks", tied), (0, 1))

    def test_breakout_requires_price_and_volume(self):
        window = CRYPTO.bars[:4]
        self.assertEqual(select("Crypto", window), (0,))  # exactly 1.5 times
        for last in (replace(window[3], closes=(window[2].high,)),
                     replace(window[3], volume=149)):
            self.assertEqual(select("Crypto", (*window[:3], last)), ())
        skipped = replay(CRYPTO)[2]
        self.assertEqual((skipped.principal, skipped.fees, skipped.change), (0, 0, 0))

    def test_selection_ignores_entry_and_all_later_bars(self):
        for case in (STOCKS, CRYPTO):
            baseline = replay(case)
            for i, expected in enumerate(baseline):
                cutoff = 6 * i + 4
                future = tuple(replace(b, closes=(7000,) * len(b.closes), high=7100, volume=1)
                               for b in case.bars[cutoff:])
                changed = replay(replace(case, bars=case.bars[:cutoff] + future))
                self.assertEqual(changed[:i], baseline[:i])
                self.assertEqual(changed[i].columns, expected.columns)

    def test_each_side_charged_once_and_cash_carried(self):
        for case in (STOCKS, CRYPTO):
            cash = case.start
            for r in replay(case):
                if r.columns:
                    fixed = case.flat * len(r.columns)
                    buy_cost = fixed + case.rate * r.principal
                    self.assertEqual(r.principal + buy_cost, case.fraction * cash)
                    i = 6 * (r.number - 1)
                    buy, sell = case.bars[i + 4:i + 6]
                    shares = [r.principal / len(r.columns) / buy.closes[j] for j in r.columns]
                    proceeds = sum(q * sell.closes[j] for q, j in zip(shares, r.columns))
                    self.assertEqual(r.fees, buy_cost + fixed + case.rate * proceeds)
                    cash += proceeds - r.principal - r.fees
                self.assertEqual(cash, r.cash)

    def test_cost_and_concentration_each_reverse_the_result(self):
        for case, winner in ((STOCKS, 3), (CRYPTO, 4)):
            best, paths = compare(case)
            self.assertEqual(best, winner)
            self.assertGreater(paths["Gross"][-1].cash, case.start)
            for key in ("After costs", "Gross without best", "Net without best"):
                self.assertLess(paths[key][-1].cash, case.start)
            for original, omitted in (("Gross", "Gross without best"),
                                      ("After costs", "Net without best")):
                full, gap = paths[original], paths[omitted]
                self.assertEqual(gap[best-1].cash, gap[best-2].cash)
                self.assertEqual(gap[best-1].fees, 0)
                self.assertNotEqual(gap[best].principal, full[best].principal)
                self.assertNotEqual(gap[-1].cash, full[-1].cash - full[best-1].change)

    def test_invalid_data_stop_the_run(self):
        bars = STOCKS.bars
        for bad in (bars[:-1], bars[:4] + bars[10:], (*bars[:-1], bars[-2]),
                    (*bars[:-1], replace(bars[-1], closes=(100, 0, 100))),
                    (*bars[:-1], replace(bars[-1], closes=(100, 100)))):
            with self.assertRaises(ValueError):
                replay(replace(STOCKS, bars=bad))
        with self.assertRaises(ValueError):
            replay(replace(CRYPTO, flat=F(1)))


if __name__ == "__main__":
    unittest.main()
