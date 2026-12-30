import unittest,math,random
import native as m
from native import S,T,H,D,CH
class NativeChecks(unittest.TestCase):
    def setUp(self):
        self.lo=m.stamp("2025-01-01")
        self.hi=self.lo+10*D
        self.q={t:(60,60,60,60,999)for t in range(self.lo-31*D,self.hi,S)}
        self.real=m.CASES['primary']
    def walk(self,fr=None,ticks=None):
        return m.path(self.q,ticks or [self.lo],self.lo,self.hi,fr or self.real)
    def test_entry_delayed(self):
        self.q[self.lo]=(60,72,40,54,1000)
        self.q[self.lo+S]=(61,61,61,61,1000)
        a=self.walk()['trades'][0]
        self.assertEqual(a['buy'],self.lo+S)
        self.assertEqual(a['entry'],61)
        self.assertEqual(a['reason'],'time')
    def test_flat_loses_net(self):
        v=self.walk()
        self.assertEqual(v['n'],1)
        self.assertAlmostEqual(v['fees'],.006)
        self.assertLess(v['net'],-.0074)
        self.assertAlmostEqual(v['net'],v['vs_idle'])
    def test_stop_low_and_priority(self):
        self.q[self.lo+2*S]=(60,90,45,72,1000)
        tr=self.walk()['trades'][0]
        self.assertEqual(tr['reason'],'stop')
        self.assertEqual(tr['exit'],45)
    def test_target_close_is_lower(self):
        self.q[self.lo+S]=(60,79,55,61,1000)
        tr=self.walk()['trades'][0]
        self.assertEqual(tr['exit'],61)
        self.assertEqual(tr['reason'],'target')
    def test_capped_target(self):
        self.q[self.lo+S]=(60,79,55,78,1000)
        self.assertAlmostEqual(self.walk()['trades'][0]['exit'],70.8)
    def test_final_candle(self):
        self.q[self.lo+T]=(61,61,61,61,2000)
        self.assertEqual(self.walk()['trades'][0]['exit'],61)
    def test_no_future(self):
        self.q[self.lo-S]=(59,65,59,64,10000)
        before=m.flags(self.q,self.lo)
        self.q={k:v for k,v in self.q.items()if k<self.lo}
        self.assertEqual(before,m.flags(self.q,self.lo))
    def test_gap_blocks(self):
        del self.q[self.lo+D]
        with self.assertRaises(ValueError):m.candidates(self.q,self.lo,self.hi)
    def test_no_overlap(self):
        v=self.walk(ticks=[self.lo,self.lo+S,self.lo+T,self.lo+T+S,self.lo+T+CH])
        self.assertEqual(v['n'],2)
        self.assertEqual(v['skipped']['overlap'],3)
    def test_temporary_within_cap(self):
        self.assertEqual(m.affordability(7387100,10000000,61.29,50000),(750000,None))
        self.assertEqual(m.affordability(7000000,10000000,100,50000,full=True)[1],'full reserve')
        self.assertEqual(m.affordability(7000000,1000000,61,50000)[1],'gas')
        self.assertEqual(m.affordability(100000,10000000,61,50000)[1],'ticket')
        for i in range(100,30000,19):
            p=i/100;u,r=m.affordability(7100200,10000000,p,50000)
            if u:self.assertTrue(.42<=u/1e6 and u/1e6+.000804475*p<=min(.82,(7.1002+.01*p)*.1)+1e-12)
    def test_network_and_lock(self):
        a=self.walk(m.CASES['locked'],[self.lo,self.lo+4*D])
        self.assertEqual(a['gas'],10000000-4*50000-754475)
        self.assertAlmostEqual(a['locked'],.000754475*60)
        self.assertAlmostEqual(a['vs_idle'],a['net'])
    def test_stress_cash(self):
        self.assertLess(self.walk(m.CASES['stress'])['net'],self.walk()['net'])
        self.assertLess(self.walk(m.CASES['both'])['net'],self.walk(m.CASES['limits'])['net'])
    def test_peek_end(self):
        with self.assertRaises(ValueError): self.walk(ticks=[self.hi-T])
    def test_attribution(self):
        self.q[self.hi-S]=(110,110,110,110,1000)
        a=self.walk()
        self.assertAlmostEqual(a['vs_idle'],a['ending_dollars']-a['passive_dollars'])
        self.assertAlmostEqual(a['vs_idle'],a['net']-.005)
        self.assertLess(a['net'],0)
    def test_frozen(self):
        m.check_seal()
    def test_rank_training_only(self):
        record=lambda x,n:{k:dict(n=n,net=x,no_best=x-.1)for k in m.CASES}
        self.assertEqual(m.winner([record(10,19),record(2,20),record(2,20)])[0],1)
        self.assertEqual(m.winner([record(-.1,21),record(-.2,30)])[0],0)
    def test_intervals(self):
        self.assertEqual(m.ci([],self.lo,self.hi),[0,0])
        ds=[dict(net=.05,sell=k+D)for k in range(self.lo,self.hi,D)]
        for x in m.ci(ds,self.lo,self.hi):self.assertAlmostEqual(x,.5)
if __name__=='__main__':unittest.main()
