import unittest
import random
from dataclasses import replace
from tape import *
def prior(i,n='x',when=None,result='impact_entry',matched=False,**updates):
    ref=when if when is not None else i*50
    obj=Inputs(n,(n,'pool','quote','dex','program'),500000,i,ref,ref+5,100,1000)
    return Event(replace(obj,**updates),result,matched)
class Repeat(unittest.TestCase):
    def ids(self,rows,count=2):
        a=policy(rows,count)
        self.assertEqual(a,rerun(rows,count))
        return [u[0]for u in a]
    def test_refresh(self):
        items=[prior(i)for i in range(1,8)]
        self.assertEqual(self.ids(items),[3,5,7]);self.assertEqual(self.ids(items,1),[2,4,6])
    def test_change(self):
        for y in (dict(price=100.5),dict(price=99.5),dict(depth=1050),dict(depth=950),
                dict(size=820000),dict(price=0),dict(pool=('x','changed','quote','dex','program'))):
            self.assertEqual(self.ids([prior(1),prior(2),prior(3,**y)]),[])
        self.assertEqual(self.ids([prior(1),prior(2),prior(3,price=100.49,depth=1049)]),[3])
    def test_family(self):
        a=prior(1,result='overlap_entry')
        self.assertEqual(self.ids([a,prior(2),prior(3)]),[])
        self.assertEqual(self.ids([a,prior(2,result='unsupported_entry'),prior(3)]),[3])
    def test_no_peek(self):
        source=[prior(1),prior(2),prior(3),prior(4),prior(5)]
        for tag in ('cost','accepted','incomplete_entry','full_impact','unsupported_exit','other_complete'):
            trial=source.copy();trial[2]=prior(3,result=tag,matched=True)
            self.assertEqual(self.ids(trial),[3,5])
    def test_refresh_repairs(self):
        trial=[prior(i)for i in range(1,7)]
        trial[3]=prior(4,result='cost')
        self.assertEqual(self.ids(trial),[3])
    def test_boundaries(self):
        first=[prior(1),prior(2)]
        for t,k in ((105,[]),(104,[]),(105.001,[3]),(405,[3]),(405.1,[])):
            self.assertEqual(self.ids(first+[prior(3,when=t)]),k)
        first=[prior(1),prior(2,when=750)]
        self.assertEqual(self.ids(first+[prior(3,when=955)]),[3])
        self.assertEqual(self.ids(first+[prior(3,when=955.01)]),[])
    def test_age(self):
        for d in [dict(done=192),dict(done=89),dict(price=float('nan')),dict(size=None)]:
            self.assertEqual(self.ids([prior(1),prior(2,**d),prior(3)]),[])
    def test_prerequisite(self):
        for reason in SKIP:
            self.assertEqual(self.ids([prior(1),prior(2,result=reason),prior(3),prior(4),prior(5)]),[5])
    def test_isolation(self):
        self.assertEqual(self.ids([prior(1),prior(2,'y'),prior(3),prior(4,'y'),prior(5),prior(6,'y')]),[5,6])
    def test_aggregates(self):
        z=run([prior(1),prior(2),prior(3,result='cost',matched=True),prior(4),prior(5,result='full_impact')])
        self.assertEqual(z['two']['count']['both'],2)
        self.assertEqual(z['two']['matches']['cost_or_clear'],1)
        self.assertEqual(z['two']['without_largest'],0)
    def test_unordered(self):
        self.assertRaises(ValueError,run,[prior(2),prior(1)])
        self.assertRaises(ValueError,run,[prior(1),prior(1)])
    def test_synthetic(self):
        rng=random.Random(843)
        for _ in range(90):
            items=[]
            t=90
            for i in range(1,261):
                t+=rng.randrange(11,74)
                items.append(prior(i,rng.choice('aaabbc'),t,result=rng.choice(
                    ['impact_entry']*4+['overlap_entry','cost','skip_sale','incomplete_entry','full_impact']),
                    size=rng.choice([500000]*6+[750000]),price=rng.choice([100,100.25,99.75]),depth=rng.choice([999,1000,1001])))
            for m in (1,2):
                cases=self.ids(items,m)
                self.assertEqual(self.ids(items[:101],m),[t for t in cases if t<=101])
if __name__=='__main__':unittest.main()
