"""Invariant and temporal checks using hand-modified local inputs."""
import unittest
from sequence2 import *
def trial():
    r=frame(5,0)
    r['offers']=[{**o,'age':10,'rejected':False,'apparent_risk':False}for o in r['offers']if o['i']<7]
    r['replies']={str(o['i']):dict(lag=2,drop=False,revision=False,
        proof=True,safety=True,route=True,severity=0,late=0)for o in r['offers']}
    r['notice']=[]
    r['retry']=3
    return r
def start(r,s):
    return s.reserve(r['clock'],r['cycle'],r['offers'],r['notice'],r['retry'])
def turn(r):return {**r,'clock':r['clock']+30,'cycle':r['cycle']+1}
def agecase(age,lag=2):
    r=trial()
    for o in r['offers']:o['age']=age
    for e in r['replies'].values():e['lag']=lag
    s=World(True)
    return s,s.cycle(r)
class Cases(unittest.TestCase):
    def test_limits(self):
        for initial,wait,current,can in [(0,6,True,True),(83,7,True,True),(83,8,True,False),
                (90,2,True,False),(117,3,True,False),(119,2,False,False)]:
            a,plan=agecase(initial,wait)
            for slot in plan['slots']:
                self.assertEqual(slot['current'],current)
                self.assertEqual(slot['hint'],int(initial<=90))
                self.assertEqual(slot['eligible'],can)
                self.assertEqual(slot['supported'],can)
                self.assertEqual(slot['strict'],can)
            self.assertEqual(len(a.history),3 if current else 0)
            self.assertEqual(len(a.recent),3)
    def test_warnings(self):
        for case in ('severity','late'):
            r=trial()
            s=World(True)
            plan,cs=start(r,s)

            for v in r['replies'].values():v[case]=1
            s.settle(r['clock'],plan,cs,r['replies'])
            self.assertEqual(len(s.warn),3 if case=='severity'else len(cs))
            for slot in plan['slots']:
                self.assertTrue(slot['warning'])
                self.assertFalse(slot['supported'])
    def test_charged(self):
        for label in ['revision','drop','proof','route','safety']:
            r=trial()
            for v in r['replies'].values():v[label]=label in ('drop','revision')
            s=World(True)
            x=s.cycle(r)
            self.assertEqual(len(x['slots']),3)
            self.assertTrue(all(not q['strict']for q in x['slots']))
            self.assertEqual(len(s.history),0 if label in ['revision','drop']else 3)
            self.assertTrue(all(q['supported']==(label in ['safety','route'])for q in x['slots']))
    def test_retry(self):
        for state,age in [('reserved',1),('time',-3),('time',121),('unlisted',None)]:
            r=trial()
            if age is None:
                del r['replies']['3']
                r['offers']=[v for v in r['offers']if v['i']!=3]
            else:
                for v in r['offers']:
                    if v['i']==3:v['age']=age
            for variant in (False,True):
                x=World(variant).cycle(r)
                self.assertEqual(x['reserve'],state)
                self.assertEqual(3 in x['after'],state=='reserved')
                self.assertEqual(3 in x['before'],state=='reserved')
    def test_order(self):
        for arm in (False,True):
            r=trial()
            a=World(arm)
            b=World(arm)
            copy_r=copy.deepcopy(r)
            for p in copy_r['replies'].values():p.update(drop=True,late=1,revision=True,safety=False,lag=27)
            x=a.cycle(r)
            y=b.cycle(copy_r)
            for k in x:
                if k not in ('slots','end_warnings'):self.assertEqual(x[k],y[k])

            self.assertEqual((len(a.history),len(a.warn),len(b.history),len(b.warn)),(3,0,0,7))
            c=World(arm)
            self.assertEqual(c.cycle(r),x)
            self.assertEqual(c.cycle(turn(r)),a.cycle(turn(r)))
    def test_identity(self):
        for event in ('issuer','revision','program','direct','venue','missing'):
            x=trial()
            a=World(True)
            x['notice']=[3]
            plan=a.cycle(x)
            self.assertIn(3,plan['after'])
            orig=next(r for r in x['offers']if r['i']==3)
            c=materialize(orig,x['clock'])
            self.assertIn(key(c),a.history)
            update=dict(orig)
            if event=='missing':pass
            elif event=='venue':update[event]='raydium'
            elif event=='direct':update[event]=not orig[event]
            elif event=='program':update[event]=int(not orig[event])
            else:update[event]+=1
            ids=a.lookup.copy()
            if event=='missing':del ids[c.mint]
            else:ids[c.mint]=ident(materialize(update,x['clock']+30),update)
            self.assertEqual(a.sync(ids),[c.mint])
            self.assertIn(c.mint,a.warn)
            self.assertNotIn(c.mint,a.recent)
            self.assertNotIn(key(c),a.history)
    def test_consecutive(self):
        s=World(False)
        r=trial()
        def change(r,age,b,sells):
            for c in r['offers']:
                c.update(age=age,buys=b,sells=sells)
            return r
        x=s.cycle(change(r,10,90,6))
        k=key(materialize(next(j for j in r['offers']if j['i']==3),r['clock']))
        self.assertFalse(s.history[k].one_sided)
        original=s.history[k]
        r=turn(r)
        y=s.cycle(change(r,40,90,6))
        self.assertIs(s.history[k],original)
        r=turn(r)
        s.cycle(change(r,2,90,6))
        self.assertTrue(s.history[k].one_sided)

        s.cycle(change(turn(r),3,12,11))
        self.assertFalse(s.history[k].one_sided)
    def test_short(self):
        for arm in (False,True):
            for free in [1,2,3]:
                s=World(arm)
                r=trial()
                r['retry']=None
                for v in r['offers'][free:]:
                    c=materialize(v,r['clock'])
                    s.lookup[c.mint]=ident(c,v)
                    s.history[key(c)]=LastReview(r['clock']-30,'ownership or lock',c.price,
                         c.volume_5m,c.liquidity_usd,c.dex_id,c.quote_mint,False,r['clock']-34)
                x=s.cycle(r)
                self.assertEqual((x['idle'],x['nominal'],len(x['slots'])),(3-free,3,free))
                self.assertEqual(len(s.recent),free)
    def test_boundaries(self):
        a=World(True)
        with self.assertRaises(ValueError):a.cycle(turn(trial()))
        r=trial()
        for v in r['replies'].values():v['lag']=30
        with self.assertRaises(ValueError):a.cycle(r)
if __name__=='__main__':unittest.main(verbosity=2)
