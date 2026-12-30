from sale_level import *
from unittest import TestCase,main
from fractions import Fraction as Q

class Levels(TestCase):
    def test_boundary(self):
        for scale in ('1','0.01','0.00000001','100','0.125'):
            t=Q(scale);a=499*t
            for bid in [499*t,500*t,501*t]:
                x=checkprice(a,bid,t)
                self.assertEqual(x['flat_or_better'],exact(500*t))
                self.assertEqual(x['positive'],exact(501*t))
                self.assertEqual(x['margin_ticks'],int(bid/t)-500)
                self.assertEqual(x['net_sign'],{499:'negative',500:'flat',501:'positive'}[int(bid/t)])
    def test_unknown(self):
        for ask,bid,t,why in [(1,2,None,'no_confirmed_tick'),(1,2,.03,'ask_off_grid'),
                        (1,1.01,.1,'later_off_grid'),(1,None,.1,'missing_bid')]:
            y=checkprice(ask,bid,t)
            self.assertEqual(y['issue'],why);self.assertIsNone(y['margin_ticks'])
            if bid is None:self.assertIsNone(y['example_cents'])
    def test_bad(self):
        for n in [True,False,[],{},0,-1,float('nan'),float('inf')]:
            with self.assertRaises((ValueError,OverflowError)):checkprice(n,1,.01)
    def test_tiny(self):
        self.assertEqual(cash_label(Q(1,1000000)),'<0.0001¢ gain')
        self.assertEqual(cash_label(Q(-1,1000000)),'<0.0001¢ loss')
        self.assertEqual(cash_label(Q(0)),'0¢')
    def test_actual(self):
        for a,b,t,d,e,k in [(182.2,183.5,.1,'182.6',9,'+0.4199¢'),(4.493,4.499,.001,'4.503',-4,'−0.0547¢')]:
            out=checkprice(a,b,t)
            self.assertEqual(out['flat_or_better'],d);self.assertEqual(out['positive'],d)
            self.assertEqual(out['margin_ticks'],e);self.assertEqual(out['example_label'],k)
    def test_grid(self):
        for n in range(1,2501):
            for step in (Q(1,10**8),Q(1,100),Q(1),Q(125,1000)):
                ask=n*step
                result=checkprice(ask,ask,step)
                flat=Q(result['flat_or_better']);win=Q(result['positive'])
                self.assertEqual(flat%step,0)
                self.assertEqual(win%step,0)
                self.assertGreaterEqual(499*flat,500*ask)
                self.assertLess(499*(flat-step),500*ask)
                self.assertGreater(499*win,500*ask)
                self.assertLessEqual(499*(win-step),500*ask)
if __name__=='__main__':main()
