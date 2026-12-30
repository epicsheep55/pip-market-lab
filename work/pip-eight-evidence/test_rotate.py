import unittest,random
import rotate as r
from native import T,CH,H,S,D
class BasketTests(unittest.TestCase):
    def setUp(self):
        self.t=r.stamp('2025-02-05')
        self.q={t:(1.,1.,1.,1.,1500.)for t in range(self.t-10*D,self.t+9*D,S)}
        self.sol={t:(61.29,61.29,61.29,61.29,1250.)for t in self.q}
        self.qs={'SOL':self.sol,'JUP':self.q,'PYTH':self.q}
        self.ticks=[(self.t,['JUP'],3)]
    def play(self,m=None):
        return r.run_book(self.qs,self.ticks,self.t,self.t+8*D,0,m or r.BASE)
    def test_limits(self):
        for price in (35,59,61.29,85,200):
            a,err=r.terms(7387100,10**7,'JUP',set(),False,price,r.BASE)
            if a:
                self.assertLessEqual(a[2],min(.82,(7.3871+.01*price)*.1))
            elif price>=85:self.assertEqual(err,'full reserve')
        self.assertEqual(r.terms(7387100,10**7,'JUP',set(),False,62,r.BASE)[1],'15% stop')
    def test_existing_cost(self):
        for held,wrapped,expected in [(set(),False,2),(set(),True,1),({'JUP'},True,0)]:
            a,err=r.terms(7387100,10**7,'JUP',held,wrapped,61.29,r.BASE)
            self.assertEqual(a[1],expected*r.SPL)
    def test_delayed_entry(self):
        self.q[self.t]=(1,99,.02,.02,100)
        a=self.play()
        self.assertEqual(a['exits'],{'time':1})
        self.assertLess(a['net'],0)
        self.assertEqual(a['trades'][0]['buy'],self.t+S)
    def test_resales(self):
        self.ticks.append((self.t+D*4,['JUP'],3))
        x=self.play()
        self.assertEqual(x['n'],2)
        self.assertEqual(x['gas'],10**7-2*r.SPL-4*50000)
        self.assertEqual(x['trades'][1]['deposit'],0)
        self.assertAlmostEqual(x['net'],x['against_idle'])
    def test_stop_low(self):
        self.q[self.t+2*S]=(1,2,.6,1.8,3000)
        z=self.play()
        self.assertEqual(z['exits'],{'stop':1})
        self.assertEqual(z['trades'][0]['legs'][0]['price'],.6)
    def test_early_profit_trail(self):
        self.q[self.t+2*S]=(1,1.51,1,1.5,3000)
        self.q[self.t+3*S]=(1.41,1.5,.99,1.3,3000)
        z=self.play()
        self.assertEqual([l['reason']for l in z['trades'][0]['legs']],['profit 1','trail'])
        self.assertEqual(z['trades'][0]['paid'],150000)
    def test_two_tiers(self):
        for i in range(2,5):self.q[self.t+i*S]=(1.8,1.81,1.7,1.8,2000)
        z=self.play()
        self.assertEqual([l['reason']for l in z['trades'][0]['legs']],['profit 1','profit 2','trail'])
        self.assertEqual(z['trades'][0]['paid'],200000)
        self.assertEqual(sum(l['raw']for l in z['trades'][0]['legs']),z['trades'][0]['raw'])
    def test_stress(self):
        a=self.play()
        self.assertLess(a['stress'],a['net'])
        self.assertLess(a['net'],self.play(r.COST['direct'])['net'])
    def test_unresolved(self):
        for j in range(2,9):del self.q[self.t+j*S]
        self.ticks.append((self.t+4*D,['JUP'],3))
        a=self.play()
        self.assertIsNone(a['net'])
        self.assertIsNotNone(a['incomplete'])
        self.assertEqual(a['n'],0)
    def test_unobserved_entry(self):
        del self.q[self.t+S]
        a=self.play()
        self.assertEqual(a['n'],0);self.assertEqual(a['skipped']['no opening print'],1)
    def test_no_overlap(self):
        self.ticks.append((self.t+D*2,['JUP'],4))
        self.assertEqual(self.play()['skipped']['overlap'],1)
    def test_ties(self):
        d={k:(.10,.05,.01,2.5)for k in ['WIF','JUP','RAY']}
        z=r.select(d,True,.08,random.Random(19))
        self.assertEqual((z[0],z[3],z[5]),('JUP','JUP','JUP'))
        self.assertEqual(r.select({},True,.08,None),[None]*7)
    def test_features(self):
        a=r.history(self.q,self.t)
        self.assertEqual(a,(0.,0.,0.,1.))
        self.q={k:v for k,v in self.q.items()if k<self.t}
        self.assertEqual(r.history(self.q,self.t),a)
        for i in range(1,4):del self.q[self.t-i*S]
        self.assertIsNone(r.history(self.q,self.t))
    def test_forbid_ineligible(self):
        row=lambda x,k,missing:dict(primary=dict(incomplete=missing,n=k,no_best=x,stress=x+.1))
        self.assertEqual(r.choose([row(1,2,False),row(2,24,True),row(10,40,False)])['rankable'],0)
        self.assertEqual(r.choose([row(.05,22,False),row(.1,22,False),row(3.,40,False)])['index'],1)
if __name__=='__main__':unittest.main()
