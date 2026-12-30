from joined import *
from validate_overlap import prove,hurdle,exact_gross
from decimal import Decimal as D,localcontext
import unittest

class Study(unittest.TestCase):
    def test_first(self):
        first=[(1900,1900,True,True,False,4),(1902,1902,True,True,False,8)]
        self.assertEqual(movement(1000,5,True,False,2200,first),('seen',F('-0.2')))
        self.assertEqual(movement(1000,5,True,False,2199,first),('time',None))
        self.assertEqual(movement(1000,5,False,False,2200,first),('initial',None))
        self.assertEqual(movement(1000,5,True,True,2200,first),('conflict',None))
    def test_causality(self):
        early=[(1899,1899,True,True,False,7),(1901,1899,True,True,False,7),(1902,1901,False,True,False,10),
            (1960,1960,True,False,False,5),(2200,2190,True,True,False,8)]
        self.assertEqual(movement(1000,5,True,False,2201,early),('absent',None))
        clash=(2000,1998,True,True,True,1)
        self.assertEqual(movement(1000,5,True,False,2200,[clash,(2100,2100,True,True,False,10)]),('conflict',None))
    def test_defer(self):
        self.assertEqual(list(keep([(0,1),(1,1),(18,2),(1799,1),(1800,1),(1801,2),(1818,2)])),[(0,1),(18,2),(1800,1),(1818,2)])
    def test_counts(self):
        items=[]
        for x,m,t in [('full_impact',F(7,40),620000),('cost',F(1,25),500000),('unsupported_entry',None,750000),('overlap_entry',F(1,4),750000)]:
            items.append(Entry(x,'absent'if m is None else 'seen',m,t,620000))
        c=grouped(items)
        self.assertEqual(c['groups']['complete']['over175'],0)
        self.assertEqual(c['groups']['all']['over4'],2)
        self.assertEqual(c['groups']['incomplete']['over175'],1)
        self.assertEqual(c['groups']['all']['reference']['aligned'],1)
        self.assertEqual(c['groups']['all']['eligible'],4)
        self.assertEqual(c['groups']['all']['known'],3)
        self.assertEqual(c['groups']['all']['lower'],'75.0000000000')
        self.assertEqual(c['groups']['all']['upper'],'100.0000000000')
        self.assertEqual(c['groups']['all']['pct']['omit2'],'4.0000000000')
        self.assertRaises(ValueError,Entry,'cost','seen',None,500000,420000)
        self.assertRaises(ValueError,Entry,'cost','time',F(1),500000,420000)
        self.assertIsNone(group([])['pct']['median'])
    def test_cents(self):
        with localcontext(prec=80):
            for price in [F(i,1000)for i in range(-998,6000,11)]:
                for stress in (0,1):
                    for held in (0,1521825):
                        factor=D('0.9680325452380952')*(D('0.99')if stress else 1)
                        adjusted=D(723662)*factor*(1+D(price.numerator)/D(price.denominator))
                        expected=int(adjusted)-D(723662)-D(held+100000)*D('0.06129')
                        self.assertEqual(F(expected),money(price,held,stress))
    def test_bounds(self):
        for n in range(2,30):
            for u in range(1,n):
                for dep in (0,1521825):
                    p=F(723662)+F(100000+dep)*F('0.06129')
                    total=(n-u)*681231
                    cents=express((F(total,n-u)-p)/10000)
                    x=exact_gross(n-u,cents,dep)
                    self.assertEqual(x,(p,total))
                    for stress in (0,1):
                        c=dict(eligible=n,known=n-u,unseen=u)
                        costs=dict(cents=dict(mean=cents,omit1=cents),held=dep,stress=stress)
                        h=hurdle(c,costs);v=h['additional']
                        self.assertTrue(total+v-1<=n*p<total+v)
                        mul=PRINCIPAL*CUT*F(100-stress,100)
                        for pct,d in [('low_pct',0),('high_pct',u-1)]:
                            self.assertLess(abs(F(h[pct])-100*(F(v+d,u)/mul-1)),F('0.000000001'))
    def test_own_aggregate(self):
        a=prove()
        z=a['hurdles']['aligned']
        self.assertEqual(z['all'][0]['known_gross'],17909537)
        self.assertEqual(z['complete'][0]['known_gross'],3795561)
        self.assertEqual(z['complete'][0]['best_cents'],'30.508000000')
        self.assertEqual(z['complete'][0]['capped_total_cents'],'-6.514500000')
        self.assertEqual(z['all'][2]['additional'],9251564)
        self.assertEqual(z['complete'][2]['additional'],2788949)
if __name__=='__main__':unittest.main()
