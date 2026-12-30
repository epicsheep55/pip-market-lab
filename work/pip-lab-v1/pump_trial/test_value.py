"""Synthetic cases, before studying outcomes. No trading credentials, transactions or market calls."""
from pathlib import Path
import unittest,sys,math,itertools
from fractions import Fraction as F
sys.path.insert(0,str(Path(__file__).resolve().parent))
import value as m
from collect import inputs,observation
BASE=105280000;EXIT=105250000
R=(20,5,95,0)
P=m.Snapshot(180000000000000,84000000000,60000000000,R)
def call(buy=P,sell=P,case='standard',mode='target_bridge',amount=620000,ext=True):
    return m.session(dict(buy=buy,sell=sell,modern=ext),amount,case,mode,BASE,EXIT)
def ceilq(x):return math.ceil(x)
class Tests(unittest.TestCase):
    def test_marks(self):
        expected,prices=inputs()
        self.assertEqual(prices,[BASE,EXIT])
        self.assertEqual(sum(expected.values()),343964)
    def test_residual(self):
        for z in [1,70,115,27500,100000,1000005,19030071]:
            for r in (R,(0,0,0,0),(2,93,0,30)):
                a,f=m.pay(z,r)
                q=int(F(z*10000,10000+sum(r)))
                expected=tuple(ceilq(F(q*b,10000))for b in r)
                self.assertEqual(f,expected)
                self.assertEqual(a,q-max(0,q+sum(expected)-z))
                self.assertLessEqual(a+sum(f),z)
    def test_exact_lot(self):
        for qty,price,cut in itertools.product(m.PRINCIPAL,[BASE,EXIT,5_000_000],(0,75,150)):
            spend=math.floor(F(qty,price)*10**9*(1-F(cut,10000)))
            x,fees=m.pay(spend,R)
            lot=math.floor(F(x-1,P.y+x-1)*P.x)
            self.assertEqual(m.entry(P,qty,price,cut),('priced',lot))
            sell0=math.floor(F(lot,P.x+lot)*P.y)
            sell1=sell0-sum(ceilq(F(sell0*r,10000))for r in R)
            back=math.floor(F(sell1,10**9)*price*(1-F(cut,10000)))
            self.assertEqual(m.liquidation(P,lot,price,cut),('priced',back))
    def test_capacity(self):
        self.assertTrue(call()['budget'])
        self.assertFalse(call(case='stress')['budget'])
        self.assertEqual(call(case='stress')['result'],'capacity')
        self.assertTrue(call(amount=420000,case='stress')['budget'])
        self.assertLess(call(mode='target')['locked'],call()['locked'])
        self.assertEqual(call(mode='reuse')['locked'],0)
        for ext in (False,True):
            lock=ceilq(F((767350 if ext else 754475)*BASE,10**9))+ceilq(F(754475*BASE,10**9))
            self.assertEqual(call(ext=ext)['locked'],lock)
    def test_missing(self):
        for missing in ['event_exception','same_transaction','rate_change','absent']:
            d=call(sell=missing)
            self.assertEqual(d['result'],'unpriced')
            self.assertNotIn('economic',d)
            self.assertNotIn('spendable',d)
            self.assertEqual(d['zero_economic'],-620000-d['fees'])
            self.assertEqual(d['zero_spendable'],d['zero_economic']-d['locked'])
            self.assertEqual(call(buy=missing,sell=P,case='stress')['result'],'unavailable')
    def test_flat_cost(self):
        d=call()
        self.assertEqual(d['result'],'priced')
        self.assertLess(d['economic'],0)
        self.assertEqual(d['economic']-d['locked'],d['spendable'])
        self.assertEqual(d['fees'],5264+5263)
        self.assertEqual(d['returned']-620000-d['fees'],d['economic'])
    def test_impact(self):
        p=m.Snapshot(10**12,10**6,900000,R)
        self.assertEqual(m.entry(p,420000,BASE,75)[0],'impact')
        z=m.Snapshot(P.x,P.y,1,R)
        self.assertEqual(m.liquidation(z,10**8,EXIT,75)[0],'reserve')
        self.assertEqual(m.liquidation(P,10**13,EXIT,75)[0],'impact')
        with self.assertRaises(ValueError):m.Snapshot(0,1,2,R)
    def test_boundary(self):
        q=m.Snapshot(9900,10000,10000,(0,0,0,0))
        self.assertEqual(m.liquidation(q,100,10**9,0),('priced',100))
        b=m.Snapshot(9899,10000,10000,(0,0,0,0))
        self.assertEqual(m.liquidation(b,100,10**9,0)[0],'impact')
    def test_outcomes(self):
        d=call()
        o=m.combine([d,call(sell='missing'),call(buy='miss'),call(case='stress')])
        self.assertEqual(o['outcomes'],dict(priced=1,unavailable=1,unpriced=1,capacity=1))
        self.assertEqual(o['economic']['total'],d['economic'])
        self.assertEqual(o['economic']['total']-o['held'],o['spendable']['total'])
        self.assertIsNone(m.combine([call(buy='none')])['economic']['total'])
    def test_transition(self):
        old=dict(tx=(1,1),tag='none',post=(12000,300),rates=R)
        n=dict(tx=(1,2),tag='none',prior=(12000,300),rates=R,physical=220)
        self.assertEqual(observation(old,n),m.Snapshot(12000,300,220,R))
        self.assertEqual(observation(old,dict(n,physical=221)).y,300)
        self.assertEqual(observation(old,dict(n,prior=(12000,301))),'reserve_change')
        self.assertEqual(observation(old,dict(n,rates=(20,5,75,0))),'rate_change')
        self.assertEqual(observation(old,dict(n,tx=(1,1))),'same_transaction')
        self.assertEqual(observation(dict(old,tag='multi'),n),'event_exception')
        self.assertEqual(observation(None,n),'no_predecessor')
if __name__=='__main__':unittest.main()
