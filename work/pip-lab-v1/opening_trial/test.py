"""Independent checks on local inputs, time mappings and malformed synthetic rows."""
from pathlib import Path
import unittest,sys
from collections import Counter
from types import SimpleNamespace as Obj
sys.path.insert(0,str(Path(__file__).resolve().parent))
import replay as r
A=r.START
B=r.END
def t(s,ix,fail=False):
    return Obj(ts=s,slot=ix,idx=2,seq=0,venue='pumpswap',failed=fail,pool=None,migration_pool=None)
def d(i):return Obj(slot=i,idx=2,seq=0,venue='pumpswap')
def source():return [t(A-1,1),t(A,2),t(A+1,3,True),t(B-1,4),t(B,5)],[d(1),d(2),d(4),d(5)]
def joint(tx,dt):
    report=Counter(o_projected=len(tx),d_projected=len(dt))
    return list(r.join(tx,dt,report)),report
class Test(unittest.TestCase):
    def test_verify(self):
        r.verified()
    def test_units(self):
        self.assertEqual(r.ENT-r.SHIFT,A+305)
        self.assertEqual(r.OUT-r.SHIFT,A+1205)
        for i in (0,1,299,300,301,304,305,364,365,1204,1205,1264,1265,2699):
            self.assertEqual(A+i+r.SHIFT,1792106100+i)
    def test_slice(self):
        x,y=source()
        rows,counts=joint(x,y)
        self.assertEqual((len(rows),counts['failed'],counts['landed']),(3,1,2))
        self.assertIsNone(rows[1][1])
    def test_failed_has_detail(self):
        x,y=source();y.insert(2,d(3))
        with self.assertRaises(ValueError):joint(x,y)
    def test_missing(self):
        x,y=source()
        for z in (1,2):
            with self.assertRaises(ValueError):joint(x,y[:z]+y[z+1:])
    def test_no_boundary(self):
        x,y=source()
        with self.assertRaises(ValueError):joint(x[:-1],y)
        with self.assertRaises(ValueError):joint(x[1:],y)
    def test_wrong(self):
        x,y=source()
        y[1].venue='curve'
        with self.assertRaises(ValueError):joint(x,y)
    def test_budget(self):
        self.assertEqual(len(r.m.GAS)*len(r.m.ACC)*len(r.m.PRINCIPAL),18)
        self.assertEqual(r.m.locked('target_bridge',True,105280000),160219)
        self.assertEqual(r.m.CAP,800000)
if __name__=='__main__':unittest.main()
