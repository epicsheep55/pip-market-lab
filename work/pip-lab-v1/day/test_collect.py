"""Synthetic decisions and receipt integrity. Never inspects the running app."""
from pathlib import Path
import unittest,sys,copy
from collections import Counter
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import collect as c
sys.path.pop(0)
c.guard()
sys.path.insert(0,str(c.LAB/'visits'))
from test_review import fake
sys.path.pop(0)
A,B=c.periods[5]
names=set(c.reader.NAMES)
extras=sorted(names-c.reader.MINIMUM)
def row(t,skip=()):
    return c.gate.decorate(c.reader.parse,fake(t-1,names-set(skip)))
def run(*rows,issues=None):
    return c.compute(5,list(rows),Counter()if issues is None else issues)

class Check(unittest.TestCase):
    def test_prior(self):
        u='83508d09edaf5764c00b173384a16988dc2520dd60e17647538b774d67c28fae'
        v='33123a5a3abe0542a40d2e90d7fdeb1ee0a076dfb5b9a332bbb523b3eb8c2f66'
        q=c.confirmed(c.LAB/'visits/window-0.json',u)
        y=c.confirmed(c.LAB/'gate/window-0.json',v)
        self.assertEqual((u,0,c.CLASS,c.ORIGINAL),(y['source'],y['index'],y['method'],q['pin']))
        s=c.window(0,q['summary'],y['counts'])
        self.assertEqual([s['totals'][k]for k in ('rows','gate_yes','gate_no','gate_same_three','gate_three_no','histories')],[120,7,113,98,113,120])
    def test_bad_digest(self):
        with self.assertRaises(ValueError):c.confirmed(c.LAB/'visits/window-0.json','0'*64)
    def test_empty(self):
        q=run()
        v=c.total([q,None],5)
        self.assertEqual((v['longest_bound'],v['best'],v['recorded'],v['missing'],v['totals']['rows'],v['regular']),(B-A,None,1,[6],0,0))
        self.assertEqual(set(v['negative']),names)
        self.assertIsNone(c.total([None],6)['totals'])
    def test_times(self):
        self.assertEqual([b-a for a,b in c.periods],[1200]+[5400]*4+[7200]*8+[5400])
        self.assertEqual(sum(b-a for a,b in c.periods),85800)
    def test_left_closed(self):
        d=c.window(5,*run(row(A-1),row(A),row(B-1),row(B)))
        self.assertEqual(d['totals']['rows'],2)
        self.assertEqual(d['gap'],B-1-A)
        self.assertFalse(d['regular'])
    def test_twenty(self):
        d=c.window(5,*run(row(A),row(A+1199),row(A+1200),row(A+2399),row(A+2400)))['totals']
        self.assertEqual((d['first_pool'],d['first_20m'],d['repeats']),(1,3,4))
    def test_dup(self):
        d=run(row(A+9),row(A+9),row(A+12))
        self.assertEqual(d[0]['excluded']['duplicate'],2)
        self.assertEqual(c.window(5,*d)['totals']['rows'],1)
    def test_required(self):
        for k in c.reader.MINIMUM:
            with self.subTest(k=k):
                d=c.window(5,*run(row(A+1,[k,extras[0]])))['totals']
                self.assertEqual((d['ten'],d['required'],d['approved'],d['other_ten']),(1,0,0,int(k=='MACRO_CHIEF')))
                self.assertEqual(d['both'],int(k not in c.reader.VETOES))
    def test_tally_does_not_force_approval(self):
        d=c.window(5,*run(row(A+10,extras[:2]),row(A+25)))['totals']
        self.assertEqual((d['rows'],d['ten'],d['required'],d['approved']),(2,2,2,0))
    def test_route_overlap(self):
        d=c.window(5,*run(row(A+1,c.gate.ROUTE)))['totals']
        self.assertEqual((d['gate_three_no'],d['gate_same_three'],d['route_three_no']),(0,0,1))
    def test_unknown(self):
        d=c.window(5,*run(row(A+10,['MACRO_CHIEF'])))
        self.assertEqual(d['causes'],{'unknown':1})
    def test_wrong_period(self):
        with self.assertRaises(ValueError):c.validate(6,*run(row(A)))
    def test_failed_closed(self):
        v,g=run(row(A))
        for key,bad in [('histogram',[0]*13),('best',True),('stored_approvals',1),('negative',{'unexpected':2})]:
            d=copy.deepcopy(v);d['all'][key]=bad
            with self.subTest(key=key),self.assertRaises(ValueError):c.validate(5,d,g)
        y=copy.deepcopy(g);y['mandatory_except_gate']['totals']['ten_plus']=0
        with self.assertRaises(ValueError):c.validate(5,v,y)
    def test_invalid_types(self):
        for value in (1.5,-1,True,'arbitrary text',{'invalid key':9}):
            with self.assertRaises(ValueError):c.fixed_only(value)
    def test_plan(self):
        self.assertEqual(c.design()['gate'],c.CLASS)
        self.assertEqual(c.design()['original'],c.ORIGINAL)

if __name__=='__main__':unittest.main()
