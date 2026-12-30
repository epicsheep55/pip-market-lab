from pathlib import Path
import sys,unittest,random,copy
from fractions import Fraction as F
from itertools import product
sys.path.insert(0,str(Path(__file__).resolve().parent))
import study as s

def point(when=1000,cycle=1,price=100,approved=True,ok=True,pool=1):
    return dict(pool=pool,at=when,cycle=cycle,observed=dict(price=price,observed_at=when-10),
        clean=ok,approved=approved,proposed=820000,lot={'entry':820000,'par':False},quote_kind='bound')
def sample():
    rows=[point(),point(1100,2,101),point(2000,3,100.7,False),point(2100,4,120,False)]
    v=dict(start=900,end=1500,result={})
    for lag in s.method.LIMITS:
        chart=([{'p07':1},{'below':1},{'p07':1,'below':1}]if lag=='quarter'else[{'unavailable':1},{'unavailable':1},{'unavailable':2}])
        v['result'][lag]={g:dict(chart=val)for g,val in zip(s.GROUPS,chart)}
    return {1:rows},v
class Tests(unittest.TestCase):
    def test_bound(self):
        self.assertEqual(s.maximum(820000,'none'),817000)
        self.assertEqual(s.maximum(820000,'target'),770959)
        self.assertEqual(s.maximum(820000,'bridge'),725690)
        self.assertEqual(s.maximum(820000,'tracker'),737278)
        self.assertIsNone(s.maximum(820000,'both'))
        self.assertIsNone(s.maximum(693025,'bridge'))
        self.assertEqual(s.maximum(693026,'bridge'),693026)
    def test_07(self):
        self.assertEqual(s.classify(820000,'none',s.MOVE,'marks'),'short')
        self.assertEqual(s.classify(820000,'target',s.MOVE,'bands'),'above')
        self.assertEqual(s.classify(820000,'bridge',s.MOVE,'drift'),'short')
        self.assertEqual(s.classify(820000,'both',s.MOVE,'drift'),'opening')
    def test_exact(self):
        rnd=random.Random(180)
        for p,setup,mode in product([*s.SAMPLES,*(rnd.randint(420000,820000)for _ in range(50))],s.BYTES,s.M):
            best=s.maximum(p,setup)
            if not best:
                self.assertEqual(s.classify(p,setup,F(10000),mode),'opening');continue
            threshold=s.minimum_ratio(best,setup,mode)
            for r,expected in [(threshold-F(1,10**40),'short'),(threshold,'above'),(threshold+F(1,10**40),'above')]:
                self.assertEqual(s.classify(p,setup,r,mode),expected)
    def test_clock(self):
        a=point();q=point(1900,2,100.7,False)
        good=point(1901,3,116,False)
        self.assertEqual(s.price_ratio([a,q,good],a,900,1800),s.MOVE)
        self.assertIsNone(s.price_ratio([a,dict(q,clean=False),good],a,900,1800))
        self.assertIsNone(s.price_ratio([a,q,q],a,900,1800))
        for t in (1809.99,1900.1):
            bad={**q,'observed':dict(q['observed'],observed_at=t)}
            self.assertIsNone(s.price_ratio([a,bad,good],a,900,1800))
        self.assertEqual(s.price_ratio([a,dict(q,at=2800,observed=dict(q['observed'],observed_at=2710))],a,900,1800),s.MOVE)
    def test_inputs(self):
        a=point()
        self.assertEqual(s.decision(a,None),(None,'missing_chart'))
        self.assertEqual(s.decision(a,s.MOVE),(820000,None))
        self.assertEqual(s.decision(dict(a,quote_kind='unbound'),s.MOVE),(None,'missing_input'))
        for invalid in (False,0,419999,820001,620000.0):
            self.assertEqual(s.decision(dict(a,proposed=invalid),s.MOVE),(None,'missing_input'))
    def test_group(self):
        visits,doc=sample()
        agg=s.calculate(visits,doc)
        self.assertEqual(agg['quarter']['first']['at_least_07']['target']['bands']['above'],1)
        self.assertEqual(agg['quarter']['all']['any']['target']['marks']['short'],2)
        self.assertEqual(agg['later']['all']['any']['target']['marks']['missing_chart'],2)
        s.validate(s.combine(agg,agg),s.method.plus(doc['result'],doc['result']))
    def test_damage(self):
        visits,doc=sample()
        agg=s.calculate(visits,doc)
        for a,b,c,d in product(s.method.LIMITS,s.GROUPS,s.SLICES,s.BYTES):
            z=copy.deepcopy(agg)
            z[a][b][c][d]['drift']['above']+=1
            with self.assertRaises(ValueError):s.validate(z,doc['result'])
        with self.assertRaises(ValueError):s.combine(agg,{})
        with self.assertRaises(ValueError):s.maximum(1.,'target')
    def test_method(self):
        self.assertEqual(len(s.spec()['sources']),5)
if __name__=='__main__':unittest.main()
