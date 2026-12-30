"""Synthetic edge cases. Requires only locally installed modules."""
from copy import deepcopy
import datetime as dt
from decimal import Decimal as D
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import BENCH, FUNDS, validate
from reference import BUDGET, COSTS, breadth, episodes, price_episodes, signal


class IndependentChallenge(unittest.TestCase):
    def test_strict_boundary(self):
        self.assertEqual(signal([8.0]*200), [None]*199 + [0])
        self.assertEqual(signal([8.0]*199 + [math.nextafter(8.0, 9.0)])[-1], 1)
        self.assertEqual(signal([8.0]*199 + [math.nextafter(8.0, 7.0)])[-1], 0)

    def test_moving_window(self):
        self.assertEqual(signal([1.0] + [4.0]*200)[-2:], [1, 0])
        self.assertEqual(signal([sys.float_info.max]*199 + [1.0])[-1], 0)

    def test_breadth_mask(self):
        indices = {t: [2.0]*199 + [float(i+1)] for i, t in enumerate(BENCH)}
        _, votes = breadth(list(range(200)), indices)
        self.assertEqual(votes, [None]*199 + [2])
        self.assertEqual(episodes(1, 3, [2, 3, 4, 4]), ([(2, 3)], set()))

    def test_future_insensitive(self):
        common = [8.0]*200 + [9.0]*50
        self.assertEqual(signal(common), signal(common + [2.0])[:-1])
        self.assertEqual(episodes(1, 4, [0, 3, 2, 4, 4]), episodes(1, 4, [0, 3, 2, 0, 1]))

    def test_invalid(self):
        for x in (float('nan'), float('inf'), -1.0, None, 0.0, True):
            with self.assertRaises(ValueError):
                signal([1.0]*199 + [x])
        with self.assertRaises(ValueError):
            episodes(1, 3, [None, 3, 4, 4])

    def test_calendar(self):
        d = dt.date(2026,6,1)
        prices = {k: [1.0, 2.0] for k in BENCH + FUNDS}
        rows = [dict(Date=str(day), **{k: float(i+1) for k in FUNDS}) for i, day in enumerate([d,d+dt.timedelta(days=1)])]
        for bad in ([d], [d,d], [d,d+dt.timedelta(days=2)]):
            with self.assertRaises(ValueError):
                validate(bad, prices, rows)
        for k in BENCH + FUNDS:
            altered = deepcopy(prices)
            altered[k][1] = None if k in BENCH else 2.1
            with self.assertRaises(ValueError):
                validate([d,d+dt.timedelta(days=1)], altered, rows)

    def test_settlement(self):
        self.assertEqual(episodes(1, 6, [4,0,3,4,3,0,4]), ([(1,2),(5,6)], {3,4}))

    def test_revoked_before_release(self):
        self.assertEqual(episodes(1, 6, [4,0,3,4,0,4,4]), ([(1,2)], {3,4}))

    def test_terminal_buy_cancelled(self):
        self.assertEqual(episodes(1, 3, [0,0,4,4]), ([], set()))
        self.assertEqual(episodes(1, 3, [4,0,4,4]), ([(1,2)], set()))

    def test_liquidation_once(self):
        days = [dt.date(2020,1,29) + dt.timedelta(days=i) for i in range(5)]
        terms = dict(strategy='breadth', cost='standard')
        acct, months, rows = price_episodes(days, [D(10)]*5, 1, 4, [(1,4)], set(), terms)
        fee, rate = COSTS['standard']
        expected = (BUDGET-fee) / (1+rate) * (1-rate) - fee
        self.assertEqual(acct['cash'], expected)
        self.assertAlmostEqual(acct['fees'], BUDGET - expected, places=28)
        self.assertEqual(months[-1]['net'], 0)
        self.assertEqual(months[-1]['closures'], 1)
        self.assertEqual(acct['exposed'], 3)
        self.assertEqual(len(rows), 1)

    def test_running_drawdown(self):
        days = [dt.date(2020,1,29) + dt.timedelta(days=i) for i in range(5)]
        terms = dict(strategy='breadth', cost='standard')
        acct, months, _ = price_episodes(days, list(map(D, [10,10,20,10,22])), 1, 4, [(1,4)], set(), terms)
        self.assertGreater(acct['drawdown'], D('.50'))
        self.assertLess(acct['drawdown'], D('.51'))
        self.assertEqual(months[1]['drawdown'], acct['drawdown'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
