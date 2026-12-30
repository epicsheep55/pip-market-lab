import unittest,random,json
import four as f
class FourChecks(unittest.TestCase):
    def setUp(self):
        self.t=f.DEV
        self.p={k:{self.t+i*f.S:(1,1,1,1,10)for i in range(-820,24)}for k in sorted(f.NAMES)}
        self.r={k:{'mint':'x'+k}for k in self.p}
        self.q=self.p['SOLC']
    def pick(self):return f.select(self.p,self.r,self.t,random.Random(19))
    def test_idle(self):self.assertEqual(self.pick(),[None]*4)
    def test_breadth(self):
        for i,k in enumerate(['TWO','JOB','SOLC']):
            self.p[k][self.t-f.S]=(1,2,1,1+i*.01+.01,22)
        self.assertEqual(self.pick()[::2],['SOLC','SOLC'])
        self.assertIn(self.pick()[3],f.NAMES)
    def test_laggard(self):
        self.q[self.t-f.S]=(.89,.91,.89,.9,12)
        self.assertEqual(self.pick()[1],'SOLC')
    def test_no_future(self):
        b=self.pick()
        for k in self.p:self.p[k][self.t]=(1,3,1,3,800)
        self.assertEqual(b,self.pick())
    def test_missing(self):
        del self.q[self.t-f.S*9]
        self.assertIsNone(self.pick())
    def test_no_rent_free(self):
        a=f.starting('ceiling')
        self.assertEqual(f.terms(a,'JOB','ceiling'),(None,'stop at entry'))
        lower=f.terms(a,'JOB','lower')[0]
        self.assertEqual((lower['deposit'],lower['u']),(1521825,703662))
        self.assertAlmostEqual(lower['trigger'],.9954314237)
    def test_reuse_paid_once(self):
        a=f.starting('lower')
        a['bridge']=True;a['held'].add('SOLC')
        self.assertEqual(f.terms(a,'JOB','lower')[0]['deposit'],767350)
        self.assertEqual(f.terms(a,'SOLC','lower')[0]['deposit'],0)
    def test_no_exit(self):
        del self.q[self.t+5*f.S]
        z=f.walk([(self.t,['SOLC']),(self.t+f.H,['SOLC'])],self.p,0,'existing')
        self.assertIsNone(z['net']);self.assertEqual(z['closed'],0)
    def test_gap_low(self):
        self.q[self.t+2*f.S]=(1,1.1,.6,1,1)
        z=f.walk([(self.t,['SOLC'])],self.p,0,'lower')
        self.assertEqual(z['trades'][0]['reason'],'stop')
        self.assertLess(z['net'],-.3)
    def test_overlap(self):
        y=f.walk([(self.t,['SOLC']),(self.t+f.H,['SOLC'])],self.p,0,'existing')
        self.assertEqual(y['blocked']['occupied'],1)
    def test_active_market(self):
        q,r,c=f.tapes('dev',True)
        self.assertEqual(len(q),4)
        self.assertTrue(all(len(x)==999 for x in q.values()))
    def test_earlier_only(self):
        h=f.history(self.q,self.t)
        self.assertEqual(len(h),60)
        self.q[self.t]=(1,2,1,2,5)
        self.assertEqual(h,f.history(self.q,self.t))
    def test_no_short_history(self):
        self.assertIn('reason',f.predict(None,{},self.t))
    def test_consistent_draws(self):
        m=f.machine.engine()
        rep=f.predict(m,self.q,self.t)
        self.assertEqual(rep['skill']['median'],100)
        self.assertEqual(rep['skill']['neither'],1)
        for k in ('independent','blocks','intact'):
            self.assertEqual(rep[k]['score'],0)
            self.assertTrue(rep[k]['cover'])
if __name__=='__main__':unittest.main()
