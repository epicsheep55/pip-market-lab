"""Synthetic counterexamples with no historical prices."""

import unittest
from arithmetic import F, FEES, SEED, Position, run_year, simulate, timely
from verify import cents, expected_tables, match, pricing


def example(names, factor):
    return [Position(n, F(factor)) if n != '?' else None for n in names]


class Controls(unittest.TestCase):
    def test_dates(self):
        self.assertTrue(timely(2006, '2006-12-28', '2006-12-26'))
        self.assertTrue(timely(2011, '2011-12-29', ''))
        self.assertFalse(timely(2006, '2006-12-29', '2006-12-23'))
        self.assertFalse(timely(2011, '2011-12-30', ''))
        self.assertFalse(timely(2014, '2014-12-08', '2014-12-09'))
        self.assertFalse(timely(2014, '2014-12-01', '2014-11-30'))
        self.assertFalse(timely(2008, '2009-12-15', ''))

    def test_ticket(self):
        for fee in FEES:
            p = Position('AAA', F(1))
            threshold = 26 + 25 * fee
            self.assertEqual(p.proceeds(threshold, fee), 24 - 25 * fee)
            self.assertEqual(p.proceeds(threshold - F('0.01'), fee), threshold - F('0.01'))
            self.assertEqual(run_year(F(8), fee, example('ABC', 10)), 8)
            self.assertEqual(p.proceeds(F(8), fee), 8)
            budget = F(101) + 100 * fee
            self.assertEqual(Position('C', F(3), F(3), 0).proceeds(budget, fee), 300)
            self.assertEqual(Position('D', F(3), F(1), 2).proceeds(budget, fee), 298-200*fee)

    def test_gap_stress_repeat(self):
        cases = {2006: example('CBA', 3), 2007: example('CBA', 3),
                 2008: example('CB?', 2), 2009: example('ABC', 3),
                 2010: example('???', 5), 2011: example('DEF', 1)}
        comparator = {year: Position('benchmark', F(1)) for year in cases}
        for fee in FEES:
            fresh, carry = simulate(cases, comparator, fee)
            self.assertEqual(set(carry), {2006, 2007, 2009, 2011})
            self.assertEqual(fresh[2006]['omit'], 'A')
            self.assertEqual(fresh[2006]['stressed'], (fresh[2006]['end']*2 + SEED)/3)
            self.assertTrue(fresh[2007]['repeat'])
            self.assertFalse(fresh[2009]['repeat'])
            self.assertEqual(carry[2007]['opening'], carry[2006]['end'])
            self.assertEqual(carry[2009]['index_opening'], SEED)
            self.assertEqual(carry[2009]['end'], carry[2006]['end'])
            self.assertEqual(carry[2009]['target'], 88_000)
            self.assertEqual(carry[2007]['target'], 136_000)
            self.assertEqual(fresh[2008]['known']+fresh[2008]['missing_needed'], 88_000)
            self.assertNotIn('end', fresh[2008])
            self.assertNotIn('stressed', fresh[2008])
            self.assertEqual(fresh[2010]['missing_needed'], 88_000)
            self.assertLess(fresh[2011]['spread'], 0)
            self.assertEqual(fresh[2011]['spread'], -F(4)/(1+fee))

    def test_duplicate(self):
        with self.assertRaises(AssertionError):
            simulate({2008: example('AAD', 1)}, {2008: Position('benchmark', F(1))}, FEES[0])

    def test_input_guards(self):
        blank = dict(method='missing', ticker='ABC', start='', end='', percent='',
                     precision='', cash_factor='', tickets='', source='')
        self.assertIsNone(pricing(blank))
        with self.assertRaises(AssertionError):
            pricing(dict(blank, percent='0'))
        complete = dict(blank, precision='0.01', source='synthetic')
        percent = pricing(dict(complete, method='percent', percent='-50'))
        ratio = pricing(dict(complete, method='ratio', start='42', end='21'))
        self.assertEqual(percent, ratio)
        with self.assertRaises(AssertionError):
            pricing(dict(complete, method='ratio', start='42', end='21', tickets='0'))

    def test_table_challenges(self):
        self.assertEqual(cents(F('5.005')), 501)
        self.assertEqual(cents(F('-5.005')), -501)
        cases = {2006: example('CBA', 3), 2007: example('???', 0), 2008: example('ABC', 3)}
        market = {year: Position('benchmark', F(1)) for year in cases}
        fresh, carry = expected_tables(cases, market)
        self.assertIsNone(fresh[2008,5]['repeat'])
        self.assertEqual(carry[2008,20]['years'], 1)
        self.assertEqual(len(carry), 4)
        def display(value):
            if value is None:
                return ''
            if isinstance(value, F):
                return str(F(cents(value), 100))
            return str(value)
        actual = {(y,b):dict(year=str(y),bps=str(b),**{k:display(v) for k,v in row.items()})
                  for (y,b),row in fresh.items()}
        self.assertEqual(match(actual, fresh), 60)
        actual[2007,5]['three'] = '40000'
        with self.assertRaises(AssertionError):
            match(actual, fresh)
        actual[2007,5]['three'] = ''
        actual[2006,20]['index'] = str(F(actual[2006,20]['index']) + F('0.01'))
        with self.assertRaises(AssertionError):
            match(actual, fresh)


if __name__ == '__main__':
    unittest.main()
