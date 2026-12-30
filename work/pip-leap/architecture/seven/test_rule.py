"""Closed-candle fixtures. No real market data."""
import unittest
from rule import *
D=10**8
def h(c=103,high=104,v=101,open_at=100,low=100,n=90000):
    return [open_at*D,high*D,low*D,c*D,500000*D,500000*v*D,n]
def past():return {k:h()for k in COINS}
def tape():
    return {i:Bar(i,100*D,104*D,100*D,103*D,500000*D,50500000*D,85000)for i in range(FIRST-DAY,FIRST+DAY+2*H,H)}
def row(t):
    return dict(t=t,h=past(),selection='BNB',unfiltered='BNB',f={k:[100,101,101,None]for k in COINS})
class Seven(unittest.TestCase):
    def test_time(self):
        clock=calendar()
        self.assertEqual((len(clock),clock[-1],clock[365]),(729,LAST,CUT))
        self.assertEqual(len(clock[::2]),365)
    def test_no_future(self):
        q=tape();a=history(q,FIRST)
        for t in list(q):
            if t>=FIRST:q[t]=None
        self.assertEqual(history(q,FIRST),a)
        with self.assertRaises(KeyError):history({k:v for k,v in q.items()if k!=FIRST-H},FIRST)
    def test_lookback(self):
        x=tape()
        x[FIRST-24*H]=x[FIRST-24*H]._replace(open=102*D,high=110*D)
        x[FIRST-H]=x[FIRST-H]._replace(close=101*D)
        self.assertEqual(history(x,FIRST),[102*D,110*D,100*D,101*D,12000000*D,1212000000*D,2040000])
    def test_delay(self):
        q=tape()
        q[FIRST]=q[FIRST]._replace(open=99*D,low=70*D)
        q[FIRST+H+DAY]=q[FIRST+H+DAY]._replace(open=116*D,low=83*D)
        self.assertEqual(future(q,FIRST),[100*D,116*D,116*D,None])
    def test_stop(self):
        q=tape()
        q[FIRST+H]=q[FIRST+H]._replace(low=85*D)
        q[FIRST+2*H]=q[FIRST+2*H]._replace(low=41*D)
        self.assertEqual(future(q,FIRST)[2:],[85*D,0])
        self.assertEqual(change([100,120,85,0],20,True),F('-15.17'))
        self.assertEqual(change([100,120,85,0],20,False),F('19.76'))
    def test_last_stop(self):
        q=tape();q[FIRST+24*H]=q[FIRST+24*H]._replace(low=84*D)
        self.assertEqual(future(q,FIRST)[2:],[84*D,23])
    def test_sale_once(self):
        self.assertEqual(change([100,100,100,None],20,True),F('-0.2'))
        self.assertEqual(change([100,110,110,None],50,True),F('9.45'))
    def test_tie(self):
        p=past()
        self.assertEqual(choose(p)[:2],('BNB','BNB'))
        p['TAO']=h(104)
        self.assertEqual(choose(p)[:2],('TAO','TAO'))
        p['TAO']=h(104,n=21999)
        self.assertEqual(choose(p)[:2],('BNB','TAO'))
    def test_risk(self):
        self.assertTrue(all(check('BTC',h(),F('-.04'))[1]))
        self.assertFalse(all(check('BTC',h(),F('-.04001'))[1]))
        self.assertTrue(all(check('ZEC',h(),F('-.0375'))[1]))
        self.assertFalse(all(check('TAO',h(),F('-.0301'))[1]))
    def test_stretch(self):
        self.assertTrue(all(check('SOL',h(106,106),0)[1]))
        self.assertFalse(all(check('SOL',h(107,107),0)[1]))
        self.assertTrue(all(check('TAO',h(107,107),0)[1]))
        self.assertTrue(all(check('TAO',h(111,120),0)[1]))
        self.assertFalse(all(check('TAO',h(111,121),0)[1]))
    def test_overlap(self):
        for _,_,_,limit,rise in RULES.values():self.assertLess(F(rise*100,55),limit)
    def test_dollars(self):
        x=h();x[4:]=[250000*D,25000000*D,50000]
        self.assertTrue(all(check('BNB',x,0)[1]))
        x[5]-=1;self.assertFalse(all(check('BNB',x,0)[1]))
    def test_flat(self):
        p={k:h(100,100,100)for k in COINS}
        self.assertIsNone(choose(p)[0])
    def test_cheaper(self):
        x=row(FIRST)
        x['f']['ETH']=[100,120,120,None]
        a=outcome(x,20,True)
        self.assertEqual(a['without_filter'],a['selected'])
        self.assertLess(a['selected'],a['peers'])
    def test_zero(self):
        g=figures([])
        self.assertIsNone(g['mean'])
        self.assertFalse(ahead(g))
        self.assertFalse(positive(0))
    def test_no_switch(self):
        z=score([row(t)for t in calendar()])
        self.assertFalse(z['consistent'])
        self.assertEqual(z['cases']['20'][0]['all']['mean'],.798)
        self.assertEqual(z['cases']['20'][0]['all']['change'],0)
    def test_tamper(self):
        x=[row(t) for t in calendar()]
        x[0]['selection']='TAO'
        with self.assertRaises(ValueError):score(x)
        with self.assertRaises(ValueError):score(x[1:])
    def test_empty(self):
        with self.assertRaises(ValueError):choose({})
        with self.assertRaises(ValueError):movement([0]*7)
        with self.assertRaises(ValueError):change([100,100,90,1],0,True)
if __name__=='__main__':unittest.main()
