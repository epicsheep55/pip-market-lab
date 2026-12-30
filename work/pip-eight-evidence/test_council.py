import unittest
import council as c
from council import START as T,S,H
def tick(t=T,k='A',p=5,**more):
    d=dict(t=t,obs=t,cycle=t,token=k,pool=k+'.pool',p=p,good=True,prices=[dict(room=.01,hurdle=.1,principal=620000,fits=True)],
           votes=list(c.ALWAYS|{'VOLUME_ANALYST','TG_SCANNER'}),both=True,approved=True,ideas=[True],exact=True)
    d.update(more)
    return d
def peers(up=3):
    return [tick(T-a,str(j),5 if a==3*S else (5 if j<up else 4))for a in [3*S,S]for j in range(5)]
class Committee(unittest.TestCase):
    def test_quorum(self):
        r=tick();v=c.vote
        self.assertEqual(v(r,[True]*3),(True,True,True))
        self.assertEqual(v(r,[True,None,True]),(True,True,False))
        self.assertEqual(v(tick(votes=list(c.ROSTER)),[False,True,True]),(True,False,False))
        self.assertEqual(v(tick(votes=list(c.ROSTER)),[True,None,None]),(True,True,True))
        self.assertEqual(v(tick(exact=False),[True]*3),(False,False,False))
        self.assertEqual(v(tick(approved=False),[True]*3),(False,False,False))
        for absent in c.ALWAYS:
            with self.assertRaises(ValueError):v(tick(votes=list(c.ROSTER-{absent})),[True]*3)
    def test_valid_history(self):
        past=peers()+[tick(T-2*S),tick(T-S)]
        self.assertEqual(c.extra(past,tick()),((True,True,True),5))
        self.assertEqual(c.extra(peers(2),tick()),((True,False,None),5))
        self.assertEqual(c.extra(peers()[:-1],tick()),((True,None,None),4))
    def test_excludes_current_cycle(self):
        self.assertEqual(c.extra(peers()+[tick(T-S,cycle=T),tick(T-4*S)],tick())[0][2],None)
        self.assertEqual(c.extra([tick(T-3*S),tick(T-S,pool='same symbol')],tick())[0][2],None)
        self.assertEqual(c.extra([tick(T-8*S),tick(T-S)],tick())[0][2],None)
        self.assertEqual(c.extra([tick(T-3*S),tick(T-S,obs=T-3*S)],tick())[0][2],None)
        self.assertEqual(c.extra([tick(T-2*S,'A',6),tick(T-S)],tick())[0][2],False)
    def test_risk(self):
        for costs in [None,dict(fits=False,room=-.01,hurdle=.2,principal=620000)]:
            z=c.aggregate([tick(prices=[costs])],T)['stages']
            self.assertEqual([x['reviews']for x in z],[1,0,0,1,0,0])
    def test_coverage(self):
        y=c.aggregate([tick(),tick(T+2,p=4),tick(T+H,p=6,ideas=[False],approved=False)],T+H)
        z=y['stages'][0]
        self.assertEqual((z['reviews'],z['tokens'],z['above'],z['with_hurdle']),(2,1,1,1))
        y=c.aggregate([tick(),tick(T+H,'B',8,pool='A.pool'),tick(T+H+S+1,p=7)],T+2*H)
        self.assertEqual(y['stages'][0]['priced'],0)
        self.assertEqual(y['stages'][0]['missing'],1)
        self.assertEqual(y['stages'][0]['waiting'],1)
    def test_warmup_cutoff_and_faults(self):
        y=c.aggregate([tick(T-S),tick(T,'A',good=False),tick(T+1,'B'),tick(c.END)],T+H*30)
        self.assertEqual([y[x]for x in ('valid','invalid')],[1,1])
        with self.assertRaises(ValueError):c.aggregate([tick(),tick()],T)
        with self.assertRaises(ValueError):c.aggregate([tick(obs=T+1)],T)
        with self.assertRaises(ValueError):c.aggregate([tick(T+S),tick()],T+S)
if __name__=='__main__':unittest.main()

