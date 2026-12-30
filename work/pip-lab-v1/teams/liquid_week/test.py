"""Invented prices only. No historical strategy outcomes are accessed."""
from pathlib import Path
import sys, unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from market import *
from engine import *
from stats import *
A=date(2024,1,1)
B=A+DAY
N=NAMES[0]
def example(overlap=False):
    low={n:3000-i*100 for i,n in enumerate(NAMES)}
    high={n:x+1 for n,x in low.items()}
    if overlap:high[NAMES[6]]=low[NAMES[5]]
    return Signal(low,high,{n:low[n]+high[n]for n in NAMES},
                  {n:Fraction(i+11,10)for i,n in enumerate(NAMES)})
def bar(o=100,low=96,c=102,v=1000000):
    return Bar(o*SCALE,max(o,105,c)*SCALE,low*SCALE,c*SCALE,v*SCALE)
def tape():
    return {n:{A+k*DAY:bar()for k in range(-31,10)}for n in NAMES}
def live(mode='liquid',ob=None,skip=''):
    return Book('later/20/'+mode,tape(),{n:DOLLAR for n in NAMES},{A:ob or example()},skipped=skip)
def review_once(b):
    b.today(A,True,False,True)
    return b
class Rules(unittest.TestCase):
    def test_positive(self):
        ob=example()
        self.assertEqual(choices(ob,'liquid')[2],NAMES[:6][:-4:-1])
        self.assertEqual(choices(ob,'all')[2],NAMES[:-4:-1])
        ob.ratio.update({n:Fraction(1)for n in NAMES})
        self.assertEqual(choices(ob,'liquid')[2],())
    def test_tie(self):
        ob=example()
        ob.ratio.update({n:Fraction(11,10)for n in NAMES})
        self.assertEqual(choices(ob,'all')[2],NAMES[:3])
    def test_ambiguous(self):
        ob=example(True)
        self.assertIsNone(choices(ob,'liquid')[2])
        self.assertIsNone(choices(ob,'matched')[2])
        self.assertIsNotNone(choices(ob,'mid')[2])
        self.assertIsNotNone(choices(ob,'all')[2])
        c,t=bounds(ob)
        self.assertEqual((c,len(t)),(2,2))
    def test_ambiguous_same(self):
        ob=example(True)
        ob.ratio.update({n:Fraction(2)for n in NAMES[:3]})
        self.assertEqual(bounds(ob),(2,[NAMES[:3]]))
    def test_no_future(self):
        a=tape()
        x=record(a,A)
        for day in [A-DAY,A,B]:
            a[N][day]=bar(9999,2,8888,98768)
            self.assertEqual(record(a,A),x)
        a[N][A-2*DAY]=bar(103,99,103)
        self.assertNotEqual(record(a,A),x)
    def test_middle(self):
        self.assertEqual(twice_median(list(range(1,29))),29)
        self.assertRaises(ValueError,twice_median,list(range(27)))
    def test_days(self):
        self.assertEqual(list(weekly(A,A+6*DAY)),[A])
        self.assertEqual(list(weekly(A,A+5*DAY)),[])
        self.assertEqual(list(weekly(B,A+13*DAY)),[A+7*DAY])
    def test_budget(self):
        debit,principal=entry(START,20)
        self.assertEqual(debit,DOLLAR*3100)
        self.assertEqual(principal,3093812375)
        self.assertEqual(entry(START+CENT,20)[0],debit)
        self.assertEqual(entry(START-1,20)[0],debit-CENT)
        q=Lot(A,N,100,debit,principal)
        self.assertEqual(sale(q,20,100),(principal,principal*9980//10000))
    def test_cap(self):
        v=bar(100,100,100,10000)
        m={N:5*DOLLAR}
        self.assertEqual(approved(5*DOLLAR,N,v,m),'')
        self.assertEqual(approved(5*DOLLAR-1,N,v,m),'minimum')
        self.assertEqual(approved(10000*DOLLAR,N,v,m),'')
        self.assertEqual(approved(10000*DOLLAR,N,v,m,1),'volume')
    def test_denied(self):
        b=live()
        b.prices['ETC'][A-2*DAY]=bar(v=1)
        review_once(b)
        self.assertEqual(len(b.lots),2)
        self.assertEqual(b.denied[0].reason,'volume')
    def test_sale_denied(self):
        b=review_once(live())
        b.prices['ETC'][B-2*DAY]=bar(v=2)
        self.assertRaises(Blocked,b.today,B,False,True,False)
        self.assertIn('ETC',b.lots)
    def test_combined(self):
        b=live()
        b.prices['ETC'][A-2*DAY]=bar(v=4000)
        b.prices['ETC'][A]=bar(low=80)
        self.assertRaises(Blocked,review_once,b)
    def test_rotation(self):
        b=review_once(live())
        before=b.funds
        self.assertEqual(len(b.lots),3)
        b.reviews[B]=example()
        b.today(B,True,False,False)
        self.assertFalse(b.sales)
        self.assertEqual(b.funds,before)
    def test_skip(self):
        b=review_once(live(skip='2024-01-01 ETC'))
        self.assertNotIn('ETC',b.lots)
        self.assertEqual(len(b.lots),2)
        b.reviews[B]=example()
        b.today(B,True,False,False)
        self.assertIn('ETC',b.lots)
    def test_gap_no_rebuy(self):
        b=review_once(live())
        b.reviews[B]=example()
        b.prices['ETC'][B]=bar(70,50,91)
        b.today(B,True,False,False)
        self.assertNotIn('ETC',b.lots)
        self.assertEqual(b.sales[0].reason,'gap')
        self.assertEqual(b.sales[0].gross,b.sales[0].principal*7//10)
    def test_intraday(self):
        for mode in ('low','liquid'):
            b=live(mode)
            b.prices['ETC'][A]=bar(low=75)
            review_once(b)
            self.assertNotIn('ETC',b.lots)
            t=b.sales[0]
            self.assertEqual(t.reason,'stop')
            self.assertEqual(t.gross,t.principal*(75 if mode=='low'else 85)//100)
    def test_equality(self):
        b=live()
        b.prices['ETC'][A]=bar(low=85)
        review_once(b)
        self.assertEqual(b.sales[0].reason,'stop')
    def test_hold(self):
        b=live('hold')
        b.prices['BTC'][A]=bar(low=1)
        review_once(b)
        self.assertEqual(set(b.lots),{'BTC','ETH','BNB'})
        b.today(B,False,True,False)
        self.assertEqual(len(b.sales),3)
        self.assertFalse(b.lots)
        self.assertTrue(all(t.reason=='final'for t in b.sales))
    def test_distribution(self):
        self.assertEqual(distribution(START,0),0)
        self.assertEqual(distribution(START*2,0),TARGET)
        self.assertEqual(distribution(START+CENT+7,0),CENT)
        self.assertEqual(distribution(CENT,2*START),CENT)
        self.assertEqual(distribution(START-CENT,0),0)
    def test_draw(self):
        seen=draw([(A,START//2),(B,START*2),(B+DAY,START)])
        self.assertEqual((seen['dollar'],seen['pct_n'],seen['pct_d']),(START,1,2))
    def test_ledger(self):
        b=review_once(live())
        b.today(B,False,True,False)
        rows=month_rows(b)
        self.assertEqual(rows[0]['net'],b.funds-START)
        self.assertEqual(rows[0]['marked_net'],b.funds-START)
        self.assertEqual(rows[0]['cost'],sum(q.cost for q in b.sales))
    def test_decimal(self):
        for v in ('-1','12.345678922',' 2','0','nan','-0.00000001','1e6'):
            self.assertRaises(ValueError,fixed,v)
        self.assertEqual(fixed('123.00000001'),123*SCALE+1)
if __name__=='__main__':unittest.main(verbosity=2)
