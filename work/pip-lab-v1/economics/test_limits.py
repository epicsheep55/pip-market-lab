import unittest
from limits import *
class X:
    start=ts('2025-03')
    syms=['SOLUSDT']
    def __init__(self,p):self.p=p
    def col(self,j,t,k):return self.p.get(t,1)
class Limits(unittest.TestCase):
    def trial(self,p=None,picks=None,delay=1,fees=m.CASES[0],k=0):
        return case(X(p or {}),picks or [(0,0)],[dict(asof='2025-03',end='2025-04')],delay,fees,k)
    def test_threshold(self):
        price=lambda fees:self.trial({97:1.1},fees=fees)
        t=frontier(price(m.CASES[0]),price)
        a,b=t['check']
        self.assertGreater(a['actual_net'],0)
        self.assertLessEqual(b['actual_net'],0)
        self.assertTrue(a['unchanged']and b['unchanged'])
    def test_zero(self):
        z=self.trial()
        self.assertEqual(z['net'],-8678)
        self.assertEqual(frontier(z,None)['status'],'no positive room')
        self.assertEqual(self.trial(fees=('zero',0,0))['net'],0)
        self.assertLess(self.trial(k=1)['net'],z['net'])
    def test_overlap(self):
        z=self.trial({7:0},[(0,0),(6,0),(12,0)],7)
        self.assertEqual(z['audit'],dict(signals=3,taken=1,no_entry=1,time=1))
        self.assertEqual(z['rows'][0][2],ts('2025-03')+19*3600)
    def test_end(self):
        for delta in (1,2,7):
            self.assertEqual(self.trial({},[(744-96-delta,0)],delta)['audit']['late'],1)
            self.assertEqual(self.trial({},[(743-96-delta,0)],delta)['n'],1)
    def test_gap(self):
        for delta in (1,2,7):
            z=self.trial({delta+3:0},delay=delta)
            self.assertIsNone(z['net'])
            self.assertEqual(z['missing']['gap'],ts('2025-03')+(delta+3)*3600)
            self.assertEqual(self.trial({delta+3:.6},delay=delta)['net'],m.cost(620000,.6,20,3100))
    def test_limits(self):
        raw={'stage':'0','halt':False,'min':dict(BTCUSDT='.62',ETHUSDT='.80',SOLUSDT='1'),
        'receipt':91,'ticks':{'BTCUSDT':[1000,'.9','1','2','2'],'SOLUSDT':[999,'.9','1','2','2']}}
        d={t['symbol']:t for t in cross(raw)}
        self.assertEqual(len(d),14)
        self.assertEqual(d['BTCUSDT']['ask_to_bid_bp'],'1000.000000')
        self.assertIsNone(d['SOLUSDT']['ask_to_bid_bp'])
        self.assertEqual(d['BTCUSDT']['principal_possible'],True)
        self.assertEqual(d['ETHUSDT']['principal_possible'],False)
        self.assertEqual(d['ETHUSDT']['within_total_cap'],True)
        self.assertEqual(d['SOLUSDT']['within_total_cap'],False)
        self.assertIsNone(d['JUPUSDC']['within_total_cap'])
if __name__=='__main__':unittest.main()
