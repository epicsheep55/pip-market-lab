import unittest
from pathlib import Path
import native as n, forward as f, blind_cases as b, fixed_cost as c
from native import H,D,S
class TestFuture(unittest.TestCase):
    def setUp(self):
        self.q={k:(100.,100.1,99.9,100.,580.)for k in range(-62*D,8*H,S)}
    def test_future_exclusion(self):
        presets=f.inputs(self.q,0)
        self.assertEqual(len(presets[0]),60)
        self.q[-H]=(10.,)*5
        self.q[S]=(20.,)*5
        self.assertEqual(presets,f.inputs(self.q,0))
        del self.q[-D]
        self.assertEqual(len(f.inputs(self.q,0)[1]),59)
    def test_hurdle(self):
        lo,hi=f.hurdle(700000,61.29)
        self.assertAlmostEqual(lo,.006129/.70)
        self.assertGreater(hi,lo+.01)
        self.assertFalse(f.qualify(.02,hi,hi))
        self.assertTrue(f.qualify(.021,.03,hi))
        self.assertFalse(f.qualify(float('nan'),.03,hi))
    def test_exit_and_gap(self):
        self.assertEqual(f.short(self.q,0)['end'],6*H+S)
        self.q[2*S]=(100,130,80,103,600)
        x=f.short(self.q,0);self.assertEqual(x['reason'],'stop')
        self.assertTrue(x['net']<-.14)
        del self.q[4*S]
        self.assertIsNone(f.short(self.q,0))
    def test_budget(self):
        self.q[S]=(155.,155.,155.,155.,3000)
        self.assertFalse(f.short(self.q,0)['eligible'])
        self.assertIsNone(f.short(self.q,0)['net'])
    def test_blind(self):
        row=b.features(self.q,0)
        self.q[S]=(5.,6.,4.,5.,1200)
        self.q[0]=(9.,10.,8.,9.,500)
        self.assertEqual(row,b.features(self.q,0))
        with self.assertRaises(ValueError):b.parse('Y'*102)
        with self.assertRaises(ValueError):b.parse('N'*102+'x')
        for pattern in range(64):
            answers={k:'Y'if pattern&(1<<i)else 'N'for i,k in enumerate(b.IDS)}
            m=b.masks(answers,0)
            self.assertEqual(m['A'],bool(pattern&4 and pattern&3))
            self.assertEqual(m['B'],bool(pattern&32 and pattern&24))
    def test_frozen_rows(self):
        q,answers,seen=b.check()
        r=n.read('blind-results.json')
        self.assertEqual(r['answers'],n.sha(n.dump(answers)))
        for v in r['periods'].values():
            a,b_=v['dates']
            for key,row in v['groups'].items():
                actual=sorted(t for t,z in seen.items() if a<=t and t+n.S+n.T<=b_ and z[key] and q[t-S][4]>=500)
                self.assertEqual(actual,[x['signal']for x in row['cases']['primary']['trades']]+
                  actual[row['cases']['primary']['n']:])
                self.assertEqual(row['count'],len(actual))
    def test_steady_fees(self):
        self.assertTrue(c.fits(7387100,10000000))
        self.assertFalse(c.fits(5500000,10000000))
        r=c.constant([dict(signal=1,entry=100.,exit=100.)],c.COST['main'])
        self.assertTrue(-.008<r['net']<-.007)
        a=c.amounts(1,1.2,85,100);self.assertEqual(a,c.amounts(100,120,85,100))
if __name__=='__main__':unittest.main()

