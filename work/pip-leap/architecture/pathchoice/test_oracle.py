import unittest,random,math
from collections import Counter
from choice import decisions,outcome,interior,proof
from referee import check as other,compare
from copy import deepcopy
def synthetic(seed):
    rng=random.Random(917+seed)
    # Reproducible synthetic numbers only. No observations enter these tests.
    a=other.fake_slot(4,'a');b=other.fake_slot(4,'b')
    sol=[39,60,61.29,70,79,82][seed%6]
    for j,f in enumerate((a,b)):
        for k,p in f['pools'].items():
            mark=sol/1000 if k=='WSOL-USDC'else rng.choice([.07,.55,1.15,2.2])
            if k.endswith('-WSOL'):mark/=sol/1000
            if j:mark*=1+rng.uniform(-.15,.15)
            if rng.random()<.33:
                p['t1'],p['t0']=p['t0'],p['t1']
                p['d1'],p['d0']=p['d0'],p['d1']
                mark=1/mark
            tick=math.floor(math.log(mark)/math.log(1.0001))
            space=rng.choice((1,8,16,60))
            lo,hi=interior.band(tick,space)
            h0,h1=interior.root(tick),interior.root(tick+1)
            p.update(tick=tick,spacing=space,lower=lo,upper=hi,sqrt=(h0+h1)//2,
                     liquidity=rng.choice((10**10,10**12,10**14,10**15)),
                     fee=rng.choice((0,400,2500,10000,18000)))
            if rng.random()<.02:f['pools'][k]=dict(ok=False,why='fixture missing')
    return a,b
def cross(samples):
    recorded=Counter()
    for seed in range(samples):
        a,b=synthetic(seed)
        o=decisions(a,754475)
        compare(a,o,recorded,b,outcome(o,b))
    return recorded
class Tests(unittest.TestCase):
    def test_rent(self):
        self.assertEqual(proof(),754475)
    def test_cross(self):
        tally=cross(25)
        self.assertTrue(tally['prices']>300 and tally['decisions']>30 and tally['missing']>0)
    def test_absent_spot(self):
        a,b=synthetic(1)
        a['pools']['WSOL-USDC']=dict(ok=False,why='unavailable')
        o=decisions(a,754475)
        count=Counter()
        compare(a,o,count,b,outcome(o,b))
        self.assertEqual(count['prices'],0)
        self.assertEqual(count['decisions'],0)
    def test_tamper(self):
        a,b=synthetic(2)
        o=decisions(a,754475);wrong=deepcopy(o)
        wrong['rows'][0]['principal']=50000001
        self.assertRaises(ValueError,compare,a,wrong,Counter())
        wrong=deepcopy(o);wrong['mark']='0'
        self.assertRaises(ValueError,compare,a,wrong,Counter())
        bad=outcome(o,b);bad['clock']+=1
        self.assertRaises(ValueError,compare,a,o,Counter(),b,bad)
if __name__=='__main__':
    import sys
    if sys.argv[1:]==['grid']:print(dict(cross(500)))
    else:unittest.main()
