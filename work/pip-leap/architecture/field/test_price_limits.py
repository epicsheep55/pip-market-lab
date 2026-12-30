"""Check the wallet-sized display against the analytical integer boundaries."""
import unittest
from display import bands
from prices import scenario,DEPOSITS,RATES
from fractions import Fraction as Q

def at(n,storage,fee):
    r=dict.fromkeys(('first','last','initial_stated','later_stated'),n)
    return scenario(r,fee,storage)

class TestBand(unittest.TestCase):
    def cases(self):
        for rate in RATES:
            for deposit in DEPOSITS:
                yield rate,deposit,bands(rate,deposit)
    def test_locked_prices(self):
        self.assertEqual(bands(50000,0)['recovery'],595129)
        self.assertEqual(bands(50000,0)['gain'],626130)
        self.assertEqual(bands(5000,0)['recovery'],592371)
        self.assertEqual(bands(5000,0)['gain'],620613)
    def test_gap(self):
        for fee,storage,b in self.cases():
            v=b['recovery']
            self.assertTrue(at(v,storage,fee)['gap'])
            self.assertFalse(at(v-1,storage,fee)['gap'])
    def test_gain(self):
        for fee,storage,b in self.cases():
            v=b['gain']
            self.assertGreater(Q(at(v,storage,fee)['later_cents']),0)
            self.assertLessEqual(Q(at(v-1,storage,fee)['later_cents']),0)
    def test_stop(self):
        for fee,storage,b in self.cases():
            v=b['stop_min']
            if storage>1000000:
                self.assertIsNone(v)
                self.assertFalse(at(1000000,storage,fee)['stop'])
            else:
                self.assertTrue(at(v,storage,fee)['stop'])
                self.assertFalse(at(v-1,storage,fee)['stop'])
    def test_recovery_is_not_profit(self):
        for fee,storage,b in self.cases():
            v=b['recovery']
            p=at(v,storage,fee)
            self.assertLess(Q(p['later_cents']),0)
            self.assertLess(v,b['gain'])
    def test_absent(self):
        for fee,storage,_ in self.cases():
            p=at(None,storage,fee)
            for key in ('gap','stop','bounds','later_cents','now_cents'):self.assertIsNone(p[key])
if __name__=='__main__':unittest.main()
