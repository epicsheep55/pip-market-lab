"""Synthetic counterexamples only. Run this file directly with python -B."""
import unittest
from dataclasses import replace
from fractions import Fraction

from audit import CAP, FEE, LOCK, S, STAKE, U, Snapshot, Pair, compare, reconcile

KEY = ('SIM', 'venue-A', 'cash', 6, 'asset', 9)
BUY = Snapshot(KEY, 'block-A', 0, 6)
SELL = Snapshot(KEY, 'block-A', 2, 8)
BASE = Pair(BUY, SELL, 723662, 990, 989, 1, 700528, True, True)


class Audit(unittest.TestCase):
    def check(self, when=2, **changes):
        return compare(replace(BASE, **changes), when, KEY)

    def test_cap_one_micro(self):
        self.assertEqual(STAKE, 723662)
        self.assertEqual(STAKE * U + (LOCK + FEE) * S, 81999915425)
        self.assertGreater((STAKE + 1) * U + (LOCK + FEE) * S, CAP)
        for size in (723661, 723663, 820000):
            self.assertEqual(self.check(stake=size)[1], 'stake')

    def test_documented_fee(self):
        self.assertEqual(1001 - (1001 + 99)//100, BASE.credit_floor)
        self.assertEqual(self.check(), ('comparable', 'snapshot only', (True, True)))
        self.assertEqual(self.check(sell_input=990)[1], 'short')
        self.assertEqual(self.check(sell_input=988)[1], 'partial')
        self.assertEqual(self.check(sell_input=990, extra_base_debit=0)[0], 'comparable')

    def test_unverified_amounts(self):
        for x in (None, False, -1, 1.0, '1'):
            self.assertEqual(self.check(extra_base_debit=x)[0], 'unknown')
        self.assertEqual(self.check(proceeds=None)[0], 'unknown')
        self.assertEqual(self.check(credit_floor=None)[0], 'unknown')
        self.assertEqual(self.check(fixed_purchase=False)[0], 'mismatch')
        self.assertEqual(self.check(fixed_sale=None)[0], 'unknown')
        self.assertEqual(self.check(fixed_sale=False)[0], 'mismatch')

    def test_identity(self):
        for i, other in enumerate(('other', 'venue-B', 'alt', 7, 'new_asset', 8)):
            key = KEY[:i] + (other,) + KEY[i+1:]
            self.assertEqual(self.check(sale=replace(SELL, instrument=key))[1], 'instrument')
        self.assertEqual(self.check(buy=None)[0], 'unknown')
        self.assertEqual(self.check(sale=replace(SELL, state=None))[0], 'unknown')

    def test_half_open_validity(self):
        for t in (1, 6, 7):
            self.assertEqual(self.check(t)[0], 'unknown')
        for t in (2, 5):
            self.assertEqual(self.check(t)[0], 'comparable')
        self.assertEqual(self.check(sale=replace(SELL, state='block-B'))[0], 'unknown')

    def test_two_floors(self):
        for x, outcome in ((693607, (False, False)), (693608, (True, False)),
                           (700063, (True, False)), (700064, (True, True))):
            self.assertEqual(self.check(proceeds=x)[2], outcome)
        self.assertIsNone(self.check(sell_input=990, proceeds=900000)[2])

    def test_sizing_creates_false_pass(self):
        def quote(q):
            return 701 * q - 990
        scaled = quote(1100) * 1000 // 1100
        exact = quote(1000)
        self.assertEqual((scaled, exact), (700100, 700010))
        self.assertEqual(self.check(credit_floor=1000, sell_input=999, proceeds=exact)[2],
                         (True, False))
        self.assertEqual(self.check(credit_floor=1000, sell_input=999, proceeds=scaled)[2],
                         (True, True))
        self.assertEqual(self.check(credit_floor=1000, sell_input=1099,
                                    proceeds=quote(1100))[1], 'short')

    def test_identical_quantity_different_pool(self):
        q = Fraction(49, 100)
        after = Fraction(201, 2)
        self.assertLess(100 * q / (100 + q), q)
        self.assertGreater(after * q / (10000 / after + q), q)

    def test_documented_sale(self):
        row = reconcile(990, 'settled', 990, 700528)
        self.assertEqual(row, dict(free_or_lower_usdc=7643966, free_lamports=8378175,
                                   locked_lamports=1521825, remaining=0,
                                   free_or_lower_value=815746434575, trading_net=-2926300000))
        self.assertEqual(row['free_or_lower_value'] + LOCK * S, 828000000000 + row['trading_net'])

    def test_dust_and_old_inventory(self):
        with self.assertRaises(ValueError):
            reconcile(990, 'settled', 1000, 720000)
        row = reconcile(1020, 'settled', 1000, 720000)
        self.assertEqual(row['remaining'], 20)
        self.assertIsNone(row['trading_net'])

    def test_reverted_and_unconfirmed(self):
        for status, balance in (('failed', 990), ('unconfirmed', None)):
            row = reconcile(990, status)
            self.assertEqual(row['remaining'], balance)
            self.assertIsNone(row['trading_net'])
            self.assertEqual(row['free_or_lower_value'], 745693634575)
            with self.assertRaises(ValueError):
                reconcile(990, status, received=693522)


if __name__ == '__main__':
    unittest.main()
