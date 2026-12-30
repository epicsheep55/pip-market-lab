import random,unittest
from evaluate import *
from separate import audit
def ticket(amount=700000,deposit=0):
    return dict(amount_in=amount,locked=deposit,at=0,start=300)
def bar(a=100,c=None,lo=None,hi=None):
    if c is None:c=a
    return [a,hi if hi is not None else max(a,c),lo if lo is not None else min(a,c),c,1]
def candles(*source):
    p=source[-1][3] if source else 100
    return list(source)+[bar(p)for _ in range(12-len(source))]
def runone(b,order=None):
    if order is None:order=ticket()
    data=prices({j*300:c for j,c in enumerate(b)},0,12)
    z=compare_one(order,data)
    compare(order,b,z,False)
    return z
class Checks(unittest.TestCase):
    def test_flat(self):
        r=runone(candles())['results']
        for k in METHODS:
            self.assertEqual(r[k]['why'],'time')
            self.assertLess(r[k]['net'],0)
            self.assertEqual(len(r[k]['sales']),1)
            self.assertEqual(r[k]['net'],(int(700000*G)-700000-6129)*100000)
    def test_soon(self):
        z=runone(candles(bar(100,153,79)))['results']
        for name in METHODS:
            r=z[name]
            self.assertEqual((r['why'],r['tiers']),('hard',0))
            self.assertEqual(r['sales'][0]['bar'],0)
    def test_deposit_stop(self):
        plain=runone(candles(bar(100,96)))['results']['original']
        both=runone(candles(bar(100,96)),ticket(700000,1521825))['results']['original']
        self.assertEqual(plain['why'],'time')
        self.assertEqual(both['why'],'hard')
    def test_difference(self):
        r=runone(candles(bar(100,88)))['results']
        self.assertEqual(r['original']['why'],'hard')
        self.assertEqual(r['mark']['why'],'time')
    def test_recheck(self):
        r=runone(candles(bar(100,125),bar(101,100)))['results']['staged']
        self.assertEqual((r['checks'],r['rejected'],r['tiers']),(1,1,0))
    def test_fee_rejection(self):
        r=runone(candles(bar(100,121),bar(121,110)))['results']['staged']
        self.assertEqual((r['checks'],r['rejected'],r['tiers']),(1,1,0))
    def test_two(self):
        r=runone(candles(bar(100,132),bar(131,155),bar(160,156)))['results']['staged']
        self.assertEqual((r['why'],r['tiers']),('time',2))
        self.assertEqual([s['shares']for s in r['sales']],[2,1,1])
        self.assertEqual([s['bar'] for s in r['sales']],[1,2,11])
    def test_trail(self):
        r=runone(candles(bar(100,130),bar(130,119,117)))['results']['staged']
        self.assertEqual([s['action']for s in r['sales']],['first','trail'])
        self.assertEqual(r['sales'][1]['bar'],1)
    def test_gap(self):
        r=runone(candles(bar(100,130),bar(130,156),bar(119,125)))['results']['staged']
        self.assertEqual([s['action']for s in r['sales']],['first','trail'])
        self.assertEqual(r['sales'][1]['where'],'open')
    def test_prior_high(self):
        r=runone(candles(bar(100,128,99,404),bar(132,136)))['results']['staged']
        self.assertEqual((r['tiers'],r['why']),(1,'time'))
    def test_adverse_after_partial(self):
        r=runone(candles(bar(100,130),bar(131,130,43)))['results']['staged']
        self.assertEqual([s['action']for s in r['sales']],['first','hard'])
        self.assertLess(r['net'],0)
    def test_no_last_price_chase(self):
        r=runone([bar()for _ in range(11)]+[bar(100,180)])['results']['staged']
        self.assertEqual(r['tiers'],0)
        self.assertEqual(r['checks'],0)
    def test_missing(self):
        self.assertIsNone(prices({0:bar()},0,3))
        for c in [bar(100,100,101),bar(100,100,97,99),bar(float('inf')),bar(True),bar(0)]:
            self.assertRaises(ValueError,prices,{0:c},0,3)
        for pos in [ticket(750000,1521825),ticket(419999),ticket(421000,10),ticket(820000)]:
            self.assertRaises(ValueError,funds,pos)
    def test_schedule(self):
        order=ticket()
        series={j*300:bar()for j in range(1,13)}
        d=runone(candles())['results']['original']
        order.update(exit='time',net=dollars(d['net']),end=1200,amount_out=d['sales'][0]['usd'])
        self.assertEqual(case(order,series,3900)['status'],'ready')
        self.assertEqual(case(order,series,3800)['status'],'late')
        del series[1800]
        self.assertEqual(case(order,series,3900)['status'],'missing')
        order['end']=900
        self.assertRaises(ValueError,case,order,series,3900)
    def test_summary(self):
        self.assertIsNone(sample([])['mean'])
        self.assertIsNone(sample([1])['excluding_best'])
        self.assertEqual(sample([-1,0,2])['wins'],1)
        self.assertEqual(sample([-1,0,2])['ties'],1)
        self.assertEqual(sample([-1,0,2])['excluding_best'],-5e-12)
        self.assertEqual(describe([],False)['staged']['n'],0)
    def test_agreement(self):
        gen=random.Random(92727)
        for i in range(450):
            order=ticket(gen.randrange(420000,722000),gen.choice([0,767350,1521825]))
            candles=[];p=1000
            for j in range(12):
                a=max(1,p+gen.randint(-30,40));c=max(1,a+gen.randint(-70,145))
                l=max(1,min(a,c)-gen.randint(0,60));h=max(a,c)+gen.randint(0,65)
                candles.append([v/1e9 for v in (a,h,l,c)]+[10000.])
                p=c
            market=prices({t*300:u for t,u in enumerate(candles)},0,12)
            for adv in (True,False):
                z=compare_one(order,market,adv)
                self.assertEqual(compare(order,candles,z,adv),4)
if __name__=='__main__':unittest.main()
