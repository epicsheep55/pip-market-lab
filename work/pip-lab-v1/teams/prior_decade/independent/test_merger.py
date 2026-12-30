"""Exercise the actions supplement with exact values and deliberately bad cases."""

import unittest
from merger import F, Merger, from_register
from arithmetic_action import FEES, Position, SEED, simulate


class Actions(unittest.TestCase):
    def test_one_payment_including_half_cent(self):
        # 10 original shares at $10, 2.5 successor shares, $3.825 rounds to $3.83.
        action = Merger('M', F(10), F(12), F('4.123456'), F(1,4), F('7.65'))
        for fee in FEES:
            funds = 101 + fee * 100
            ex = action.exchange(funds, fee)
            self.assertEqual(ex.old_shares, 10)
            self.assertEqual(ex.delivered, 2)
            self.assertEqual(ex.residual, F(1,2))
            self.assertEqual(ex.fraction_payment, F('3.83'))
            self.assertEqual(ex.cash, F('41.23456'))
            self.assertEqual(ex.sale, 24)
            self.assertEqual(ex.exit_fee, 1 + 24*fee)
            self.assertEqual(ex.net, F('68.06456') - 24*fee)
            self.assertEqual(action.rank_factor(funds, fee), F('0.6906456'))
            self.assertEqual(action.proceeds(F(8), fee), 8)

    def test_partial_original_shares(self):
        action = Merger('M', F(10), F(11), F(5), F(1,4), F(8))
        for fee in FEES:
            ex = action.exchange(106 + 105*fee, fee)
            self.assertEqual(ex.old_shares, F('10.5'))
            self.assertEqual(ex.delivered, 2)
            self.assertEqual(ex.fraction_payment, 5)
            self.assertEqual(ex.cash, F('52.5'))
            self.assertEqual(ex.net, F('78.5') - 22*fee)

    def test_no_whole_shares_and_no_fraction(self):
        action = Merger('M', F(10), F(11), F(5), F(1,4), F(8))
        for fee in FEES:
            small = action.exchange(31 + 30*fee, fee)
            self.assertEqual(small.delivered, 0)
            self.assertEqual(small.net, 21)
            exact = action.exchange(41 + 40*fee, fee)
            self.assertEqual(exact.delivered, 1)
            self.assertEqual(exact.fraction_payment, 0)
            self.assertEqual(exact.net, 30-11*fee)

    def test_gross_ranking(self):
        action = Merger('S', F(10), F(10), F(9), F(1,4), F(8))
        picks = [Position('A', F('1.1')), action, Position('B', F('0.9'))]
        for fee in FEES:
            fresh, carry = simulate({2013:picks}, {2013:Position('index',F(1))}, fee)
            self.assertEqual(fresh[2013]['omit'], 'S')
            delta = action.proceeds(SEED/3, fee)-SEED/3
            self.assertEqual(fresh[2013]['end']-carry[2013]['stressed'], delta)

    def test_wrong_security(self):
        with self.assertRaises(AssertionError):
            from_register(dict(signal_year='2012', rank='2', ticker='X'),{})


if __name__ == '__main__':
    unittest.main()
