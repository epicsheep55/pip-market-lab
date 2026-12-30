"""Public offers only. Synthetic examples are never written to a field record."""
import unittest,copy,json,sys
from score import *
A='481c4e8a7cd28f0e52fb73741bdb8a55fea9d4df7fd627598e024b2f38d7187d'
SY='BTCUSDT'
def opening(minimum="5"):
    return dict(receipt=122.0,min={SY:minimum},ticks={SY:[122000,'99','100','1','1']})
def closing(bid='100'):
    return dict(receipt=125.0,ticks={SY:[125000,bid,'121','1','1']})
class Tests(unittest.TestCase):
    def test_receipt(self):
        info=load([A])
        ans=score(info,[A])
        self.assertEqual(ans['distinct_selection_windows'],2)
        a=ans['windows'][0]
        self.assertEqual(len(a['choices']),24)
        self.assertEqual(a['picks'],['BTCUSDT','ZECUSDT'])
        self.assertEqual(sum(t['net']==0 for t in a['choices']),22)
        self.assertEqual(sum(t['net']is None for t in a['choices']),2)
        self.assertEqual(ans['closed_for_promotion'],0)
    def test_bad_hash(self):
        with self.assertRaises(ValueError):load(['0'*64])
    def test_disallow_modified_history(self):
        x=load([A])['a']
        b=clean(get(HERE/'began-a.json'))
        t=clean(get(HERE/'Design.json'))['frozen']
        for mutate in [lambda v:v.update(halt=True),lambda v:v.update(done=b['at']-2),
                       lambda v:v['picks']['majors'].pop(),lambda v:v['attempts'].pop(),
                       lambda v:v['bars']['BTCUSDT'][33].__setitem__(0,1),
                       lambda v:v['attempts'][2].update(digest='e'*64),
                       lambda v:v['attempts'][1].update(status=429),lambda v:v.update(mood=-10)]:
            e=copy.deepcopy(x);mutate(e)
            with self.assertRaises(ValueError):verify_raw('a',b,e,t)
    def test_exact(self):
        # No change in price. 620000 * 0.998**2 = 617522.48, floor once, subtract principal and 6200.
        q=quote(SY,opening(),closing())
        self.assertEqual(q['net'],{'spread':0,'standard':-8678,'stress':-18585})
        self.assertEqual(q['capacity'],'above ceiling')
        self.assertEqual(quote(SY,opening(),closing('105'))['net']['spread'],31000)
    def test_access_flags(self):
        for v,k in [('0.80','above ticket'),('0.62','minimum met only'),('0.81','above ceiling')]:
            self.assertEqual(quote(SY,opening(v),None)['capacity'],k)
        a=opening();del a['min'][SY]
        self.assertEqual(quote(SY,a,closing())['capacity'],'unknown')
    def test_no_old_quote(self):
        for t in [True,0,125001,31000]:
            a=opening();a['ticks'][SY][0]=t
            with self.assertRaises(ValueError):quote(SY,a,closing())
    def test_decimals(self):
        for t in ['3E-9','0.01234567','1.09','999']:
            self.assertEqual(decimal_string(t),F(t))
        for t in ['inf','NaN','-4','+0.99','0','10E+56','1E-17',True,[],4.3]:
            with self.assertRaises(ValueError):decimal_string(t)
    def test_depth(self):
        a=opening();a['ticks'][SY][4]='0.0061'
        self.assertEqual(quote(SY,a,closing())['price'],'entry depth')
        b=closing();b['ticks'][SY][3]='0.006182'
        q=quote(SY,opening(),b)
        self.assertEqual(q['price'],'exit depth')
        self.assertIsNone(q['net']['spread'])
        self.assertIsNone(q['net']['standard'])
        self.assertEqual(q['net']['stress'],-18585)
    def test_gap(self):
        a=opening();b=closing()
        self.assertEqual(quote(SY,a,None)['net'],{})
        b['ticks']={}
        self.assertEqual(quote(SY,a,b)['price'],'exit missing')
        a['ticks']={}
        self.assertEqual(quote(SY,a,b)['price'],'entry missing')
    def test_tick_order(self):
        a=opening();b=closing()
        b['ticks'][SY][0]=122000
        with self.assertRaises(ValueError):quote(SY,a,b)
        a['ticks'][SY][1]='104'
        with self.assertRaises(ValueError):quote(SY,a,closing())
    def test_comparator(self):
        info=load([A])
        a=opening();b=closing('105')
        a['ticks']['SOLUSDT']=a['ticks'][SY][:]
        b['ticks']['SOLUSDT']=[125000,'106','117','1','1']
        ans=score(info|{'0':a,'2':b},[A])
        cmp=ans['windows'][0]['choices']
        self.assertEqual(cmp[4]['chosen'],SY)
        self.assertEqual(cmp[4]['capacity'],'above ceiling')
        self.assertLess(cmp[4]['vs_sol'],0)
        self.assertGreater(cmp[4]['net'],0)
        self.assertIsNone(cmp[9]['net'])
        self.assertEqual(cmp[0]['net'],0)
        self.assertIsNone(cmp[-1]['vs_sol'])
        self.assertEqual(ans['eligible_pilot_count'],0)
if __name__=='__main__':unittest.main()
