"""Synthetic pressure tests. No public reads."""
import unittest
from copy import deepcopy
from interval_check import *
from test_ballot import ROW,META,T,one,fake
class Intervals(unittest.TestCase):
    def test_bounds(self):
        qs,ws=bounds(ROW,D('0.01'))
        self.assertTrue(qs[0]<D('25000000.1')<qs[1])
        self.assertTrue(ws[0]<D('100.0000004')<ws[1])
        down,_=bounds(ROW,-D('.01'))
        self.assertTrue(down[0]<D('24999999.9')<down[1])
    def test_quantity(self):
        with self.assertRaises(Unsupported):bounds(dict(ROW,lastQty='1'),D('0.01'))
        with self.assertRaises(Unsupported):bounds(dict(ROW,lastQty='250000'),D('0.01'))
        with self.assertRaises(Unsupported):bounds(dict(ROW,weightedAvgPrice='100'),D('0.01'))
    def test_switch(self):
        q,p,c,h=fake()
        s,row,meta=q['ETHUSDT']
        t,uncertain=labels(s,row,meta,q['BTCUSDT'][0],'majors',anchors(h['ETHUSDT','majors'],s,T)[0],T,one())
        self.assertEqual(t,'sensitive')
    def test_mix(self):
        # Even when both endpoint totals clear ten votes, independent uncertain checks can drop the lower mask below ten.
        a='111111111100';b='111111110011'
        self.assertEqual(scorebounds({a,b})[:2],(False,True))
        self.assertEqual(scorebounds({a})[:2],(True,True))
        self.assertEqual(scorebounds({'011111111111'})[:2],(False,False))
    def test_missing(self):
        q,p,c,h=fake();del q['BTCUSDT']
        row=ballot(1,['ETHUSDT'],q,h,T)[0]
        d={'n':2,'code':ANHASH,'source':[],'rows':[row]}
        self.assertEqual(supplement(d)['details'],[])
    def test_equal_time(self):
        a=one();b=deepcopy(a)
        b['case']['linked']['directional']=[[False,False]]
        b['slot']=2
        g=view([a,b,b,b],'linked',range(4))
        self.assertEqual(g['fraction'],.25)
        self.assertEqual(g['equal_time'],.5)
        self.assertEqual(g['resolved_times'],2)
    def test_ambiguity(self):
        a=one();b=deepcopy(a)
        b['case']['linked']['directional']=[[False,False],[True,False]]
        g=view([a,b,dict(b,eligible=False)],'linked',range(3))
        self.assertEqual((g['changed'],g['resolved'],g['lower'],g['upper']),(1,1,1/3,1))
        self.assertIsNone(view([],'linked',[0])['fraction'])
if __name__=='__main__':unittest.main()
