import unittest
from itertools import combinations
from fractions import Fraction as Q
import repeats as w
import repeat_math as m

def item(s,p=100,a=100,q='USDT'):
    return dict(base=s,quote=q,yes=10,ask=a,later_bid=p)
def classify(first,second,now):
    return m.tag([(7,first),(8,second),(9,now)],['a','b'])
def team(a=None,b=None):return dict(a=a,b=b)
def run(first,second,now):
    return m.period(classify(team(*first),team(*second),team(*now)))[0]
class Observations(unittest.TestCase):
    def test_seals(self):
        self.assertEqual(len(w.seal_values()['files']),5)
    def test_fresh(self):
        s=run([],[],[item('A')])
        self.assertEqual(s['original'],-.2);self.assertEqual(s['with_cooldown'],-.2)
        self.assertEqual(s['change'],0)
    def test_avoided(self):
        s=run([item('A')],[],[item('A')])
        self.assertEqual(s['change'],.2);self.assertEqual(s['less_uniform'],0)
        self.assertEqual(s['omit_base']['A']['without'],0)
    def test_winner(self):
        s=run([],[item('A')],[item('A',110)])
        self.assertEqual(s['change'],-9.78)
        self.assertEqual(s['observations']['repeat_positive'],1)
    def test_no_redistribution(self):
        s=run([item('A')],[],[item('A',90),item('B',110)])
        self.assertEqual(s['change'],5.09)
        self.assertEqual(s['with_cooldown'],4.89);self.assertEqual(s['original'],-.2)
        self.assertEqual(s['expected'],.1);self.assertEqual(s['less_uniform'],4.99)
        self.assertEqual(s['fresh_less_repeat'],19.96)
    def test_unknown(self):
        for missing in (team(item('A',None)),team(item('A'),item('B',None))):
            groups=classify(team(item('A')),team(),missing)
            self.assertEqual(groups[0]['state'],'unpriced')
            self.assertIsNone(m.evaluate(groups)['total']['change'])
    def test_invalid_history(self):
        for j in range(3):
            full=[team()for i in range(3)]
            full[j].pop('a')
            self.assertEqual(classify(*full)[0]['state'],'invalid_context')
    def test_category(self):
        s=run([],[item('A')],[None,item('A')])
        self.assertEqual(s['starts_with_skip'],0)
    def test_repeat_resets(self):
        packed=m.tag([(j,team(item('A'))) for j in range(7,14)],['a','b'])
        self.assertTrue(all(s['rows'][0]['distance']==[1,2]for s in packed))
    def test_quote(self):
        x=item('A',q='USDC');y=item('A')
        for d in ([x,y],[y,x],[x,x]):
            s=run([d[0]],[d[1]],[y])
            self.assertEqual(s['observations']['switched'],1)
    def test_empty(self):
        s=run([],[],[]);self.assertEqual(s['empty'],1)
        self.assertIsNone(s['expected'])
    def test_older(self):
        h=m.tag([[7,team(item('A'))],[8,team()],[9,team()],[10,team(item('A'))]],['a','b'])
        self.assertFalse(h[1]['rows'][0]['repeat'])
    def test_duplicate(self):
        with self.assertRaises(ValueError):run([],[],[item('A'),item('A')])
    def test_stale_slot(self):
        with self.assertRaises(ValueError):m.tag([(7,team()),(9,team()),(10,team())],['a','b'])
    def test_seed(self):
        g=classify(team(item('B')),team(item('A')),team(item('A',90),item('C',110)))
        s=m.evaluate(g)
        self.assertEqual(s['random'],m.evaluate(g)['random'])
        self.assertEqual(s['random']['above'],0)
        self.assertTrue(4700<=s['random']['at_least']<=5300)
    def test_zero(self):
        s=run([item('A')],[],[item('A',100,99.8)])
        self.assertEqual(s['change'],0);self.assertEqual(s['observations']['repeat_zero'],1)
    def test_expectations(self):
        for k in range(1,10):
            vals=[Q(i**2-5,9)for i in range(k)]
            for count in range(k+1):
                effects=[-sum(a,Q(0))/k for a in combinations(vals,count)]
                self.assertEqual(sum(effects)/len(effects),-sum(vals)*count/(k*k))
    def test_halves(self):
        h=[(j,team(item('A',100 if j<35 else 110))) for j in range(7,61)]
        s=m.evaluate(m.tag(h,['a','b']))
        self.assertEqual([v['matched'] for v in s['halves']],[26,26])
        self.assertEqual(s['random']['equal'],10000)
        self.assertEqual(s['total']['best'],9)
        self.assertLess(s['total']['without_best'],s['total']['change'])
if __name__=='__main__':unittest.main()
