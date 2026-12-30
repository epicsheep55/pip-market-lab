"""Synthetic tests for the second check, preserving all earlier scores."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tests import market,flat
from draw import *
from archive import SCALE,MONEY,date
import random,unittest

class DrawFixture(unittest.TestCase):
    def test_no_paper_payout(self):
        self.assertEqual(payment(START,START,START+GOAL),0)
        self.assertEqual(payment(START,START+GOAL,START),0)
        self.assertEqual(payment(START,START+GOAL,START-1),0)
        self.assertEqual(payment(3*CENT+1,START+GOAL,START+GOAL),3*CENT)
        self.assertEqual(payment(START,START+GOAL,START+GOAL-1),GOAL-CENT)
        self.assertEqual(payment(START,START+GOAL,START+GOAL),GOAL)
        self.assertEqual(payment(0,START+GOAL,START+GOAL),0)
    def test_fraction(self):
        self.assertEqual(portion(1,0,True),10000)
        self.assertEqual(portion(1,1,False),10000)
        self.assertEqual(portion(1,0,False),0)
        self.assertEqual(portion(-2,2,False),0)
        self.assertEqual(portion(1,3,False),3334)
        self.assertEqual(portion(1,2,False),5000)
        self.assertEqual(portion(0,30,False),0)
        trial=random.Random(221)
        for _ in range(1000):
            g=trial.randint(1,10**13)
            r=trial.randint(1,g)
            b=portion(r,g,False)
            self.assertTrue(g*(b-1)<10000*r<=g*b and 1<=b<=10000)
    def test_too_late_to_trigger(self):
        px,span,_=market()
        d=span[1]
        for s in PASSIVE:
            px[s][d]=flat(400)
            for i in range(1,30):px[s][d+i*DAY]=flat(100)
        result=simulate(px,"toy",20,(span[0],d+29*DAY))
        self.assertEqual([r[5]for r in result['DrawMonths']],[0,10000])
        self.assertFalse(result['DrawAccounts'][0][10])
    def test_gap_and_recovery(self):
        px,span,_=market()
        d=span[1]
        for s in PASSIVE:
            px[s][d-2*DAY]=flat(200,5)
            px[s][d]=flat(90)
            for i in range(1,30):px[s][d+i*DAY]=flat(300)
        out=simulate(px,"toy",20,(span[0],d+29*DAY))
        m,n=out["DrawMonths"]
        self.assertTrue(m[4]>GOAL and m[5]<10000 and m[10]==0 and m[9]<0)
        self.assertEqual(m[-1],3)
        self.assertEqual(n[10],GOAL)
        self.assertEqual(len(out['DrawSales']),6)
    def test_no_overselling(self):
        px,span,_=market()
        d=span[1]
        for s in PASSIVE:
            for i in range(-2,61):px[s][d+i*DAY]=flat(300)
        out=simulate(px,"toy",50,(span[0],d+60*DAY))
        self.assertEqual(sum(r[4]for r in out["DrawSales"]),9300*MONEY)
        self.assertEqual(out["DrawAccounts"][0][10],3*GOAL)
        self.assertEqual(out["DrawAccounts"][0][14],3)
        self.assertEqual(out["DrawMonths"][-1][12],out["DrawMonths"][-1][13])
        for k,v in out.items():self.assertTrue(table(DHEAD[k],v))
    def test_all_rejected(self):
        px,span,d=market()
        for s in PASSIVE:px[s][d-2*DAY]=flat(100,1)
        out=simulate(px,"toy",20,span)
        self.assertEqual(out["DrawAccounts"][0][3:7],[0,3,0,0])
        self.assertEqual(out["DrawAccounts"][0][11],START)
        self.assertFalse(out["DrawSales"])

if __name__=="__main__":
    interpreter()
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(DrawFixture)
    res=unittest.TextTestRunner().run(suite)
    if not res.wasSuccessful():sys.exit(1)
    print(save("DrawFixtures.json",dict(draw=DRAWRULE,spec=DRAWSPEC,groups=res.testsRun,
         properties=1000,names=sorted(n for n in DrawFixture.__dict__ if n.startswith("test_"))),True))
