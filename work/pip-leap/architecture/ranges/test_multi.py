"""Small synthetic pools only. These tests never invoke a provider."""
from pathlib import Path
import sys,unittest
ROOT=Path(__file__).resolve().parent
if not (ROOT/'interior.py').is_file():sys.path.insert(0,str(ROOT.parent/'depth'))
from multi import *

def pool(t=5,s=10,L=10**9,fee=2500):
    a,b=one.band(t,s)
    return dict(ok=True,t0='JUP',t1='USDC',d0=6,d1=6,usable0=10**12,usable1=10**12,
         lower=a,upper=b,liquidity=L,tick=t,spacing=s,fee=fee,sqrt=(one.root(t)+one.root(t+1))//2)
def levels(ts=(-100,-30,-10,0,10,20,30,100),net=10**7):
    return dict(label='checked',low=-600,high=1200,
        levels=[dict(tick=j,gross=abs(net)+1000000000,net=net,orders=False)for j in ts])
def challenge():
    rows=[]
    for name in ('JUP','USDC'):
        for qty in (2000,420000,723662,1400000):
            p=pool();b=levels()
            a=leg(p,name,qty,b)
            rows.append((name,qty,a['method'],a['crossed'],a['received'],a['unspent_or_fee'],a.get('new_tick')))
    return rows

class Tests(unittest.TestCase):
    def test_regression(self):
        rows=challenge()
        self.assertEqual([(e[3],e[4],e[5])for e in rows],[(0,1996,5),(1,419003,1051),(1,721724,1811),
          (2,1395298,3502),(0,1993,5),(1,418543,1051),(1,720935,1811),(3,1393800,3502)])
    def test_priorities(self):
        for asset in ('JUP','USDC'):
            r=leg(pool(),asset,2000,None);z=one.step(pool(),asset,2000)
            self.assertEqual({k:r[k]for k in z},z)
            with self.assertRaisesRegex(NoPrice,'no verified tick interval'):leg(pool(),asset,723662,None)
    def test_empty_space(self):
        for asset in ('JUP','USDC'):
            r=leg(pool(),asset,723662,levels((-100,100)))
            self.assertEqual(r['crossed'],0)
            self.assertEqual(r['method'],'extended')
            self.assertEqual(len(r['detail']),1)
        with self.assertRaisesRegex(NoPrice,'next target'):leg(pool(),'JUP',723662,levels((0,)))
        with self.assertRaisesRegex(NoPrice,'next target'):leg(pool(),'USDC',723662,levels(()))
    def test_existing_failures_remain(self):
        p=pool()
        with self.assertRaisesRegex(NoPrice,'start near boundary'):
            leg(p|dict(tick=0,sqrt=one.Q),'JUP',723662,levels())
        with self.assertRaisesRegex(NoPrice,'inventory'):
            leg(p|dict(usable0=11),'USDC',723662,levels())
        with self.assertRaisesRegex(NoPrice,'quantity|number'):leg(p,'USDC',True,levels())
    def test_limit_orders(self):
        b=levels((0,10,20));b['levels'][1]['orders']=True
        with self.assertRaisesRegex(NoPrice,'limit order'):leg(pool(),'USDC',723662,b)
    def test_crossing_direction(self):
        for token,d in [('USDC',1),('JUP',-1)]:
            p=pool()
            for change in (-20000000,0,20000000):
                z=leg(p,token,723662,levels(net=change))
                self.assertEqual(z['detail'][0]['after'],p['liquidity']+d*change)
                self.assertEqual(sum(r['amount']+r['fee']for r in z['detail']),723662)
                self.assertEqual(sum(r['out']for r in z['detail']),z['received'])
    def test_coverage(self):
        for flags in ({'low':600},{'high':1800},{'label':'absent'}):
            with self.assertRaises(NoPrice):leg(pool(),'JUP',723662,levels()|flags)
        for ticks in ((0,0),(0,-10),(0,11),(-610,40),(0,1200)):
            with self.assertRaises(NoPrice):leg(pool(),'JUP',723662,levels(ticks))
        with self.assertRaisesRegex(NoPrice,'crossing limit'):
            leg(pool(),'USDC',6200000,levels(range(0,180,10)))
    def test_no_free_liquidity(self):
        with self.assertRaises(NoPrice):leg(pool(),'USDC',723662,levels(net=-(10**9)))
        with self.assertRaises(NoPrice):leg(pool(),'JUP',723662,levels(net=10**9))
        b=levels();b['levels'][0]['net']+=1
        with self.assertRaises(NoPrice):leg(pool(),'JUP',723662,b)
    def test_departures(self):
        for token in ('USDC','JUP'):
            for gross in (2*10**9,2*10**9+2):
                b=levels(net=0)
                for t in b['levels']:t['gross']=gross
                if gross==2*10**9:
                    self.assertGreater(leg(pool(),token,723662,b)['crossed'],0)
                else:
                    with self.assertRaisesRegex(NoPrice,'departures exceed'):
                        leg(pool(),token,723662,b)
    def test_partial_target(self):
        for token,sign in (('USDC',1),('JUP',-1)):
            b=levels((-100,100),net=-sign*10**9)
            for t in b['levels']:t['gross']=10**9
            self.assertEqual(leg(pool(),token,723662,b)['crossed'],0)
            for t in b['levels']:t['gross']+=2
            with self.assertRaisesRegex(NoPrice,'departures exceed'):leg(pool(),token,723662,b)
    def test_stop_on_boundary(self):
        p=pool()
        target=one.root(10)
        amount=up(p['liquidity']*(target-p['sqrt']),Q)
        fee=up(amount*p['fee'],RATE-p['fee'])
        with self.assertRaisesRegex(NoPrice,'initialized tick'):
            leg(p,'USDC',amount+fee,levels())
    def test_reference_anchors(self):
        p=pool()
        q=path({'pools':{'JUP-USDC':p}},{'JUP-USDC':levels()},'JUP','direct',723662)
        self.assertTrue(q['available'])
        self.assertEqual(q['atoms'],720935)
        r=path({'pools':{'JUP-USDC':p}},{'JUP-USDC':levels()},'JUP','direct',q['atoms'],True)
        self.assertTrue(r['available'])
        self.assertLess(r['atoms'],723662)
if __name__=='__main__':unittest.main()
