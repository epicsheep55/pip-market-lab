"""Offline unit checks for setup-conditioned forecasts."""
import unittest,math
from pattern_check import *

def tape(n=900):
    # Positive changes, equal volumes. Every complete five-bar setup qualifies.
    result={}
    p=1.
    for j in range(n):
        prev=p
        p*=1.0001
        result[j*300]=dict(o=prev,h=p*1.002,l=prev*.998,c=p,v=10.)
    return result

class PatternTests(unittest.TestCase):
    def test_disjoint(self):
        a,b,c=[PORTIONS[name]for name in STAGES[1:]]
        self.assertEqual((a[0],a[1],b[1],c[1]),(START,b[0],c[0],END))
        self.assertEqual([(y-x)/3600 for x,y in (a,b,c)],[5,6,6])
    def test_changes(self):
        data=tape(5)
        for p,a in [(1,None),(1.03,"advance"),(1.03001,None),(.95,"dip"),(.94999,None),(.99,"dip"),(.998,None)]:
            data[900]["c"]=1.
            data[1200]["c"]=p
            self.assertEqual(indicator(readings(data,1500)),a)

    def test_five_complete(self):
        data=tape(5)
        self.assertEqual(indicator(readings(data,1500)),"advance")
        for k in data:
            self.assertIsNone(indicator(readings({u:x for u,x in data.items()if u!=k},1500)))

    def test_separation(self):
        data=tape(5)
        data[1200]["v"]=1e8
        self.assertTrue(readings(data,1500)["activity"])
        data[900]["v"]=31.
        self.assertFalse(readings(data,1500)["activity"])
        data[900]["v"]=30.
        self.assertTrue(readings(data,1500)["activity"])
        data[0]["v"]=32.
        self.assertFalse(readings(data,1500)["activity"])
        data[0]["v"]=0
        self.assertFalse(readings(data,1500)["activity"])

    def test_unchanged_roster(self):
        f=readings(tape(5),1500)
        a=dict(guards=True,adverse=False,scores={"ownership":True})
        agents=list(AGENTS)
        self.assertEqual(len(agents),12)
        for mask in range(4096):
            yes={v for u,v in enumerate(agents)if mask&(1<<u)}
            row=dict(yes=list(yes),route_valid=True)
            b=ballot(row,a,f,"advance")
            self.assertEqual(b["yes"],len(yes-SLOTS)+3)
            self.assertEqual(b["quorum"],VETOES<=yes and b["yes"]>=10)
            self.assertEqual(b["selected"],GATES<=yes)
            self.assertFalse(ballot(row,a,f,"dip")["selected"])

    def test_bad_or_unknown(self):
        f=readings(tape(5),1500)
        row=dict(yes=list(AGENTS),route_valid=True)
        a=dict(guards=True,adverse=False,scores={"ownership":True})
        for k in (dict(guards=False),dict(adverse=True),dict(scores={"ownership":None})):
            self.assertFalse(ballot(row,a|k,f,"advance")["selected"])
        for k in (dict(route_valid=False),dict(dev_dumps=1),dict(adverse=True)):
            self.assertFalse(ballot(row|k,a,f,"advance")["selected"])
        with self.assertRaises(ValueError):ballot(row|dict(yes=list(AGENTS)+[next(iter(AGENTS))]),a,f,"advance")

    def test_no_overlap(self):
        x=tape()
        for h in (15,60):
            t=900*300
            windows,holes=comparable(x,t,h,"advance")
            starts=[a for a,_ in windows]
            self.assertFalse(holes)
            self.assertTrue(all(v-u>=60*h for u,v in zip(starts,starts[1:])))
            self.assertGreaterEqual(min(starts),t-72*3600+1500)
            self.assertLessEqual(max(starts)+60*h,t-1500)

    def test_no_leak(self):
        t=200*300
        a=tape(250)
        b={k:r for k,r in a.items()if k<t-1500}
        self.assertEqual(comparable(a,t,15,"advance"),comparable(b,t,15,"advance"))

    def test_gap_does_not_reselect(self):
        a=tape(120)
        g,_=comparable(a,120*300,60,"advance")
        t=g[0][0]
        del a[t+600]
        later,missed=comparable(a,120*300,60,"advance")
        self.assertEqual(missed,[t])
        self.assertGreaterEqual(later[0][0],t+3600)
        self.assertEqual(later,g[1:])

    def test_minimum(self):
        q=predict(tape(80),80*300,60,"advance")
        self.assertIsNone(q[1])
        self.assertEqual(assess(q,{},1,.001),{})

    def test_stop_tie(self):
        _,event,win,reward=path([(1,1.22,.84,1.12)])
        self.assertEqual((event,win,reward),("stop",False,-1.))

    def test_seed_and_reconstruction(self):
        state,a,b=predict(tape(100),100*300,15,"advance")
        self.assertEqual((state["run"]["seed"],len(a)),(19,10000))
        self.assertEqual(state["past"],len(b))
        self.assertTrue(all(len(x[1])==3 for x in a))
        self.assertEqual(state['prior']["green"],len(b))
        self.assertEqual(a[0][0],b[0][0])

    def test_recheck_false_claim(self):
        vals=dict(replays=TRIALS,seed=SEED,window=0,bars_left=1,p_stop=1.,p_target=0.,p_neither=0.)
        with self.assertRaises(ValueError):draw([[],[(1.,1.,1.,1.)]],vals)

    def test_stress_and_recovery(self):
        x=dict(room=True,principal=.7,fee=.06,debit=.75,immediate_min_usd=.68,entry_floor=.66)
        def run(f,g,lost=0):
            a=[(f,(1.,))]*10000
            b=[(g,(1.,))]*20
            return assess(({"past":20,"lost":lost},a,b),x,1.,.09)
        self.assertFalse(run(1.2,1.2)["allowed"])
        self.assertGreater(run(1.2,1.2)["with_returns"],0)
        self.assertFalse(run(1.3,1.)["allowed"])
        self.assertFalse(run(1.,1.3)["allowed"])
        self.assertTrue(run(1.3,1.3)["allowed"])
        self.assertFalse(run(1.3,1.3,1)["allowed"])

    def test_account_credit(self):
        known=dict(quote_mint=WSOL,token_program=TOKEN_2022)
        self.assertAlmostEqual(credit(known,62),.08815315)
        with self.assertRaises(ValueError):credit(dict(known,quote_mint="unknown"),62)

    def test_incomplete_subsets(self):
        a=stats([dict(arm=None),dict(arm="advance")])
        self.assertEqual((a["total"],a["signals"],a["estimated"]),(2,1,0))
        self.assertIsNone(a["average"])
        self.assertIsNone(a["mae"])
        self.assertIsNone(a["previous"])

    def test_identical_rows(self):
        z=dict(arm="advance",conditional_mean=.1,net=.02,baseline=-.1,net_stress=.01,
               lost=0,allowed=True,with_returns=.08)
        r=stats([z,dict(z,baseline=None,allowed=False),dict(z,net=None)])
        self.assertEqual((r["priced"],r["eligible"],r["priced_eligible"]),(1,2,1))
        self.assertAlmostEqual(r["mae"],.08)
        self.assertAlmostEqual(r["previous"],.12)
        self.assertAlmostEqual(r["average"],.02)
if __name__=="__main__":unittest.main()
