"""Exact boundary, arithmetic, and generated calendar controls."""
import unittest,random
from amounts import *

class Entry(unittest.TestCase):
    def test_threshold(self):
        for k,lock in SETUPS.items():
            m=threshold(lock)
            epsilon=F(1,10**30)
            self.assertEqual(terms(m,lock)['unadjusted'],CEILING)
            for delta in [-epsilon,0,epsilon]:
                s=terms(m+delta,lock)
                self.assertEqual(s['within'],delta<=0)
                self.assertEqual(s['adjusted'],ORIGINAL-(delta>0))
                self.assertEqual(s['maximum'],ORIGINAL-(delta>0))

    def test_minimum(self):
        for lock in SETUPS.values():
            m=F((CEILING-MINIMUM)*1000,lock+ONE_SIDE)
            self.assertEqual(terms(m,lock)['adjusted'],MINIMUM)
            self.assertIsNone(terms(m+F(1,10**30),lock)['adjusted'])
            huge=terms(F(10**12),lock)
            self.assertLess(huge['maximum'],0)
            self.assertIsNone(huge['adjusted'])
            self.assertEqual(terms(F(1,10000000),lock)['adjusted'],ORIGINAL)

    def test_locked_mark(self):
        for k,cap,breakeven in [('existing',816935,729791),('target',769904,776822),('two',723662,823064)]:
            line=terms(ANCHOR,SETUPS[k])
            self.assertEqual(line['maximum'],cap)
            self.assertEqual(line['adjusted'],ORIGINAL)
            self.assertEqual(sale_terms(line,ORIGINAL,ANCHOR)['break_even'],breakeven)
            self.assertEqual(sale_terms(line,breakeven-1,ANCHOR)['result'],'unfavorable')
            self.assertGreaterEqual(sale_terms(line,breakeven,ANCHOR)['after_deposit'],0)

    def test_asymmetric(self):
        x=terms(F(2),SETUPS['two'])
        transacted=ORIGINAL+(ONE_SIDE+1521825)*F(2,1000)+ONE_SIDE*F(101,1000)
        sale=sale_terms(x,ORIGINAL,F(101))
        self.assertEqual(sale['after_deposit'],ORIGINAL-transacted)
        self.assertEqual(sale['after_fees'],-5150)
        exact=terms(F(60),0)
        self.assertEqual(sale_terms(exact,ORIGINAL+6000,F(60))['result'],'even')

    def test_random(self):
        rng=random.Random(318)
        for lock in SETUPS.values():
            for _ in range(1000):
                a=rng.randint(1,10**10);b=rng.randint(1,10**8)
                book=terms(F(a,b),lock)
                rem=b*1000*CEILING-a*(lock+ONE_SIDE)
                self.assertEqual(book['maximum'],rem//(b*1000))
                self.assertEqual(book['within'],rem>=b*1000*ORIGINAL)
                if book['adjusted']is None:
                    self.assertLess(rem,MINIMUM*b*1000)
                    continue
                h=rng.randint(1,1000000000);j=rng.randint(1,10000000)
                received=rng.randint(1,1800000)
                sale=sale_terms(book,received,F(h,j))
                margin=(received-book['adjusted'])*1000*b*j-a*(lock+ONE_SIDE)*j-h*ONE_SIDE*b
                self.assertEqual(margin,sale['after_deposit']*(1000*b*j))
                self.assertEqual(margin>=0,received>=sale['break_even'])
                self.assertEqual(sale['result'],('favorable'if margin>0 else'even'if not margin else'unfavorable'))

    def test_invalid(self):
        for m in [None,-1,0,True,False,1,1.0,F(0),F(-1)]:
            with self.assertRaises(ValueError):terms(m,0)
        for n in [True,None,-1,9999,0.0]:
            with self.assertRaises(ValueError):terms(ANCHOR,n)
        for n in [None,0,True,False,9.7,-1,2**64]:
            with self.assertRaises(ValueError):sale_terms(terms(ANCHOR,0),n,ANCHOR)
        with self.assertRaises(ValueError):sale_terms(terms(F(10**12),0),100,ANCHOR)
        with self.assertRaises(ValueError):quote({},{},'JUP','direct',MINIMUM-1)
        with self.assertRaises(ValueError):quote({},{},'JUP','direct',ORIGINAL+1)

    def test_missing(self):
        for p,v in [({'ok':False,'why':'not observed'},'not observed'),({'ok':False,'why':'clock'},'clock')]:
            f=dict(pools={'WSOL-USDC':p},bank=42,clock=1)
            self.assertEqual(reference(f),(None,v))
            self.assertEqual(reference(f|{'bank':None}),(None,'missing bank'))

from copy import deepcopy
from balance import verify,produce,compact
from test_holding import demo,primary
from check_examples import pool

def example(n=9,style='full'):
    frames,times=demo(n,style)
    certs=primary(frames,n)
    for i,cert in certs.items():cert['index']=i
    return frames,certs

class Inputs(unittest.TestCase):
    def test_early_seal(self):
        d=verify()
        self.assertEqual(len(d),18)
        self.assertEqual(d['2b']-d['2a'],1020)

    def test_calendar(self):
        where=set()
        for style in ('empty','full','mixed'):
            for n in (2,5,9):
                m,c=example(n,style)
                receipts=deepcopy(m)
                for i in range(2,n+1):
                    a,b=[m[str(i)+s]for s in 'ab']
                    stamp,rows=pair(a,b,c[i])
                    self.assertEqual(len(rows),18)
                    self.assertEqual({(r['asset'],r['style'],r['case']) for r in rows},
                             {(coin,leg,case)for coin in TOKENS for leg in ('direct','bridge')for case in SETUPS})
                    if style=='empty':self.assertEqual({r['state']for r in rows},{'no opening mark'})
                    if style=='full':self.assertEqual({r['state']for r in rows},{'complete'})
                    for r in rows:
                        if r['state']!='complete':self.assertNotIn('outcome',r);continue
                        self.assertEqual(r['outcome']['sale'],r['leg']['sale'])
                        where.add((r['case'],r['resized']))
                        if not r['resized']:self.assertEqual(r['original'],r['leg'])
                    self.assertIsInstance(compact(rows),bytes)
                self.assertEqual(receipts,m)
        self.assertIn(('two',True),where)
        self.assertIn(('two',False),where)

    def test_asymmetric_spot(self):
        for name,tick in [('WSOL-USDC',-27688),('USDC-WSOL',27688)]:
            p=pool(name,tick)
            xp=F(p['sqrt']**2,2**128)
            usd=1000*xp if p['t0']=='WSOL' else 1000/xp
            view=dict(pools={'WSOL-USDC':p},clock=42,bank=123)
            self.assertEqual(reference(view),(usd,None))
            self.assertTrue(50<usd<70)
            p['sqrt']=p['lower']
            self.assertIsNone(reference(view)[0])

    def test_guard(self):
        m,c=example(2)
        a,b=m['2a'],m['2b']
        for key in ('buy','delayed'):
            altered=deepcopy(c[2])
            altered['readings'][0][key]['atoms']+=1
            with self.assertRaises(ValueError):pair(a,b,altered)
        with self.assertRaises(ValueError):pair(b,a,c[2])
        bad=deepcopy(a)
        bad['pools']['WSOL-USDC']['d0']=6
        with self.assertRaises(ValueError):pair(bad,b,c[2])

    def test_bad_spot(self):
        for side in 'ab':
            m,_=example(2)
            m['2'+side]['pools']['WSOL-USDC']=dict(ok=False,why='missing reference')
            proof=primary(m,2)[2]|dict(index=2)
            stamp,rows=pair(m['2a'],m['2b'],proof)
            if side=='a':
                self.assertEqual({r['state']for r in rows},{'no opening mark'})
            else:
                self.assertEqual({r['state']for r in rows if r['style']=='direct'},{'no closing mark'})
                self.assertEqual({r['state']for r in rows if r['style']=='bridge'},{'sale'})
            self.assertTrue(all('outcome'not in x for x in rows))

    def test_clock_guard(self):
        m,c=example(2)
        a,b=m['2a'],m['2b']
        for trial in (b|{'bank':a['bank']},b|{'clock':a['clock']+899},b|{'clock':a['clock']+1141}):
            self.assertEqual(quote(a,trial,'RAY','direct',ORIGINAL)['stage'],'time')
        for delay in (900,1140):
            self.assertEqual(quote(a,b|{'clock':a['clock']+delay},'RAY','direct',ORIGINAL)['stage'],'priced')

if __name__=='__main__':unittest.main()
