"""Fixed seeds used only for validation and rendering edge cases."""
from test_multi import pool,levels,one
import compare as c
import unittest
from copy import deepcopy
from fractions import Fraction

def bank(slot='1a',depth=10**9):
    pairs=[k+'-'+v for k in one.WATCH for v in ('WSOL','USDC')]+['WSOL-USDC']
    books={k:levels()for k in pairs}
    pools={}
    for k in pairs:
        a,b=k.split('-')
        pools[k]=pool(L=depth)|dict(t0=a,t1=b,d0=one.SPLD[a],d1=one.SPLD[b])
    return dict(slot=slot,clock=100 if slot.endswith('a')else 1120,bank=20 if slot.endswith('a')else 21,
                pools=pools,books=books)

def lose(z,k,why='pool unavailable'):
    z['pools'][k]=dict(ok=False,why=why)
    z['books'][k]=dict(label='unavailable',why=why)

def examples():
    a,b=bank(),bank('1b')
    for r in [a,b]:
        for k in ('WSOL-USDC','JUP-USDC','JUP-WSOL'):
            r['pools'][k].update(liquidity=10**12)
    lose(a,'RAY-USDC','start near boundary')
    lose(b,'PYTH-WSOL')
    return a,b

class Compare(unittest.TestCase):
    def test_all_gaps(self):
        a,b=bank(),bank('1b')
        for k in a['pools']:lose(a,k)
        z=c.review(a,b)['counts']
        self.assertEqual(z['missing'],6)
        self.assertEqual(z['expanded']['net_known'],0)
    def test_all_interior(self):
        r=c.review(bank(depth=10**12),bank('1b',10**12))
        self.assertEqual(r['counts']['unchanged'],6)
        self.assertEqual(r['counts']['expanded'],r['counts']['baseline'])
        self.assertEqual(r['counts']['expanded']['net_known'],6)
    def test_all_added(self):
        a,b=bank(),bank('1b')
        r=c.review(a,b)
        self.assertEqual(r['counts']['added'],6)
        self.assertEqual(r['counts']['expanded']['positive'],0)
        self.assertEqual(r['counts']['baseline']['sales'],0)
        self.assertFalse(r['rows'][1]['baseline']['sell']['available'])
    def test_empty_span_gain(self):
        a,b=bank(),bank('1b')
        for z in (a,b):
            for k in z['books']:z['books'][k]=levels((-120,120))
        z=c.review(a,b)
        self.assertEqual(z['counts']['gains'],dict(gap_only=6,crossings_only=0,both=0))
        z=c.review(a,bank('1b'))
        self.assertEqual(z['counts']['gains']['both'],6)
    def test_mixed(self):
        r=c.review(*examples())
        self.assertEqual([r['counts'][k]for k in ('added','unchanged','missing')],[2,2,2])
        self.assertEqual(r['rows'][2]['expanded']['buy']['reason'],'start near boundary')
    def test_stale(self):
        for k,v in [('bank',20),('clock',999),('clock',1241),('clock',None)]:
            a,b=examples()
            b[k]=v
            if v is None:b['bank']=None
            z=c.review(a,b)
            self.assertEqual(z['counts']['missing'],6)
        for t in (1000,1240):
            a,b=examples()
            b['clock']=t
            self.assertTrue(c.review(a,b)['timed'])
    def test_network(self):
        self.assertIsNone(c.prices(None,None,700000)['net'])
        self.assertIsNone(c.prices(Fraction(2000),Fraction(1),800000)['net'])
        r=c.prices(Fraction(59),Fraction(61),730000)
        self.assertEqual(r,dict(before=6338,net='338',fees='6000',why=None))
        a,b=examples()
        lose(a,'WSOL-USDC')
        m=c.review(a,b)['counts']
        self.assertEqual(m['expanded']['sales'],2)
        self.assertEqual(m['expanded']['net_known'],0)
    def test_tamper(self):
        a,b=examples()
        x=c.review(a,b)['rows'][1]
        left,right=x['baseline']['sell'],x['expanded']['sell']
        self.assertEqual(left['atoms'],right['atoms'])
        with self.assertRaises(ValueError):c.consistent(left,right|dict(atoms=right['atoms']+1))
        alt=deepcopy(right)
        alt['legs'][0]['received']+=1
        with self.assertRaises(ValueError):c.consistent(left,alt)
        with self.assertRaises(ValueError):c.consistent(c.no('no bank'),right)
    def test_agrees_even_with_new_legs(self):
        a,b=bank(depth=10**12),bank('1b')
        r=c.review(a,b)
        for q in r['rows']:
            self.assertEqual(q['baseline']['buy']['atoms'],q['expanded']['buy']['atoms'])
            self.assertFalse(q['baseline']['sell']['available'])
            self.assertTrue(q['expanded']['sell']['available'])
if __name__=='__main__':unittest.main()
