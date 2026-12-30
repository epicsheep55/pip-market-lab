import unittest
from unittest.mock import patch
from datetime import datetime,timezone
import native as n,weekly as w
from native import S,H,D,T,CH
class WeekChecks(unittest.TestCase):
    def setUp(self):
        self.a=n.stamp('2026-01-05')
        self.b=self.a+28*D
        self.q={j:(61.29,61.29,61.29,61.29,700)for j in range(self.a-65*D,self.b,S)}
        self.f=dict(t=self.a,why='ok',mc=.08,history=.10)
    def trace(self,q=None,idx=0,x=None):
        return w.wallet(q or self.q,[x or self.f],self.a,self.b,idx,w.FILL['cap'])
    def test_seal(self):
        w.plancheck()
    def test_no_contamination(self):
        starts=w.blocks(self.q,self.a)
        self.assertEqual(len(starts),57)
        self.assertTrue(all(x+T<self.a and x%86400==S for x in starts))
        q={j:v for j,v in self.q.items() if j<self.a}
        self.assertEqual(starts,w.blocks(q,self.a))
        del q[starts[-1]+S]
        self.assertEqual(len(w.blocks(q,self.a)),54)  # The missing candle invalidates three overlapping sessions.
    def test_calendar(self):
        for k in w.PERIODS:
            a,b=w.calendar(k)
            self.assertTrue(all(datetime.fromtimestamp(t,timezone.utc).weekday()==0 and t%86400==0 and t+T+S<=b for t in w.schedule(a,b)))
    def test_missing_history(self):
        self.assertEqual('history',w.decision(None,{self.a-S:self.q[self.a]},self.a)['why'])
    def test_no_future_given_to_skill(self):
        q={a:v for a,v in self.q.items()if a<self.a}
        class Tmp:
            @staticmethod
            def simulate(pool,px,stop,target,k,last,replays,seed,window):
                assert len(pool)==865 and len(pool[2])==57
                assert (replays,seed,window)==(10000,19,0)
                return dict(avg_R=0,p_stop=0,p_target=0)
            @staticmethod
            def verdict(s):return 'fixture'
            @staticmethod
            def verdict_notes(s):return []
        d=w.decision(Tmp,q,self.a)
        self.assertEqual(d['mc'],0)
        self.assertAlmostEqual(d['history'],0)
    def test_net_needed(self):
        self.assertTrue(w.estimate(750000,61.29,.05,w.FILL['cap'])>0)
        self.assertTrue(w.estimate(750000,61.29,.01,w.FILL['cap'])<0)
    def test_combined(self):
        for m,h,result in ((.1,.1,[1,1,1,1]),(.1,0,[0,1,0,1]),(0,.1,[0,0,1,1]),(0,0,[0,0,0,1])):
            z=dict(self.f,mc=m,history=h)
            self.assertEqual([self.trace(idx=k,x=z)['n']for k in range(4)],result)
    def test_entry_amount(self):
        v=self.trace()
        self.assertEqual(v['closed'][0]['principal'],750000)
        self.assertEqual(v['closed'][0]['buy'],self.a+S)
        self.assertLess(v['stress'],v['net'])
        self.assertLess(v['net'],0)
        self.assertEqual(v['n'],1)
        self.assertAlmostEqual(v['net'],v['against_idle'])
    def test_incomplete(self):
        del self.q[self.a+S*4]
        v=self.trace();self.assertIsNone(v['net']);self.assertIsNone(v['stress'])
    def test_missing_at_decision(self):
        self.assertEqual(w.decision(None,{},self.a)['why'],'missing mark')
    def test_gap_after_stop(self):
        self.q[self.a+S]=(61.29,79,46,68,500)
        del self.q[self.a+S*2]
        v=self.trace();self.assertEqual(v['closed'][0]['exit'],46)
    def test_adapt_to_native(self):
        for i in range(0,4):
            p=w.wallet(self.q,[self.f],self.a,self.b,i,w.FILL['cap'])
            other=n.path(self.q,[self.a],self.a,self.b,w.FILL['cap'])
            self.assertAlmostEqual(p['net'],other['net'])
    def test_same_features(self):
        self.q[self.a-2*CH-S]=(75,75,75,75,888)
        self.q[self.a-H-S]=(60,60,60,60,3000)
        self.q[self.a-S]=(65,65,65,65,1000)
        alt,missing=w.alternates(self.q,self.a,self.b)
        orig=n.candidates(self.q,self.a,self.b)
        self.assertEqual(missing,0)
        self.assertEqual([[v['t']for v in rows]for rows in alt],orig[:3])
if __name__=='__main__':unittest.main()