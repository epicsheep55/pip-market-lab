"""Synthetic checks only. No market history is loaded by these tests."""
from decimal import Decimal
import unittest

from flow import evaluate, decision_grid, archive_names, native, CH, D, S, T


class Pressure(unittest.TestCase):
    def setUp(self):
        self.t = native.stamp('2025-01-01')
        self.bins = {self.t-i*CH: (72, Decimal(1000), Decimal(500), (1<<72)-1)
                     for i in range(1,5)}
        self.bins[self.t-CH] = (72, 1000, Decimal(550), (1<<72)-1)
        self.q = {self.t-S:(60,60,60,60,500)}

    def check(self):
        return evaluate(self.q, self.bins, self.t)['status']

    def test_exact_thresholds(self):
        self.assertEqual(self.check(), 'signal')
        self.bins[self.t-CH] = (72, 1000, Decimal('549.99999999'), (1<<72)-1)
        self.assertEqual(self.check(), 'inactive')

    def test_prior_dollar_weighting(self):
        self.bins[self.t-2*CH] = (72, 10000, 5500, (1<<72)-1)
        self.bins[self.t-3*CH] = (72, 1000, 400, (1<<72)-1)
        self.assertEqual(self.check(), 'inactive')

    def test_no_future_bar(self):
        before = evaluate(self.q, self.bins, self.t)
        self.bins[self.t] = (72, 100000, 0, (1<<72)-1)
        self.q[self.t] = (60,90,10,12,40)
        self.assertEqual(before, evaluate(self.q, self.bins, self.t))

    def test_gap(self):
        self.bins[self.t-4*CH] = (71, 1000, 500, (1<<71)-1)
        self.assertEqual(self.check(), 'missing')
        del self.bins[self.t-4*CH]
        self.assertEqual(self.check(), 'missing')

    def test_liquidity(self):
        self.q[self.t-S] = (60,60,60,60,499.99)
        self.assertEqual(self.check(), 'liquidity')

    def test_december_archive_switch(self):
        first = native.stamp('2026-11-30')
        names = list(archive_names(first, first+3*D))
        self.assertEqual(names, ['SOLUSDC-5m-2026-11.zip', 'SOLUSDC-5m-2026-12-01.zip',
                                 'SOLUSDC-5m-2026-12-02.zip'])

    def test_embargo(self):
        for period in native.PERIODS:
            lo, hi = native.bounds(period)
            grid = decision_grid(lo, hi)
            self.assertEqual(grid[0], lo)
            self.assertEqual(grid.step, CH)
            self.assertLessEqual(grid[-1]+S+T, hi)
            self.assertGreater(grid[-1]+CH+S+T, hi)

    def test_execution(self):
        lo, hi = self.t, self.t+10*D
        q = {t:(60,60,60,60,1000) for t in range(lo,hi,S)}
        q[lo] = (70,80,45,60,1000)
        checks = [lo, lo+CH, lo+4*D]
        a, b = [native.path(q, checks, lo, hi, native.CASES[z]) for z in ('primary','stress')]
        order = a['trades'][0]
        self.assertEqual((order['buy'],order['entry'],order['sell']), (lo+S,60,lo+S+T))
        self.assertEqual((a['n'], a['skipped']['overlap']), (2,1))
        self.assertLessEqual(order['cash_in']/1e6 + 60*.000804475, .80)
        self.assertLess(b['net'], a['net'])
        self.assertLess(a['net'], 0)


if __name__ == '__main__':
    unittest.main()
