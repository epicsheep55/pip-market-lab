"""No real prices. Day, settlement, money and affordability checks."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import DAY,date,Quote,Block,blocks,old_coin,stock,COLUMNS,next_month,number
from model import Purse,D,Z,ONE,CAP,targets,shares,M_HEADER,O_HEADER,all_cases
import unittest,dataclasses,random,decimal
from decimal import Decimal
HIGH=(D('100000000'),)*2
def levels(q):
    return tuple(D(str(x)) for x in q)
def frame(s='2020-01',before=(100,100,100),on=True,entry=(100,100,100),end=(100,100,100),vol=HIGH):
    d=date.fromisoformat(s+'-01')
    k=next_month(d)-DAY
    return Block(s,levels(before),on,Quote(d+DAY,levels(entry),vol),Quote(d+7*DAY,levels(entry),vol),
                 levels(entry),Quote(k,levels(end),vol),k-DAY)
def book(policy='Gate',mode='Keep',cost='Base'):
    return Purse('Test',policy,cost,mode)
def fabricated():
    spy={};coins={n:{}for n in ('BTC','ETH')};t=date(2019,11,1);i=0
    while t<=date(2026,7,1):
        if t.weekday()<5:spy[t]=100+D(i)/100
        for n,d in coins.items():
            d[t]=(D(1000+i),D(1001+i),D(400000+i))
        t+=DAY;i+=1
    return spy,coins
def synthetic():
    data=blocks(*fabricated())
    rnd=random.Random(951)
    p=(100,100,100)
    out=[]
    for b in data:
        begin=tuple(v*D(rnd.randint(95,105))/D(100)for v in p)
        finish=tuple(v*D(rnd.randint(84,118))/D(100)for v in begin)
        out.append(frame(b.ym,p,rnd.choice([True,False]),begin,finish))
        p=finish
    return out

class Cases(unittest.TestCase):
    def test_calendar(self):
        s,c=fabricated()
        a=blocks(s,c)
        self.assertEqual(len(a),78)
        self.assertEqual(a[0].ym,'2020-01')
        self.assertEqual(a[0].sale.day,date(2020,1,1))
        self.assertEqual(a[0].buy.day,date(2020,1,7))
        self.assertEqual(a[0].end.px[1],c['BTC'][date(2020,1,31)][1])
        self.assertEqual(a[0].buy.px[2],c['ETH'][date(2020,1,8)][0])
        self.assertEqual(a[0].buy.volume[0],c['BTC'][date(2020,1,6)][2])
        self.assertEqual(a[0].sale.volume[1],c['ETH'][date(2019,12,31)][2])
        self.assertEqual(a[0].pay_mark[0],s[date(2020,1,6)])
        self.assertTrue(all(x.risk for x in a))
        self.assertEqual(a[1].last_stock,date(2020,2,28))
        self.assertEqual(a[1].end.day,date(2020,2,29))
    def test_no_forward(self):
        s,c=fabricated();a=blocks(s,c)
        x=date(2020,1,31)
        c['ETH'][x]=(D(102),D(5),D(100))
        b=blocks(s,c)
        self.assertEqual(a[0].risk,b[0].risk)
        self.assertNotEqual(a[1].risk,b[1].risk)
        self.assertEqual(a[0].buy,b[0].buy)
    def test_gap(self):
        s,c=fabricated()
        del c['BTC'][date(2020,2,29)]
        with self.assertRaises(KeyError):blocks(s,c)
    def test_bad_decimals(self):
        for v in ['nan','INF','1,2','4_4','1 ','0','-1','',None,10]:
            with self.assertRaises(ValueError):number(v)
    def test_series_failure(self):
        with self.assertRaises(ValueError):stock(b'Date,SPY\n2020-01-01,100\n')
        with self.assertRaises(ValueError):old_coin(b'date,open,high,low,close\n2019-11-01,1,1,1,3\n',b'open_ms,volume,close_ms,trades\n1572566400000,80,1572652799999,3\n')
    def test_weights(self):
        self.assertEqual(shares('Gate',True),shares('Mix',False))
        self.assertEqual(shares('Gate',False),shares('GateCore',True))
        self.assertEqual(shares('GateETH',True)[1],Z)
        for q in ('Gate','GateCore','Mix','Cash','Index','GateBTC','GateETH'):
            for f in (False,True):self.assertLessEqual(sum(shares(q,f)),ONE)
    def test_no_churn(self):
        buys,sales=targets('Gate',True,CAP,Z,levels((320,40,40)),levels((100,100,100)))
        self.assertEqual(sum(buys+sales),Z)
        buys,sales=targets('Gate',False,CAP,Z,levels((320,40,40)),levels((100,100,100)))
        self.assertEqual(sales,[Z,D(40),D(40)])
    def test_order_threshold(self):
        amounts,sales=targets('Mix',True,CAP,Z,levels((320,40.1,39.9)),levels((100,100,100)))
        self.assertEqual(sales[1],D('0.10'))
        self.assertEqual(amounts[2],D('10'))
    def test_fixed_cash(self):
        x=book('Cash','Draw').run(synthetic())
        self.assertFalse(x.orders)
        self.assertEqual(x.cash,CAP)
        self.assertEqual(x.paid,Z)
    def test_flat_friction(self):
        x=book().run([frame()])
        self.assertLess(x.cash,CAP)
        self.assertEqual(x.cash,CAP-x.fees)
        self.assertEqual(len(x.orders),6)
        self.assertEqual(x.orders[0][7],'2020-01-02')
        self.assertEqual(x.orders[1][7],'2020-01-03')
        self.assertEqual(x.orders[-1][7],'2020-01-31')
        self.assertEqual(x.orders[-3][7],'2020-01-30')
        self.assertEqual(x.orders[0][10],ONE+x.orders[0][9]*D('0.0005'))
        self.assertEqual(x.orders[2][10],x.orders[2][9]*D('0.002'))
        self.assertGreater(book(cost='Stress').run([frame()]).fees,x.fees)
    def test_decline(self):
        x=book('Gate','Draw').run([frame(end=(50,50,50))])
        self.assertEqual(x.paid,Z)
        self.assertLess(x.cash,D('20100'))
    def test_hold_policy(self):
        x=book('Index').run(synthetic())
        self.assertEqual(len(x.orders),2)
        self.assertEqual(x.orders[0][8],x.orders[1][8])
        self.assertEqual(x.orders[0][11],x.orders[1][11])
    def test_volume(self):
        low=frame(vol=(D('0.01'),)*2);x=book().run([low])
        self.assertEqual(x.refused,2)
        self.assertEqual(x.buys,1)
        blocked=dataclasses.replace(frame(),end=low.end)
        with self.assertRaisesRegex(ValueError,'unpriced'):book().run([blocked])
    def test_draw_no_extra_money(self):
        x=book('Index','Draw').run([frame(end=(200,100,100)),frame('2020-02',(200,100,100),True,(200,100,100),(200,100,100))])
        self.assertLess(x.months[0][M_HEADER.index('due')],D('2100'))
        self.assertGreater(x.months[0][M_HEADER.index('due')],D('1900'))
        self.assertEqual(x.months[1][M_HEADER.index('due')],D('4000'))
        self.assertEqual(x.months[0][M_HEADER.index('paid')],Z)
        self.assertEqual(x.real+CAP,x.cash+x.paid)
        self.assertEqual(x.paid,sum(r[M_HEADER.index('due')]for r in x.months))
    def test_mid_cycle_loss(self):
        x=book('Index','Draw').run([frame(end=(200,100,100)),frame('2020-02',(200,100,100),True,(94,100,100),(91,100,100))])
        self.assertEqual(x.paid,Z)
    def test_stress_of_sharing(self):
        y=synthetic()
        n=0
        for x in all_cases(y):
            n+=1
            self.assertEqual(sum(q[M_HEADER.index('closures')]for q in x.months),sum(bool(r[9])for r in x.orders if r[5]=='End')+sum(q[M_HEADER.index('closures')]for q in x.months[:-1])+sum(r[5]=='Sell' and r[6]not in [z[6]for z in x.orders if z[5]=='End']for r in x.orders if r[4]==x.months[-1][4]))
            self.assertEqual(x.cash+x.paid,x.prev)
            self.assertLess(abs(sum(q[M_HEADER.index('change')]for q in x.months)-(x.prev-CAP)),D('1e-33'))
            self.assertLess(abs(x.fees-sum(q[10]for q in x.orders)),D('1e-33'))
            self.assertGreaterEqual(x.cash,0)
            self.assertEqual(sum(x.qty),Z)
        self.assertEqual(n,252)
if __name__=='__main__':unittest.main(verbosity=2)
