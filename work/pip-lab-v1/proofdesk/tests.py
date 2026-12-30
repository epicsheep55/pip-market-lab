from pathlib import Path
import sys,unittest,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
import evidence as e
class Pilot(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(e.limit(10,0,True),0)
        self.assertAlmostEqual(e.limit(10,0,False),1-.025**.1,12)
    def test_one(self):
        self.assertEqual(e.limit(20,20,False),1)
        self.assertAlmostEqual(e.limit(20,20,True),.025**.05,12)
    def test_reversal(self):
        for n,x in [(1,1),(80,5),(200,2),(5000,425)]:
            self.assertAlmostEqual(e.limit(n,x,True),1-e.limit(n,n-x,False),11)
    def test_tail(self):
        for n,x,p in [(10,3,.2),(10,3,.36),(14,1,.03)]:
            for upper in (False,True):
                t=sum(math.comb(n,j)*p**j*(1-p)**(n-j)for j in range(n+1)if(j>=x if upper else j<=x))
                self.assertAlmostEqual(e.one_tail(n,x,p,upper),t,13)
    def test_bad(self):
        for n,k in [(999,1000),(10,-1),(0,0),(1,True),(1,1.),(100000,10000)]:
            with self.assertRaises(ValueError):e.limit(n,k,True)
        for a in [('other',500,10),('short',500,1),('full',0,0),('short',500.,10)]:
            with self.assertRaises(ValueError):e.example(*a)
    def test_same(self):
        a=e.example('short',500,10)
        self.assertEqual(a['point']['received'],0)
        self.assertEqual(a['conservative']['received'],0)
        self.assertLess(a['point']['net'],0)
if __name__=='__main__':unittest.main()
