"""Run with Python 3.12 -B. All examples are synthetic."""
import io
import unittest
import zipfile
from fractions import Fraction as Q
from unittest.mock import patch

import audit

class TestArithmetic(unittest.TestCase):
    def read_fake_zip(self, rows):
        z = io.BytesIO()
        with zipfile.ZipFile(z, 'w') as out:
            out.writestr('sample.csv', 'Date,ILS,USD\n'+rows)
        z.seek(0)
        with patch.object(audit, 'ARCHIVE',z):
            return audit.cross_rates()

    def test_cross_orientation_missing_date_and_trailing_data(self):
        fx = self.read_fake_zip('2026-07-01,3,1\n2026-06-30,4.8,1.2\n2026-06-28,3,1\n')
        self.assertEqual(fx,{'2026-06-28':3,'2026-06-30':4})

    def test_refuse_duplicate_day(self):
        with self.assertRaises(AssertionError):
            self.read_fake_zip('2026-06-30,4,1\n2026-06-30,5,1\n')

    def test_refuse_negative_rate(self):
        with self.assertRaises(AssertionError):
            self.read_fake_zip('2026-06-30,-4,1\n')

    def test_subtract_before_haircut(self):
        self.assertEqual(audit.net(105, Q(3), 'base'),Q('298.50'))
        self.assertEqual(audit.net(4, Q(3), 'base'),0)

    def test_hurdle_rounds_up(self):
        self.assertEqual(audit.required(Q(10), Q(3), 'zero'),Q('3.34'))
        self.assertEqual(audit.required(Q(10), Q(4), 'zero'),Q('2.50'))
        self.assertEqual(audit.required(Q(4000),Q('0.8'),'base'),Q('5030.13'))

    def test_missing_january_erases_two_movement_values(self):
        rows = [dict(month=m,opening='40000',closing='40000') for m in audit.MONTHS]
        dates = {m:[m+'-30'] for m in audit.MONTHS}
        dates['2015-12'] = [audit.DATE0]
        rates = {v[0]:Q(4) for m,v in dates.items() if m!='2016-01'}
        with patch.object(audit,'row_set',return_value=rows):
            r = audit.retained('cash','standard',rates,dates,16000)
        self.assertEqual(r['all']['missed'],['2016-01','2016-02'])
        self.assertEqual(r['all']['matched'],124)
        self.assertEqual(r['shekel_gain'],0)

    def test_no_rollover_to_sixth_session(self):
        rows = [dict(month='2026-05',opening='40000',closing='160000',eligible=0,paid='0'),
                dict(month='2026-06',opening='160000',closing='156000',eligible=1,paid='4000',
                     pay_date='2026-06-04')]
        dates = {'2026-05':['2026-05-29'], '2026-06':['2026-06-0'+str(d) for d in (1,2,3,4,5,8)]}
        rates = {d:Q(4) for d in ('2026-05-29','2026-06-04','2026-06-08',audit.DATE1)}
        with patch.object(audit,'row_set',return_value=rows):
            r = audit.payouts('standard','2026-05',rates,dates,16000)
        self.assertEqual(r['pay_zero']['met'],1)
        self.assertEqual(r['next_base']['priced'],0)
        self.assertEqual(r['missing_send'],['2026-06-05'])
        self.assertEqual(r['gain_after_activation_usd'],0)

if __name__=='__main__':
    unittest.main()
