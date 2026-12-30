"""Offline study checks with fictitious records only."""
import unittest,collections
from fractions import Fraction as F
from counts import analyse,above,hurdle,marks,REQUIRED,RISKS,half,eligible
from record import convert
A=1798416000
def make(t,p='A',x=1,c=None,age=0,ok=True,history=True):
    return dict(pool=(p,),at=A+t,time=A+t-age,cycle=1+t if c is None else c,price=x,
        yes=REQUIRED if ok else RISKS,approved=False,history=history)
def run(rows):return analyse(rows,A,A+7200)
class Test(unittest.TestCase):
    def test_empty(self):
        a=run([])
        self.assertEqual(a['max_gap_seconds'],7200)
        self.assertIsNone(a['strong']['primary']['median_ppm'])
        self.assertIsNone(a['paired']['primary']['low'])
        self.assertIsNone(a['strong']['primary']['stress']['low'])
    def test_endpoints(self):
        for base in (60,480):
            for t in (900,1500):
                for z in (2700,3300):
                    q=run([make(0),make(base),make(base+t,x=0.9),make(base+z,x=1.11)])['strong']
                    self.assertEqual(q['starts'],1)
                    self.assertEqual(q['primary']['median_ppm'],-100000)
                    self.assertEqual(q['secondary']['stress']['cleared'],1)
    def test_outside(self):
        for b in (59,481):
            q=run([make(0),make(b),make(b+1200)])['strong']
            self.assertEqual(q['no_baseline'],1)
        for t in (899,1501):
            q=run([make(0),make(300),make(300+t)])['strong']
            self.assertEqual(q['primary']['missing_after_baseline'],1)
    def test_price_order(self):
        rows=[make(0,x=3),make(60,x=2),make(80,x=1),make(960,x=1),make(980,x=4)]
        self.assertEqual(run(rows[::-1])['strong']['primary']['median_ppm'],-500000)
    def test_first_weak(self):
        v=run([make(0,ok=False),make(1),make(3299,'B'),make(3300,'C')])
        self.assertEqual([v[k]for k in ['starts','other_then_strong']],[2,1])
        self.assertEqual(v['both_other']['starts'],1)
        self.assertEqual(v['strong']['starts'],1)
    def test_broken(self):
        v=run([make(0,history=False),make(21,x=float('nan')),make(39,x=-1),make(56,age=91),make(62,age=-1)])
        self.assertEqual([v[k]for k in ['starts','time_or_price','history_missing']],[0,4,1])
        self.assertTrue(eligible(make(100,age=90)))
    def test_cycle(self):
        q=run([make(0,c=2),make(180,c=1),make(360,c=2),make(1260,c=3)])
        self.assertEqual(q['strong']['baselines'],0)
    def test_pair(self):
        rows=[make(0),make(0,'B',ok=False),make(0,'C',ok=False),make(60),make(260,'B'),make(1000,x=1.00000001),
              make(1160,'B'),make(170,'C'),make(1210,'C',x=2)]
        v=run(rows)
        self.assertEqual(v['paired']['primary']['wins'],1)
        self.assertEqual(v['paired']['baseline_gap']['over_120'],1)
        self.assertEqual(v['paired']['primary']['end_gap']['median_seconds'],160)
        self.assertEqual(v['strong']['primary']['median_ppm'],0)
        self.assertEqual(v['strong']['primary']['up'],1)
    def test_conflict(self):
        v=run([make(0),make(0,'B',ok=False),make(0,'C',ok=False),make(1,'B',x=9,age=1)])
        self.assertEqual(v['conflicted_pools'],1)
        self.assertEqual(v['pre_conflict']['paired_affected'],1)
        self.assertEqual(v['paired']['starts'],1)
    def test_missing(self):
        v=run([make(0),make(0,'B',ok=False),make(60),make(1000,x=2)])
        self.assertEqual(v['paired']['primary']['missing'],1)
        self.assertEqual(v['paired']['primary']['losses_including_missing'],1)
        self.assertEqual(v['other']['primary']['stress']['high'],1)
        self.assertIsNone(v['other']['primary']['stress']['priced_share'])
    def test_floor(self):
        for case,q in [('standard',F(62_620_100,61_752_248)),('stress',F(6_324_010,6_138_155))]:
            self.assertEqual(hurdle(case),q)
            self.assertTrue(above(q,case))
            self.assertFalse(above(q-F(1,10**19),case))
    def test_median(self):
        rows=[]
        for name,x in [('a',0.9999999),('b',1)]:
            rows.extend([make(0,name),make(60,name),make(970,name,x)])
        self.assertEqual(run(rows)['strong']['primary']['median_ppm'],-0.5)
    def test_half(self):
        b=run([]);b['integrity']=True;b['max_gap_seconds']=180
        b['strong'].update(starts=10);b['paired'].update(starts=6)
        b['strong']['primary'].update(priced=8,stress={'cleared':6})
        b['paired']['primary'].update(priced=5,wins=4)
        self.assertTrue(half([b]*5)['all_met'])
        b['strong']['primary']['stress']['cleared']=5
        self.assertFalse(half([b]*5)['all_met'])
        self.assertRaises(ValueError,half,[b]*4)
    def test_bad_period(self):
        self.assertRaises(ValueError,run,[make(7200)])
    def test_preserve_half_ppm(self):
        from counts import midpoint
        self.assertEqual(midpoint([10**40,10**40+1]),str(10**40)+'.5')
        self.assertEqual(midpoint([-10**40,-10**40-1]),'-'+str(10**40)+'.5')
        rows=[]
        for name in ('A','B'):
            rows.extend([make(0,name),make(60,name,x=1e-300),make(980,name,x=1e300)])
        self.assertEqual(run(rows)['strong']['primary']['median_ppm'],(10**600-1)*10**6)
    def test_duplicate(self):
        r=make(1)
        v=convert([r,r],collections.Counter(),A,A+7200)
        self.assertEqual(v['excluded'],{'duplicate':2})
        self.assertFalse(v['integrity'])
if __name__=='__main__':unittest.main()
