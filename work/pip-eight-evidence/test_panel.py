"""Test the research metrics and outside-signal eligibility with artificial tapes."""
import unittest,math
import panel,macro,native as n
from native import S,H,D,T
from collections import defaultdict

class JointDiagnosticTest(unittest.TestCase):
    def test_zero_is_not_an_edge(self):
        d=panel.null_max([[0.]*21]*3,block=7,n=100)
        self.assertEqual(d['share'],1)
        self.assertEqual(d['p95'],0)
    def test_exactly_replicated_votes(self):
        q=[0.,.10,0.,0.,-.04,0.,0.,0.,.1]*4
        a=panel.null_max([q],7,200);b=panel.null_max([q,q,q],7,200)
        self.assertEqual((a['share'],a['p95']),(b['share'],b['p95']))
    def test_annual_review_of_matched_positions(self):
        a=[0.,.02,.04,0.,-.01,0.,0.]*4
        z=panel.null_max([a,[-x for x in a]],7,200)
        self.assertLess(z['share'],.02)
        self.assertAlmostEqual(z['p95'],0,places=7)
    def test_misaligned_raises(self):
        with self.assertRaises(ValueError):panel.null_max([[.1]*21,[0.]*22],7,24)
    def test_accounting(self):
        b=panel.collect()
        self.assertEqual(len(b),24)
        self.assertEqual(sum(x['periods']['ab']['net']>0 for x in b.values()),3)
        for v in b.values():
            for x in v['periods'].values():
                self.assertAlmostEqual(sum(x['daily']),x['net'])
                self.assertAlmostEqual(x['receipts']-x['turnover']-x['fees'],x['net'])
    def test_tamper(self):
        b=panel.collect()
        x=b['n7']['periods']['ab'];trades=[r.copy() for r in x['trades']]
        trades[0]['cash_out']+=1
        with self.assertRaises(ValueError):panel.audit(trades,x,'ab','n7')

class ExternalTest(unittest.TestCase):
    def setUp(self):
        self.q={t:(100.,101.,99.,100.,2000.)for t in range(-8*D,15*D,S)}
        self.b={t:100. for t in range(-8*D,0,H)}
        self.b[-H]=104.
        self.q[-S]=(100.,102.,99.,101.,500.)
    def test_entry_and_leak(self):
        self.assertEqual(macro.decisions(self.q,self.b,0),[2,0])
        self.q[0]=(420.,)*5;self.b[0]=200.
        self.assertEqual(macro.decisions(self.q,self.b,0),[2,0])
        self.q[-S]=(100.,112.,99.,109.,500.)
        self.assertEqual(macro.decisions(self.q,self.b,0),[2,1])
        self.q[-S]=(100.,112.,99.,104.,500.)
        self.assertEqual(macro.decisions(self.q,self.b,0),[2])
    def test_strict_missing(self):
        del self.b[-2*D]
        self.assertIsNone(macro.decisions(self.q,self.b,0))
    def test_gap_after_entry(self):
        del self.q[3*S]
        r=macro.replay(self.q,[0,6*D],0,12*D,n.CASES['primary'])
        self.assertIsNone(r['net']);self.assertEqual(r['missing']['at'],3*S)
        self.assertEqual(r['n'],0)
    def test_stop_precedes_gap(self):
        self.q[2*S]=(100.,125.,85.,100.,3000.)
        del self.q[3*S]
        r=macro.replay(self.q,[0],0,12*D,n.CASES['primary'])
        self.assertEqual(r['n'],1);self.assertLess(r['net'],0)
        self.assertEqual(r['trades'][0]['reason'],'stop')
    def test_no_buy(self):
        del self.q[S]
        r=macro.replay(self.q,[0],0,12*D,n.CASES['primary'])
        self.assertEqual(r['net'],0);self.assertEqual(r['skip']['no open'],1)
    def test_matches_model_when_complete(self):
        ticks=[0,2*D,4*D,8*D]
        for x in macro.FR.values():
            z=macro.replay(self.q,ticks,0,12*D,x)
            self.assertEqual(z['trades'],n.path(self.q,ticks,0,12*D,x)['trades'])
    def test_no_previous_data(self):
        del self.q[-2*S]
        self.assertIsNone(macro.decisions(self.q,self.b,0))
if __name__=='__main__':unittest.main()

