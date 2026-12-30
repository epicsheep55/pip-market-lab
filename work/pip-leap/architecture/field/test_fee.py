"""Synthetic cases only. The real input also passes the four independent evidence checks."""
import unittest
from fractions import Fraction
from fee_limits import *
from prices import scenario,DEPOSITS,RATES

def make(i=0,sale=622222,first=604000,elapsed=1200,passed=False,printed=699999):
    base=dict(first=first,last=sale,initial_stated=first,later_stated=None if sale is None else max(sale,printed))
    z=[scenario(base,f,d) for f in RATES for d in DEPOSITS]
    return dict(index=i,asset=TICKERS[i],block=i//2,lot=410000,public=dict(both=passed),
        first_end=1000 if first else None,last_end=1000+elapsed if sale else None,
        paired=bool(first and sale and 1080<=elapsed<=1320),scenarios=z,**base)
class TestBound(unittest.TestCase):
    def test_equals(self):
        self.assertEqual(category(P),(KEYS[0],None))
        self.assertEqual(category(P+6129),('switch',49999))
        self.assertEqual(outcome(P+6129,50000),0)
    def test_boundaries(self):
        values=(1,620000,620001,620612,620613,626129,626130,999999)
        self.assertEqual([category(v)[0]for v in values],['flat','flat','tiny','tiny','switch','switch','gain','gain'])
    def test_exhaustive(self):
        for v in range(619997,627000):
            tag,n=category(v)
            if n is not None:
                self.assertGreater(Fraction(v-P,10**6),Fraction(2*n*6129,10**11))
                self.assertLessEqual(Fraction(v-P,10**6),Fraction(2*(n+1)*6129,10**11))
            if tag=='switch':self.assertLess(outcome(v,LOW,ONE),0)
    def test_missing(self):
        x=aggregate([make(first=None,sale=None)])
        self.assertEqual(x['missing'],1);self.assertIsNone(x['later']['normal']['total'])
        self.assertEqual(x['details'][0]['group'],'absent')
    def test_incomplete(self):
        x=aggregate([make(first=None)])
        self.assertEqual((x['later']['n'],x['pairs']['n'],x['checked']['n']),(1,0,0))
    def test_time(self):
        x=aggregate([make(0,elapsed=1079),make(1,elapsed=1080),make(2,elapsed=1320),make(3,elapsed=1321)])
        self.assertEqual(x['later']['n'],4)
        self.assertEqual(x['pairs']['n'],2)
    def test_same_cohort(self):
        x=aggregate([make(0,first=593000),make(1,first=595128),make(2,first=595129)])
        self.assertEqual(x['pairs']['groups']['switch'],3)
        self.assertEqual(x['checked']['groups']['switch'],1)
        self.assertTrue(open_bound(593000,LOW,0))
        self.assertFalse(open_bound(593000,NORMAL,0))
    def test_storage(self):
        self.assertFalse(open_bound(999999,NORMAL,1508950))
        self.assertTrue(open_bound(604000,NORMAL,ONE))
    def test_control(self):
        z=[make(0,passed=True),make(1,passed=None),make(2,passed=False),make(3,passed=True,first=None)]
        x=aggregate(z)
        self.assertEqual(x['checked']['groups']['switch'],3)
        self.assertEqual(x['checked']['periods'],2)
        self.assertEqual(x['checked']['assets'],3)
        self.assertEqual((x['one_account'],x['both_passed'],x['unobserved']),(0,1,1))
    def test_remove_best(self):
        z=aggregate([make(i,t) for i,t in enumerate((615000,620000,650000))])
        self.assertEqual(z['later']['free']['total'],'5/2')
        self.assertEqual(z['later']['free']['trimmed'],'-1/2')
        self.assertEqual(z['later']['free']['positive'],1)
        self.assertIsNone(aggregate([make()])['later']['free']['trimmed'])
    def test_indicated(self):
        r=aggregate([make(0,619000,printed=620000),make(1,619000,printed=621000)])
        self.assertEqual(r['later']['stated_flat'],1)
        self.assertEqual(r['later']['groups']['flat'],2)
    def test_tamper(self):
        for k,v in [('paired',False),('asset','XYZ'),('block',3),('index',2),('later_stated',17),('last',601000)]:
            with self.assertRaises(ValueError):aggregate([dict(make(),**{k:v})])
        r=make();r['scenarios'][0]['later_cents']='30'
        with self.assertRaises(ValueError):aggregate([r])
    def test_selection(self):
        q=[make(i,610000,592065) for i in range(11)]+[make(11,640000,595129)]
        t=aggregate(q)
        self.assertEqual([v['openings']for v in t['opening']],[12,1,1])
        self.assertEqual(t['checked']['n'],1)
        self.assertIsNone(t['stable']);self.assertFalse(t['complete'])
        self.assertIsNone(t['omit'][5]['low'])
    def test_omissions(self):
        q=[make(i,619900)for i in range(11)]+[make(11,630000)]
        t=aggregate(q)
        self.assertFalse(t['stable']);self.assertTrue(t['complete'])
        self.assertEqual(Q(t['sums']['low']),Q('0.15452'))
        self.assertEqual(Q(t['omit'][5]['low']),Q('-0.7129'))
        self.assertEqual(Q(t['omit'][5]['free']),-Q(1,10))
        self.assertTrue(aggregate([make(j)for j in range(12)])['stable'])
    def test_ties(self):
        r=aggregate([make(0,626129),make(1,626128),make(2,626130)])
        self.assertEqual((r['ties'],r['later']['groups']['switch']),(1,2))
    def test_availability(self):
        q=aggregate([dict(make(0,None,None),lot=None),make(1,None,None),make(2,None),make(3,first=None),make(4)])
        self.assertEqual(set(q['availability'].values()),{1})
        self.assertEqual(q['missing'],3)
    def test_types(self):
        for v in [True,None,'20',0,-1,1.5,10**17]:
            with self.assertRaises(ValueError):category(v)
if __name__=='__main__':unittest.main()
