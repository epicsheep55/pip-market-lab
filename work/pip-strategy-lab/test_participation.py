import unittest
from participation import *
from itertools import combinations

def example():
    return dict(at=700,observed_at=667,sale_at=620,flow_at=624,change_5m=2,change_1h=7.1,
        yes=sorted(GATES),flow_wallets=18,seller_wallets=5,whale_wallets=3,
        route_valid=True,mint="a",label="A",cycle=3,adverse=False)
def eq(r,owned=True,guard=True):
    y=set(r["yes"])-SLOTS
    n=len(y)+int(owned is True)
    v=n>=10 and VETOES<=y
    return dict(scores={"ownership":owned,"recovery":None,"resilience":None},
        adverse=not guard,guards=guard,rules={"pool_continuity":dict(count=n,quorum=v,admission=v and guard and owned is True)})
def cash(x,n=10000):
    return dict(eligible=True,one_percent=x,scenarios=n)

class Inputs(unittest.TestCase):
    def test_first_hour(self):
        a,b,p=pulse(example(),700)
        self.assertEqual((a,b),(True,False))
        self.assertAlmostEqual(p,5.)
        self.assertEqual(pulse(dict(example(),change_5m=3,change_1h=3),700)[:2],(False,False))
        self.assertEqual(pulse(dict(example(),change_5m=-1),700)[:2],(False,True))
        self.assertEqual(pulse(dict(example(),change_5m=-1,change_1h=-.01),700)[:2],(False,True))
        self.assertEqual(pulse(dict(example(),change_5m=3,change_1h=18.45),700)[:2],(True,False))
    def test_missing(self):
        for v in (-100,float("nan"),True,None,float("inf")):
            self.assertEqual(pulse(dict(example(),change_5m=v),700),(None,None,None))
        self.assertEqual(pulse(dict(example(),observed_at=701),701),(None,None,None))
        self.assertEqual(pulse(example(),758),(None,None,None))
    def test_breadth(self):
        self.assertEqual(breadth(example(),710),(True,10))
        self.assertEqual(breadth(example(),711),(None,None))
        self.assertEqual(breadth(dict(example(),whale_wallets=4),700),(False,9))
        self.assertEqual(breadth(dict(example(),seller_wallets=4),700),(False,11))
        self.assertEqual(breadth(dict(example(),seller_wallets=20),700),(None,None))
        self.assertEqual(breadth(dict(example(),flow_wallets=False),700),(None,None))
        self.assertEqual(breadth(dict(example(),sale_at=630),700),(None,None))
    def test_threshold(self):
        r=example()
        q=ballot(r,eq(r),700)
        self.assertTrue(q["rules"]["early"]["admission"])
        self.assertEqual(q["rules"]["early"]["count"],10)
        self.assertFalse(q["rules"]["pullback"]["admission"])
        self.assertFalse(ballot(r,eq(r,guard=False),700)["rules"]["early"]["admission"])
        y=dict(r,yes=r["yes"]+list(SLOTS))
        self.assertEqual(ballot(y,eq(y),700)["rules"]["early"]["count"],10)
    def test_ownership_veto(self):
        r=example()
        r["yes"]+=["WHALE_TRACKER","VOLUME_ANALYST"]
        for good in (False,None):
            q=ballot(r,eq(r,owned=good),700)
            self.assertTrue(q["rules"]["early"]["quorum"])
            self.assertFalse(q["rules"]["early"]["admission"])
    def test_veto(self):
        r=example()
        r["yes"]+=["WHALE_TRACKER","VOLUME_ANALYST"]
        for a in VETOES:
            y=dict(r,yes=[i for i in r["yes"]if i!=a])
            q=ballot(y,eq(y),700)["rules"]["early"]
            self.assertEqual(q["count"],11)
            self.assertFalse(q["quorum"]or q["admission"])
    def test_mean(self):
        for a,b,v in [(cash(1),cash(.01,20),"positive"),(cash(0),cash(1,20),"not positive"),
                      (cash(-1),cash(1,20),"not positive"),(cash(.1,9999),cash(1,22),"unavailable"),
                      (cash(.1),cash(.2,19),"unavailable"),(cash(.1),cash(float("nan"),25),"unavailable")]:
            self.assertEqual(expected(dict(simulated=a,consecutive=b)),v)
    def test_cooldown(self):
        r=example()
        x=build(r,eq(r),700,{},701)
        y=dict(x,at=1100,row=dict(r,at=1100,cycle=4),forecast={("8.00","15"):"positive"})
        setup={(3,'a'):x,(4,'a'):y}
        prepared=prepare(setup,"8.00",15,"forecast")
        self.assertFalse(any(v["selected"]for v in prepared.values()))
        self.assertIn("early",prepared[3,'a']["nominated"])
    def test_frozen_control(self):
        import portfolio_study
        orig=dict(portfolio_study.RULES)
        self.assertEqual(adapted().__globals__["RULES"],NEW)
        self.assertEqual(portfolio_study.RULES,orig)
    def test_training(self):
        out,rows=training(load(ROOT/"reportdata.json"))
        self.assertEqual(len(out),24)
        self.assertEqual(len(rows),66)
        self.assertTrue(all(v["priced"]+v["unresolved"]==v["entered"]for v in out))
        self.assertTrue(all(not v["passed"] for v in out))
if __name__=="__main__":unittest.main()
