from explain import *
import unittest
from test_compare import asset,testmark,TEAM,T
from compare import compare,choices
def rows():
    entries=[asset('X',10),asset('Y',9),asset('Z',11),asset('Q',12),asset('R',8)]
    exits=[testmark('X',99.9),testmark('Y',97),testmark('Z',102),testmark('Q',101.4),testmark('R',96)]
    return [compare(0,TEAM,k,x,c,{m['symbol']:m for m in exits})for k,x,c in choices(0,TEAM,{r['symbol']:r for r in entries})]
def fake(i,z=None):
    return dict(slot=i,status='priced'if z is not None else'missing_peer',net=z)
def mark(i,s,stamp,later,price=1):
    return dict(slot=i,team='t',symbol=s,stamp=stamp,later_at=later,bid=1,later_bid=price)
class Examples(unittest.TestCase):
    def test_declared(self):check_lock()
    def test_weights_and_threshold(self):
        x=part([fake(0,1), fake(0,-1),fake(1,2),fake(1),fake(1),fake(1),fake(2)],'x')
        self.assertEqual(x['planned_starts'],3)
        self.assertEqual(x['unpriced_starts'],1)
        self.assertAlmostEqual(x['unknown_weight'],7/12)
        self.assertAlmostEqual(x['observed_component'],1/6)
        self.assertAlmostEqual(x['required_missing'],-2/7)
        self.assertAlmostEqual(x['scenarios']['1'],.75)
    def test_all_absent(self):
        x=part([fake(0),fake(1)],'x')
        self.assertEqual(x['unknown_weight'],1)
        self.assertIsNone(x['required_missing'])
        self.assertTrue(all(y is None for y in x['scenarios'].values()))
    def test_no_start(self):
        x=part([dict(status='no_peer')],'x')
        self.assertIsNone(x['unknown_weight'])
        self.assertEqual(x['planned_pairs'],0)
        self.assertEqual(x['skipped_peer'],1)
    def test_all_present(self):
        x=part([fake(0,1),fake(1,3),fake(1,2),fake(1,1)],'x')
        self.assertEqual(x['observed_component'],1.5)
        self.assertEqual(x['unknown_weight'],0)
        self.assertIsNone(x['required_missing'])
        self.assertEqual(set(x['scenarios'].values()),{1.5})
    def test_accounting(self):
        x={s['arm']:s for s in summarize(rows(),[])[0]['studies']}
        self.assertTrue(all(s['net']is not None for s in x.values()))
        z=x['score10']['costs']
        self.assertAlmostEqual(z['move'],0)
        self.assertAlmostEqual(z['spread_effect'],.1)
        self.assertAlmostEqual(z['allowance'],.1998)
        self.assertAlmostEqual(z['net'],-.2998)
        self.assertLess(z['zero_cost_sale_pct'],0)
        self.assertAlmostEqual(x['10vs9']['net'],.998*2.9)
        self.assertAlmostEqual(x['10vs9']['stress'],.995*2.9)
        self.assertIsNone(x['10vs9']['costs'])
        self.assertAlmostEqual(x['cash']['costs']['zero_cost_sale_pct'],100*1.4/101.4)
    def test_invalid_records(self):
        r=rows()[0]
        for a in ('net','reference_net','gross','stress'):
            with self.assertRaises(ValueError):
                describe([r|{a:r[a]+.003}],r['comparison'])
        with self.assertRaises(ValueError):describe([r,r],r['comparison'])
    def test_same_source(self):
        x=[mark(0,'X',1,99),mark(1,'X',99,210),mark(2,'X',215,330),mark(3,'X',330,None)]
        a,b=overlap(x)
        self.assertEqual((a['identical_times'],a['disputed'],a['eligible'],a['closest']),(2,0,3,0))
        x[1]['bid']=1.01
        self.assertEqual(overlap(x)[0]['disputed'],1)
        with self.assertRaises(ValueError):overlap(x+[x[0]])
        with self.assertRaises(ValueError):overlap(x+[mark(4,'Y',1,9),mark(5,'Y',8,11)])
    def test_neutral(self):
        x,_=summarize([],[])
        self.assertTrue(all(s['net'] is None for s in x['studies']))
if __name__=='__main__':unittest.main()
