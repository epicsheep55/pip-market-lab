"""Synthetic dollar balances. No original market input is required."""
from pathlib import Path
from decimal import Decimal as D
import unittest,sys,random
sys.path.insert(0,str(Path(__file__).resolve().parent))
from engine import capacity,build_capital,available,TINY
zero,one=D(0),D(1)
class TestReal(unittest.TestCase):
    def test_no_growth(self):
        self.assertEqual(capacity(D(40000),zero,zero,(one,)*10),33333)
        self.assertEqual(capacity(D(40000),D(40000),D(40000),(one,)*10),0)
    def test_collection(self):
        self.assertEqual(build_capital((D(2),D(3)),one,1000),288000)
        self.assertEqual(build_capital((D(2),D(3)),D('.99'),1000),D(285120))
    def test_immediate(self):
        self.assertEqual(capacity(D(40000),D(40000),D(40000),(D(12),)*10),0)
        self.assertEqual(capacity(D(50000),D(40000),D(40000),(D(12),)*10),83333)
    def test_cash_loss(self):
        self.assertIsNone(capacity(D(40000),D(40000),D(40000),(D('.98'),)))
    def test_early_loss(self):
        self.assertIsNone(capacity(D(70000),D(40000),D(40000),(D('.5'),D(3))))
        self.assertGreater(capacity(D(70000),D(40000),D(70000),(D(3),D('.5'))),0)
    def test_exact(self):
        self.assertEqual(capacity(D('48.000'),zero,zero,(one,)*2),200)
        self.assertEqual(capacity(D('47.999'),zero,zero,(one,)*2),199)
    def test_reversal(self):
        self.assertEqual(capacity(D(306000),D(220000),D(306000),(D('1.02'),)*10),50000)
    def test_bad(self):
        for invalid in [(),(0,),(D(0),),(D(-1),),(D('NaN'),),(D('Infinity'),)]:
            with self.assertRaises(ValueError):capacity(one,one,one,invalid)
            with self.assertRaises(ValueError):build_capital(invalid,one,0)
        for q in [1.5,-1,True]:
            with self.assertRaises(ValueError):build_capital((one,),one,q)
    def test_random(self):
        rng=random.Random(888)
        for _ in range(500):
            b=D(rng.randrange(1000,400000))
            p=D(rng.randrange(0,100000))
            factors=tuple(D(rng.randrange(40,221))/100 for i in range(rng.randrange(1,24)))
            d=capacity(b,p,max(b,p),factors)
            def forward(cents):
                w=b
                for v in factors:
                    w-=D('.12')*cents
                    if w+TINY<p:return False
                    w*=v
                return w+TINY>=max(b,p)
            if d is None:self.assertFalse(forward(0))
            else:
                self.assertTrue(forward(d))
                self.assertFalse(forward(d+1))
if __name__=='__main__':unittest.main()
