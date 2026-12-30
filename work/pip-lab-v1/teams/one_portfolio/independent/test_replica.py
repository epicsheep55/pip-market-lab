"""Invented calendars, counterexamples, and independent identities."""
from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replica import *
from source import us_days,days
M1=date(2020,1,1)
DA=date.fromisoformat
def fictitious(trend=False, wide=False):
    # These invented numbers only exercise accounting and chronology.
    spy={}
    coins={a:{} for a in SYMS[1:]}
    for i,d in enumerate(us_days(DA('2019-11-01'),DA('2026-06-30'))):
        spy[d]=D('100.001') if not trend else D(10000+((i*4)%71)-35+(i if wide else 0))/100
    for i,d in enumerate(days(DA('2019-11-01'),DA('2026-06-30'))):
        for j,a in enumerate(coins):
            value=D(10+j*2) if not trend else D(2000+((i*(3+j))%183)-91+(i if wide else 0))/100
            coins[a][d]=(value*D('.99') if trend else value,value*2,value/2,value,D('5000000'))
    return Tape(spy,coins)
def trade_book(policy='Mix',mode='Keep',cost='Base'):
    b=Book(('2020',policy,cost,mode))
    b.monthkey=b.case+('2020-01',)
    b.buys=b.sales=b.closed=b.refused=0
    return b
def quotes(px=('100','100','100'),caps=('5000','5000')):
    return tuple(map(D,px)),(M1,M1+DAYS,M1+DAYS),(None,*map(D,caps))

