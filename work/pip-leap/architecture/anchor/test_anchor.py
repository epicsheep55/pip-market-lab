"""Behavioral checks with independent arithmetic and deliberately missing prices."""
from evaluate import *
from itertools import permutations
import unittest,random
class Proof(unittest.TestCase):
    def test_units(self):
        self.assertEqual(budget()['fee'],306450000)
        self.assertTrue(all(terms(s)[4]for s in FACTORS))
        self.assertEqual(TRIGGER,F(180192561662,205766000000))
        self.assertGreater(C0+FEE,(823064-1)*U)
        self.assertLess(C0+FEE,823064*U)
        self.assertEqual(price(b'1.00010000'),1000100000000)
    def test_first_cross(self):
        a=TRIGGER.denominator;c=TRIGGER.numerator
        series=[(a,a,a)]*720
        series[24]=(a,c+1,c+1)
        self.assertIsNone(crossing(series))
        series[48]=(a,c,c)
        series[72]=(a,c-1,c-1)
        self.assertEqual(crossing(series)['day'],2)
        self.assertFalse(crossing(series)['holds'])
        series[50]=(c,c,c)
        self.assertTrue(crossing(series)['holds'])
        self.assertIsNone(crossing([(a,a,a)]*719+[(c,c,c)]))
    def test_last_open_and_low(self):
        for d in [0,1,29]:
            v=[(10000,9999,10000)]*720
            v[-1]=(7000,10,11000)
            x=outcome(v,d,'raw');self.assertEqual(x[1:5],(719,0,0,1))
            v[-2]=(7000,6000,7100)
            x=outcome(v,d,'raw');self.assertEqual(x[1:5],(718,1,1,0))
            self.assertGreater(x[5],x[0])
    def test_stop_direct(self):
        rng=random.Random(146)
        for s,g in FACTORS.items():
            for d in range(30):
                v=[(100000,100000,100000)]*720
                at=24*d+2
                for j in range(15):
                    start=rng.randint(at,718);o=rng.randint(85000,100000)
                    v[start]=(o,rng.randint(60000,o),100000)
                got=outcome(v,d,s)
                charge=F(0) if s=='raw'else F(6129,2)
                deposit=F(0) if s=='raw'else F(1521825*6129,10**5)
                outlay=P+charge+deposit
                def sell(q):return math.floor(P*g*q/v[at][0])-charge
                first=next((i for i in range(at,719)if sell(v[i][1])<=F(85,100)*outlay),719)
                self.assertEqual(first,got[1])
                val=(sell(v[first][int(first<719)])-outlay)*U
                self.assertEqual(val,got[0])
    def test_averages(self):
        sample=[]
        for i,d in enumerate([None,2,2,1,4]):
            a=dict(asset='Q',b=i,ix=d,missing=[],hit=dict(holds=False),
                values={'primary':[((i+j*j)**2,2,0,0,0,0,99)for j in range(5)]})
            sample.append(a)
        for group in [sample,sample[1:],sample[:-2],sample[-1:]]:
            m=result(group)['means']
            for k in ['uniform','exposed']:
                rows=[r for r in group if k=='uniform'or r['ix']is not None]
                paths=[sum(0 if d is None else r['values']['primary'][d][0]for r,d in zip(rows,perm))
                    for perm in permutations(r['ix']for r in rows)]
                self.assertEqual(F(sum(paths),len(paths)*len(group)),F(m[k]))
        for subset in [[],[dict(missing=[1])]]:
            self.assertFalse(result(subset)['pass'])
    def test_mask(self):
        seq=[(999,999,999)]*12960
        seq[0]=None;seq[-1]=None
        p=grid('A',seq)
        self.assertEqual(p[0]['missing'],[0])
        self.assertEqual(p[-1]['missing'],[719])
        self.assertEqual(result(p)['support'],16)
        self.assertFalse(evaluate(p)['qualified'])
if __name__=='__main__':unittest.main()
