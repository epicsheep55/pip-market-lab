from unittest import TestCase
from collections import defaultdict
import follow_prices as f
from test_wallet_votes import example
def x():
    return dict(tag='a',pool='p',t=f.OPEN,price=1.,cost=f.cost(600000,584000,767350,True))
def obs(dt,**kw):
    return dict(dict(token='a',pool='p',obs=f.OPEN+dt,t=f.OPEN+dt+3,good=True,p=1.33),**kw)
class Tests(TestCase):
    def test_group(self):
        for v in range(13):
            r=example(v);r['t']=f.OPEN
            expected=None if v<8 else 'near'if v<10 else 'full'
            self.assertEqual(f.category(r),expected)
            self.assertIsNone(f.category(dict(r,t=f.OPEN-1)))
            self.assertIsNone(f.category(dict(r,t=f.END)))
            self.assertIsNone(f.category(dict(r,watch=True)))
        self.assertEqual(f.category(dict(r,approved=False)),'other')
        self.assertEqual(f.category(dict(r,guards=False,approved=False)),'veto')
        self.assertEqual(f.category(dict(r,clean=False,approved=False)),'no_price')
    def test_expenses(self):
        a=f.cost(420000,405324,767350,True)
        self.assertTrue(a['kept']and a['initial']and a['prior_room'])
        self.assertFalse(a['room'])
        self.assertGreater(a['hurdle'],a['prior_hurdle'])
        self.assertFalse(f.cost(820000,793000,767350,True)['initial'])
        self.assertTrue(f.cost(600000,584000,767350,False)['room'])
        self.assertFalse(f.cost(720000,710000,767350,True)['kept'])
        self.assertTrue(f.cost(720000,710000,767350,True)['initial'])
        for bad in (0,-1,1.0):
            with self.assertRaises(ValueError):f.cost(420000,bad,767350,True)
    def test_same_pool_and_time(self):
        ignored=[obs(899),obs(900,token='other'),obs(910,pool='else'),obs(930,good=False),obs(1000,t=f.OPEN+1291),obs(1201)]
        self.assertEqual(f.follow(x(),ignored,15,f.END),'missing')
        self.assertEqual(f.follow(x(),[],15,f.OPEN+1279),'waiting')
        self.assertAlmostEqual(f.follow(x(),[obs(900),obs(1010,p=1.44)],15,f.END),.33)
        self.assertAlmostEqual(f.follow(x(),[obs(1200)],15,f.END),.33)
        self.assertEqual(f.follow(x(),[obs(1200)],15,f.OPEN+1200),'waiting')
    def test_followup_cap(self):
        sig=x();sig['t']=f.END-1
        self.assertEqual(f.follow(sig,[],60,f.CLOSE-1),'waiting')
        self.assertEqual(f.follow(sig,[],60,f.CLOSE),'missing')
    def test_first_per_mint(self):
        r=x()
        out=f.tally([r,dict(r,t=f.OPEN+1)],{'p':[obs(900),obs(3600,p=.6)]},f.END)
        self.assertEqual((out['tokens'],out['reviews'],out['15']['positive'],out['60']['positive']),(1,2,1,0))
        self.assertEqual((out['15']['above'],out['15']['eligible'],out['ready']),(1,0,0))
        self.assertEqual(f.tally([r],defaultdict(list),f.END)['60']['missing'],1)

