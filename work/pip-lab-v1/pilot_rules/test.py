"""Pure fixtures. No private session state or archived price results."""
from pathlib import Path
from fractions import Fraction as F
import unittest,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from track import picks,reserve,code,Snapshot
from stage import *

def observation(amount):
    return Snapshot(1,amount,amount,(0,0,0,0))
class Check(unittest.TestCase):
    def test_sources(self):self.assertTrue(code()['study'])
    def test_cap(self):
        self.assertEqual([v['required']for v in reserve(105280000)],['931664','951664'])
        self.assertEqual([v['fit']for v in reserve(80000000)],[False,False])
        self.assertEqual([v['fit']for v in reserve(61000000)],[True,True])
    def test_prices(self):
        q=Position(100,9800,10000)
        self.assertIsNone(q.signal(F(117)))
        self.assertEqual(q.signal(F(120)),TP1)
        self.assertEqual(q.signal(F(85)),HALT)
        self.assertTrue(q.post(TP1,50,6300,300))
        self.assertEqual(q.signal(F(140)),TP2)
        self.assertEqual(q.signal(F(126)),TRAIL)
        self.assertEqual(q.signal(F(72)),HALT)
        self.assertTrue(q.post(TP2,25,3531,31))
        self.assertIsNone(q.signal(F(200)))
        self.assertEqual(q.signal(F(180)),TRAIL)
    def test_odd_sizes(self):
        p=Position(101,990,1010)
        self.assertEqual(p.sell_amount(TP1),50)
        self.assertFalse(p.post(TP1,50,700,101))
        self.assertEqual(p.left,101)
        self.assertTrue(p.post(TP1,50,610,10))
        self.assertEqual(p.sell_amount(TP2),25)
        self.assertTrue(p.post(TP2,25,360,10))
        self.assertEqual(p.sell_amount(TRAIL),26)
        self.assertTrue(p.post(TRAIL,26,1,20))
        self.assertEqual(p.snapshot()['closed_change'],(610-10)+(360-10)+(1-20)-1010)
    def test_one(self):
        q=Position(1,100,125)
        self.assertEqual(q.sell_amount(TP1),1)
        self.assertFalse(q.post(TP1,1,150,1))
        self.assertTrue(q.post(TP1,1,151,1))
        self.assertEqual(q.snapshot()['closed_change'],25)
    def test_timing(self):
        seq=[(60,observation(7)),(69,observation(17)),(70,'fee'),(71,observation(234)),(90,observation(112)),(94,observation(244)),(100,'end')]
        q=list(picks(seq,10,{60:20},100))
        self.assertEqual(q,[(10,0,'fee',20),(20,None,'blank_interval',None),(30,0,observation(112),20)])
        self.assertEqual(list(picks(seq,30,{60:20},94)),[q[-1]])
    def test_gap(self):
        q=Position(11,90,110)
        rows=[(10,0,observation(10),10**9),(20,None,'blank_interval',None),(30,1,observation(12),10**9)]
        r=simulate(q,rows,lambda p,n,m:('priced',64,4))
        self.assertEqual(r['until_gap']['state']['remaining'],11)
        self.assertEqual(r['conditional']['remaining'],6)
        self.assertIsNone(r['conditional']['closed_change'])
        self.assertEqual(F(r['conditional']['realized']),10)
        self.assertEqual(F(r['conditional']['unallocated']),60)
    def test_rejected_sale(self):
        rows=[(10,0,observation(10),10**9)]
        q=Position(11,120,150)
        r=simulate(q,rows,lambda p,n,m:('impact',0,1))
        self.assertEqual(r['counts'],{'sale_failed':1})
        self.assertEqual(r['conditional']['remaining'],11)
    def test_no_credit(self):
        p=Position(5,500,590)
        p.post(TP1,2,400,20)
        z=p.snapshot()
        self.assertEqual(z['sale_proceeds'],400)
        self.assertEqual(z['available_change'],-210)
        self.assertEqual(F(z['unallocated']),354)
        self.assertEqual(F(z['realized']),144)
if __name__=='__main__':unittest.main()
