"""Synthetic tests without market data."""
import unittest
from model import Account, cents
from run import Decline, streak

def block(month,prices):
    return [(f'2020-{month:02}-{i+1:02}',{'TEST':value}) for i,value in enumerate(prices)]

def seeded(q,mode='immediate',cost='standard'):
    a=Account(cost,mode)
    a.cash=0.
    a.units['TEST']=q
    a.basis['TEST']=40000.
    return a

class Examples(unittest.TestCase):
    def test_cents(self):
        self.assertEqual([cents(v) for v in (-3., 0.,.009,.01,401.299)], [0.,0.,0.,.01,401.29])

    def test_first_month_delayed(self):
        a=Account('standard','delayed')
        first=a.month(block(1,[1,1,1,5]),{'TEST':1},40000,[])
        self.assertFalse(first['eligible'])
        self.assertEqual(a.trigger,'2020-01-04')
        history=[]
        second=a.month(block(2,[5,5,5,5]),{'TEST':1},first['closing'],history)
        self.assertEqual(second['paid'],4000.)
        self.assertEqual(second['sales'],1)
        self.assertEqual(second['closures'],0)
        self.assertEqual(second['pay_date'],'2020-02-04')
        self.assertEqual(a.orders[-1]['settled'],second['pay_date'])
        self.assertAlmostEqual(history[-1][2],history[-2][2])
        # A partial sale leaves the other position's fixed exit fee in reserve.
        self.assertAlmostEqual(second['gain'],-1.)
        self.assertLess(second['realized'],4000.)

    def test_crash_before_cash(self):
        a=seeded(50000)
        result=a.month(block(2,[1,1,1,.4]),{'TEST':1},49974.,[])
        self.assertEqual(result['request'],4000.)
        self.assertEqual(result['paid'],0.)
        self.assertAlmostEqual(a.cash,4000.)
        self.assertLess(result['closing'],40000.)

    def test_distribution_limited(self):
        a=seeded(50000)
        result=a.month(block(2,[1,1,1,.82]),{'TEST':1},49974.,[])
        self.assertGreater(result['paid'],0)
        self.assertLess(result['paid'],4000.)
        self.assertGreaterEqual(result['closing'],40000.-1.e-6)
        self.assertLess(result['closing'],40000.01)

    def test_unit_threshold(self):
        a=seeded(40000)
        self.assertFalse(a.raise_cash('1','4',{'TEST':1},{'TEST':1-24/40000},0))
        self.assertTrue(a.raise_cash('1','4',{'TEST':1},{'TEST':1-25/40000},0))
        self.assertEqual(a.orders[0]['marked'],25.)
        with self.assertRaises(ValueError):
            a.buy('2',{'TEST':1},{'TEST':1},0)

    def test_force_ticket(self):
        a=seeded(40000)
        a.raise_cash('1','4',{'TEST':1},{'TEST':1},3)
        self.assertEqual(a.orders[0]['marked'],25.)
        self.assertEqual(a.orders[0]['closure'],0)
        self.assertEqual(a.cash,0.)

    def test_reserve_not_double_charged(self):
        for cost in ['standard','stress','lower']:
            a=seeded(40000,'retain',cost)
            before=a.value({'TEST':1})
            m=a.month(block(2,[1,1,1,1]),{},before,[])
            self.assertAlmostEqual(m['closing'],before)
            self.assertEqual(m['reserve'],0.)
            self.assertEqual(m['closures'],1)
            self.assertEqual(m['buys'],0)
            self.assertAlmostEqual(m['realized'],before-40000.)

    def test_flat_cash(self):
        a=Account('stress','immediate')
        result=a.month(block(1,[1,1,1,1]),{},40000,[])
        self.assertEqual(result['gain'],0.)
        self.assertEqual(result['paid'],0.)
        self.assertEqual(a.orders,[])

    def test_recovery(self):
        d=Decline()
        for i,v in enumerate([41000.,39000.,38000.,41000.,40000.]):
            d.add(str(i),v)
        self.assertAlmostEqual(d.worst,3000/41000)
        self.assertEqual(d.result()['recovered'],'3')
        self.assertEqual(d.result()['longest_underwater'],2)
        self.assertEqual(d.result()['sessions_underwater_at_end'],1)
        self.assertEqual(streak([1,1,0,1,1,1]),3)

if __name__=='__main__':
    unittest.main(verbosity=2)
