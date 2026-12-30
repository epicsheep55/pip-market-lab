import unittest
from itertools import product
import attribution as a
import timing_math as m
from test_timing import sample

class Diagnostics(unittest.TestCase):
    def test_algebra(self):
        for p,q,k,l,z in product((.03,1,10,500),(.01,11,50),(.4,.9),(.1,.8),(.05,100)):
            mid,spread,net=a.explain(p,p*k,q,q*l,z)
            self.assertEqual(mid+spread,net)
            self.assertEqual(net,m.result(q,z)-m.result(p,z))
    def test_pure(self):
        self.assertEqual(a.explain(3,1,4,2,10)[1],0)
        self.assertEqual(a.explain(3,2,4,1,10)[0],0)
    def test_no_rows(self):
        out=a.describe(dict(rows=[],marks={},results=m.report([])))
        self.assertIsNone(out['mean_mid'])
        self.assertEqual(out['lost'],[0,0])
    def test_bounds(self):
        seen=0
        for d,b in product([None,99,99.8,101],[None,99,100,101]):
            obs=[]
            if d is not None:obs.append([161,160,d,d-1,d])
            if b is not None:obs.append([1005,1000,b,b,b+1])
            rows=[m.measure(sample,obs)]
            out=a.describe(dict(rows=rows,marks={'0':obs},results=m.report(rows)))
            for v,e in product([d] if d else [85,99.8,102],[b] if b else [93,100,107]):
                first=m.result(99.8,e)>0;last=m.result(v,e)>0
                for key,flag in [('lost',first and not last),('gained',not first and last)]:
                    low,high=out[key]
                    self.assertTrue(low<=int(flag)<=high)
                    seen+=1
        self.assertEqual(seen,72)
if __name__=='__main__':unittest.main()