class Controls(unittest.TestCase):
    def test_gate(self):
        q=fictitious()
        self.assertEqual(q.calendar(M1),(DA('2020-01-02'),DA('2020-01-08'),DA('2020-01-31'),DA('2020-01-31')))
        for a in SYMS[1:]:
            q.assets[a][DA('2019-12-31')]=(ONE,ONE,ONE,D(20),ONE)
        # SPY flat turns the signal off even if both crypto assets rose.
        b=trade_book('Gate')
        b.one_month(q,M1,True,False)
        self.assertEqual(b.months[0]['gate'],0)
        self.assertEqual([r['asset'] for r in b.orders],['SPY'])
        q.spy[DA('2019-12-31')]=D('100.002')
        b=trade_book('Gate')
        b.one_month(q,M1,True,False)
        self.assertEqual(b.months[0]['gate'],1)
        self.assertEqual([r['asset'] for r in b.orders],list(SYMS))
        self.assertEqual([r['date'] for r in b.orders],['2020-01-02','2020-01-03','2020-01-03'])
    def test_no_future(self):
        a=fictitious(True)
        b=fictitious(True)
        for t in b.times:
            if t>=DA('2020-02-01'):b.spy[t]*=10
        for asset in b.assets.values():
            for t in list(asset):
                if t>=DA('2020-02-01'):asset[t]=tuple(x*5 for x in asset[t])
        lhs,rhs=trade_book(),trade_book()
        lhs.one_month(a,M1,True,False)
        rhs.one_month(b,M1,True,False)
        self.assertEqual(lhs.orders,rhs.orders)
        self.assertEqual(lhs.months,rhs.months)
    def test_weekend(self):
        x=fictitious()
        sunday=DA('2020-05-31')
        x.assets['BTC'][sunday]=(D(99),D(99),D(99),D(99),D(11))
        x.assets['BTC'][sunday+DAYS]=(D(77),D(77),D(77),D(77),D(2000000))
        j=x.quote(sunday+DAYS)
        self.assertEqual(x.mark(sunday)[1],D(99))
        self.assertEqual(x.mark(sunday)[0],x.spy[DA('2020-05-29')])
        self.assertEqual(j[0][1],D(10))
        self.assertEqual(j[1][1],DA('2020-06-02'))
        self.assertEqual(j[2][1],D('.11'))
    def test_lag_late_credits(self):
        b=trade_book(mode='Draw')
        b.buy((D('20000'),D('3000'),D('5000')),quotes())
        b.sell('Sell',[ONE,ONE,ZERO],quotes(('110','100','80')))
        self.assertGreater(b.unsettled,ZERO)
        with self.assertRaises(ValueError):b.buy((ONE,ZERO,ZERO),quotes())
        with self.assertRaises(ValueError):b.payment(D(1000),[D(110)]*3)
        b.release()
        self.assertEqual(b.unsettled,0)
    def test_at_most_once(self):
        b=trade_book(mode='Draw')
        b.buy((D('20000'),D('3000'),D('5000')),quotes())
        # Unrealized gains alone cannot fund the payout.
        marks=[D(200)]*3
        self.assertEqual(b.payment(CAP,marks),ZERO)
        b.sell('Sell',[D(10),D(5),D(3)],quotes(('200','200','200')))
        b.release()
        expected=cut(b.profit)
        self.assertGreater(expected,0)
        self.assertEqual(b.payment(CAP,marks),expected)
        self.assertEqual(b.payment(CAP,marks),0)
        b.sell('Sell',[D(10),D(5),D(3)],quotes(('200','200','200')))
        b.release()
        self.assertEqual(b.payment(CAP,[ONE]*3),0)
    def test_clamp_after_spy(self):
        b=trade_book()
        b.buy((D('32000'),D('4000'),D('4000')),quotes())
        cap=cut((START-b.orders[0]['fee'])/10)
        self.assertGreater(b.cash,0)
        self.assertLess(cap,D('4000'))
        for a in b.orders[1:]:
            self.assertLessEqual(a['basis'],cap)
            self.assertGreater(a['basis'],cap-D('.00001'))
        self.assertEqual(b.orders[1]['units'],b.orders[2]['units'])
        b.check()
    def test_cent_max_and_threshold(self):
        b=trade_book()
        b.buy((D('9.999'),D('10'),D('10.00999')),quotes())
        self.assertEqual(len(b.orders),2)
        self.assertEqual(b.orders[0]['units'],b.orders[1]['units'])
        self.assertEqual(b.orders[0]['units'],D('.09980039'))
        self.assertEqual(b.refused,0)
    def test_borrowing_block(self):
        b=trade_book()
        b.buy((D('39999.98'),D('4000'),D('4000')),quotes())
        self.assertEqual([a['asset'] for a in b.orders],['SPY'])
        self.assertLess(b.cash,D('.03'))
        with self.assertRaises(ValueError):b.sell('Sell',[D('1000'),ZERO,ZERO],quotes())
        self.assertEqual(b.sales,0)
    def test_partial_basis(self):
        p=Position(D(40),D('401.35'))
        self.assertEqual(p.remove(D(14)),D('140.4725'))
        self.assertEqual(p.remove(D(26)),D('260.8775'))
        self.assertEqual((p.count,p.capital),(ZERO,ZERO))
    def test_limit(self):
        b=trade_book()
        b.buy((ZERO,D(100),D(100)),quotes(caps=('0.0001','0.0001')))
        self.assertEqual(b.refused,2)
        self.assertEqual(b.orders,[])
        b.buy((ZERO,D(100),D(100)),quotes())
        with self.assertRaises(CannotExit):b.sell('Sell',[ZERO,b.pos[1].count,ZERO],quotes(caps=('0.0001','1000')))
        self.assertEqual(b.fail['asset'],'BTC')
    def test_sale_obstruction(self):
        b=trade_book()
        b.buy((D(100),D(100),D(100)),quotes())
        with self.assertRaises(CannotExit):b.sell('Sell',[D('.001'),ZERO,ZERO],quotes())
        with self.assertRaises(CannotExit):b.sell('Sell',[ZERO,D('.001'),ZERO],quotes())
    def test_low_volume(self):
        q=fictitious()
        q.assets['ETH'][DA('2020-12-30')]=(D(12),D(12),D(12),D(12),D('.001'))
        b=trade_book()
        self.assertFalse(b.run(q))
        self.assertEqual(b.fail['phase'],'End')
        self.assertEqual(b.fail['date'],'2020-12-31')
        self.assertEqual(len(b.months),11)
    def test_flat(self):
        b=trade_book(mode='Draw')
        self.assertTrue(b.run(fictitious()))
        self.assertEqual(b.paid,0)
        self.assertLess(abs(b.profit+b.fees),D('1e-30'))
        self.assertEqual(b.months[-1]['liquid'],b.cash)
        self.assertEqual(b.months[-1]['closures'],3)
    def test_all_cases(self):
        x=fictitious(True,True)
        for case in CASES:
            b=Book(case)
            self.assertTrue(b.run(x))
            self.assertEqual(len(b.months),PERIODS[case[0]][2])
            self.assertLess(abs(sum(m['change'] for m in b.months)-b.profit),D('1e-24'))
            self.assertEqual(sum(m['buys']+m['sales'] for m in b.months),len(b.orders))
            self.assertLess(abs(sum(m['fee'] for m in b.orders)-b.fees),D('1e-24'))
            self.assertLess(abs(sum(m['pnl'] for m in b.orders)-b.profit),D('1e-24'))
            for i,m in enumerate(b.months):
                prior=b.months[i-1] if i else None
                due_prior=prior['due'] if prior else ZERO
                paid_prior=prior['paid'] if prior else ZERO
                self.assertEqual(m['paid'],paid_prior+due_prior+(m['due'] if i==len(b.months)-1 else ZERO))
                self.assertLessEqual(m['due'],CAP)
                self.assertEqual(m['due'],cut(m['due']))
                self.assertGreaterEqual(m['cash'],ZERO)
                self.assertLess(abs(m['open_cost']+m['cash']+m['paid']-START-m['realized']),D('1e-24'))
            self.assertEqual(b.months[-1]['open_cost'],ZERO)
            if b.policy=='Cash':self.assertEqual(b.cash,START)
        self.assertEqual(len(CASES),252)
if __name__=='__main__':unittest.main()
