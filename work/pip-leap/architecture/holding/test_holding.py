"""Synthetic only. Account identities and real market records are checked in produce.py."""
from paths import *
from copy import deepcopy
from unittest import TestCase,main
from check_examples import pool
from unittest.mock import patch
import random,json
def demo(n=9,scenario='full'):
    times=json.loads((HERE.parent/'depth/capture-lock.json').read_bytes())['due']
    frames={}
    for i in range(2,n+1):
        for side in 'ab':
            label=str(i)+side
            dt=times[label]
            p={}
            for k,name in enumerate(referee.MARKETS):
                tick=(i-2)*179+(38 if side=='a' else [171,-92,238][i%3])
                tick+= -28111 if name.startswith('WSOL')else 27140 if name.endswith('WSOL') else 0
                p[name]=pool(name,tick,fee=[300,500,2500][k%3],liquidity=10**15)
            frames[label]=dict(slot=label,pools=p,clock=dt,bank=dt+700000,rent=None)
            if scenario=='empty' or (scenario=='mixed' and label in ('4b','6a')):
                frames[label].update(clock=None,bank=None,pools={x:dict(ok=False,why='no bank')for x in p})
            elif scenario=='mixed' and label=='5b':p['JUP-USDC']=dict(ok=False,why='inactive')
    return frames,times
def primary(frames,n):
    return {i:interior.compare_paths(frames[str(i)+'a'],frames[str(i)+'b'],None)for i in range(2,n+1)}
class Arithmetic(TestCase):
    def test_debits(self):
        self.assertEqual([s['flat'] for s in STRUCTURE.values()],[729791,724275,776822])
        for k,(fee,lock) in TERMS.items():
            info=STRUCTURE[k]
            expected=Fraction(PRINCIPAL)+Fraction(6129,100000)*(2*fee+lock)
            self.assertEqual(info['cost'],expected*MICRO)
            self.assertTrue(info['within'])
            self.assertGreaterEqual(proceeds(info['flat'])['net'][k],0)
            self.assertLess(proceeds(info['flat']-1)['net'][k],0)
        self.assertTrue(cost(50000,1521825)['within'])
        self.assertFalse(cost(50000,1522000)['within'])
        self.assertFalse(cost(50000,2000000)['within'])
        self.assertEqual(proceeds(729791)['fee_room'],49999)
        self.assertIsNone(proceeds(PRINCIPAL)['fee_room'])
    def test_signs(self):
        r=random.Random(106)
        for k in range(600):
            v=r.randint(1,1700000)
            cap=proceeds(v)['fee_room']
            if cap is not None:
                self.assertGreater(v-PRINCIPAL,2*cap*Fraction(6129,100000))
                self.assertLessEqual(v-PRINCIPAL,2*(cap+1)*Fraction(6129,100000))
            else:self.assertLessEqual(v,PRINCIPAL)
        for z in [0,-2,1.3,None,False,True,1<<64]:
            with self.assertRaises(ValueError):proceeds(z)
    def test_interim(self):
        for n in range(2,10):
            frames,times=demo(n)
            rows=build(frames,times,n)
            z=review(rows,n)
            self.assertEqual(len(rows),4*(3*n-4+int(n==9)))
            self.assertEqual(floorcheck(rows,primary(frames,n)),dict(sales=6*(n-1),money=6*(n-1)))
            for c in COINS:
                for spec in z[c]['detail'].values():self.assertEqual(spec['priced'],spec['planned'])
                self.assertEqual(z[c]['matched']['paired'],n-2)
                self.assertEqual(z[c]['turnover']is None,n<9)
                if n==9:
                    t=z[c]['turnover']
                    self.assertEqual(t['saved'],4290300000)
                    self.assertEqual(t['gross']+t['saved'],t['once']-t['shorts'])
            for v in rows:
                if v['kind']=='same':self.assertLess(v['sale'],PRINCIPAL)
    def test_missing(self):
        for kind in ['empty','mixed']:
            f,t=demo(scenario=kind)
            rows=build(f,t,9)
            floorcheck(rows,primary(f,9))
            z=review(rows,9)
            for c,v in z.items():
                self.assertIsNone(v['turnover'])
                self.assertEqual(v['detail']['short']['priced'],0 if kind=='empty'else 6-(c=='JUP'))
                self.assertEqual(v['detail']['full']['priced'],int(kind!='empty'))
                self.assertEqual(v['matched']['planned'],7)
                self.assertEqual(v['matched']['paired'],0 if kind=='empty'else 4)
    def test_changed_state(self):
        f,t=demo(3)
        f['2b']['bank']=f['2a']['bank']
        rows=build(f,t,3)
        q=review(rows,3)
        self.assertEqual(q['WSOL']['detail']['short']['missing'],{'Clock or slot':1})
        f['3a']['clock']+=92
        with self.assertRaises(ValueError):build(f,t,3)
        f,t=demo(3);f['3a']['clock']=None;f['3a']['bank']=None
        with self.assertRaises(ValueError):build(f,t,3)
        f,t=demo(3)
        f['2a']['pools']['WSOL-USDC']['t1']='RAY'
        with self.assertRaises((ValueError,referee.Invalid)):build(f,t,3)
    def test_stale(self):
        f,t=demo(2)
        f['2a']['clock']-=60
        f['2b']['clock']+=60
        self.assertIn('sale',build(f,t,2)[1])
        f['2b']['clock']+=1
        self.assertEqual(build(f,t,2)[1].get('why'),'Clock or slot')
    def test_replay_identity(self):
        f,t=demo(3)
        proof=primary(f,3)
        rows=build(f,t,3)
        for cut in ('buy','delayed','immediate'):
            x=deepcopy(proof)
            x[2]['readings'][0][cut]['atoms']+=1
            with self.assertRaises(ValueError):floorcheck(rows,x)
        x=deepcopy(rows)
        x[1]['entry']+=1
        with self.assertRaises(ValueError):review(x,3)
        def bad(*a):
            v=real(*a)
            v['output']+=1
            return v
        real=referee.quote
        with patch.object(referee,'quote',bad):
            with self.assertRaises(ValueError):build(f,t,3)
    def test_reversed(self):
        f,t=demo(2)
        p=f['2a']['pools']['WSOL-USDC']
        p['t0'],p['t1']=p['t1'],p['t0']
        p['d0'],p['d1']=p['d1'],p['d0']
        self.assertIn('sale',build(f,t,2)[0])
        p['usable1']=1
        self.assertNotIn('sale',build(f,t,2)[0])

if __name__=='__main__':main()
