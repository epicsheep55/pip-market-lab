"""Deterministic synthetic quotes, never real price or frequency estimates."""
from test_multi import pool,levels,leg,NoPrice,unittest
from reprice import oracle
from random import Random
from collections import Counter

def exercise(n=1500):
    rand=Random(271208)
    stats=Counter()
    for _ in range(n):
        s=rand.choice((1,2,5,10,20,50))
        idx=rand.randrange(-12000,12000)
        p=pool(idx,s,rand.randrange(300_000_000,5_000_000_000),
            rand.choice((0,1,250,2000,10000,99999)))
        edge=idx//(s*60)*(s*60)
        ticks=[j for j in range(edge-60*s,edge+120*s,s)if rand.randrange(4)]
        b=levels(ticks)
        b.update(low=edge-60*s,high=edge+120*s)
        for lvl in b['levels']:
            lvl['net']=rand.randrange(-10**7,10**7)*2
        for token in ('JUP','USDC'):
            q=rand.randrange(5000,2200000)
            try:r=leg(p,token,q,b)
            except NoPrice:
                stats['declined']+=1
                continue
            stats[r['method']]+=1
            stats['steps']+=oracle(p,r,b)
            stats['changes']+=r['crossed']
        stats['generated']+=2
    return dict(stats)

class Check(unittest.TestCase):
    def test_mixed(self):
        counts=exercise(80)
        self.assertEqual(counts['generated'],counts['baseline']+counts['extended']+counts.get('declined',0))
        self.assertGreater(min(counts['baseline'],counts['extended'],counts['changes']),15)
    def test_edited(self):
        p=pool()
        b=levels()
        for name in ('JUP','USDC'):
            for qty in (2000,420000,723662,1400000):
                r=leg(p,name,qty,b)
                self.assertGreater(oracle(p,r,b),0)
                for k in ('received','net','curve_input','unspent_or_fee','sqrt_end','crossed'):
                    with self.assertRaises(ValueError):oracle(p,r|{k:r[k]+1},b)
                if 'detail'in r:
                    for k in ('amount','out','price1','fee','after'):
                        detail=[r['detail'][0]|{k:0}]+r['detail'][1:]
                        with self.assertRaises(ValueError):oracle(p,r|dict(detail=detail),b)

if __name__=='__main__':
    if __import__('sys').argv[1:]==['check']:print(exercise())
    else:unittest.main()
