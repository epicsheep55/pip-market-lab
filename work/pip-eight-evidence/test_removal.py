import unittest,itertools,random
import removal as s
import native as n
class MarginalVoter(unittest.TestCase):
    def test_vetoes(self):
        for m in range(8):
            for ch in ('NY','YN','YA','AY','AA','NN'):
                self.assertFalse(s.vote(ch+'Y'*13,m))
            self.assertTrue(s.vote('Y'*13+'NN',m))
        for m in (-1,8,1.0):
            with self.assertRaises(ValueError):s.vote('Y'*15,m)
    def test_nesting(self):
        for y in range(13):
            for more in itertools.product('YN',repeat=3):
                v='Y'*y+'N'*(12-y)+''.join(more)
                ans=[s.vote(v,m)for m in range(8)]
                for m in range(8):
                    for k in range(8):
                        if k|m==m and ans[m]:self.assertTrue(ans[k])
                self.assertEqual(ans[0],y>=10)
                self.assertEqual(ans[7],v.count('Y')>=13)
    def test_effects(self):
        self.assertEqual(s.effects([1,4,1,4,1,4,1,4]),[3,0,0])
        self.assertEqual(s.effects([0]*7+[3]),[1,1,1])
        self.assertEqual(s.effects([-1]*8),[0,0,0])
    def test_months(self):
        x=[n.stamp(w+'-01')for w in ('2025-01','2025-02','2026-01')]
        full=[a+o for a in x for o in (0,1,2,3,4)]
        m=s.buckets(full,[x[0],x[2],x[2]+4]);r=random.Random(19)
        for _ in range(100):
            t=s.draw(r,m)
            self.assertEqual(len(set(t)),3)
            self.assertTrue(t[0]<x[1]<x[2]<=t[1]<t[2])
        with self.assertRaises(ValueError):s.buckets(full,[x[1]+5])
        with self.assertRaises(ValueError):s.buckets(full,[x[1],x[1]])
    def test_fill_cache(self):
        q={t:(60.,60.3,59.9,60.,850.)for t in range(0,9*n.D,n.S)}
        tsl=[0,n.CH,3*n.D,3*n.D+n.CH]
        x=n.path(q,tsl,0,9*n.D,n.Friction())
        p,f=s.fast(7400000,s.prices(q,tsl),tsl)
        self.assertAlmostEqual(x['net'],p);self.assertEqual(f,2)
        equal=s.thin(q,0,9*n.D,tsl,tsl,p,f,40)
        self.assertEqual(equal['reduced']['equal'],40)
    def test_files(self):
        self.assertEqual(s.digest()[s.BALLOTS],s.HASH)
        self.assertEqual(len(s.choices('ab')[0][0]),107)
        self.assertEqual(len(s.choices('ab')[0][7]),76)
if __name__=='__main__':unittest.main()

