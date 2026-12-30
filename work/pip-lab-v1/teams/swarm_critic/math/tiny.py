"""Exhaustive challenges on toy sizes outside the study."""
from pathlib import Path
from decimal import Decimal, localcontext
from itertools import product
import sys, unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from law import best,binom,normalized

class Tiny(unittest.TestCase):
    def test_bad(self):
        for bad in ((1,1,0),(True,0,1),(1,2,1),(0,1,1),(1,-1,1),(2,1,3.0)):
            with self.assertRaises(ValueError):binom(*bad)
        for bad in (0,False,-1,1.0,0.5):
            with self.assertRaises(ValueError):best(([1,1],2),bad)
        for bad in (([3,-1],2),([0],0),([1,1],3)):
            with self.assertRaises(ValueError):normalized(bad)
            with self.assertRaises(ValueError):best(bad,3)

    def test_winner(self):
        with localcontext() as decimal_context:
            decimal_context.prec=60
            for n,a,b,k in [(2,1,2,3),(2,1,3,3),(3,2,3,2),(1,0,2,3),(1,2,2,3),(3,1,2,1)]:
                totals=[0]*(n+1)
                for seq in product(range(b),repeat=k*n):
                    totals[max(sum(x<a for x in seq[i:i+n]) for i in range(0,k*n,n))]+=1
                want=[Decimal(t)/sum(totals) for t in totals]
                got=best(binom(n,a,b),k)
                for u,v in zip(want,got,strict=True):
                    self.assertLess(abs(u-v),Decimal('1E-55'))
                if k==1:self.assertEqual(want,normalized(binom(n,a,b)))

if __name__=='__main__': unittest.main()
