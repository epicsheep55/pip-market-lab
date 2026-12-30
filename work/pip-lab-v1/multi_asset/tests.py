"""Offline economic assertions using invented market movements."""
from pathlib import Path
import sys, unittest, math
sys.path.insert(0,str(Path(__file__).resolve().parent))
import engine as e
def month(prices):
    return [('2000-01-'+str(i+1).zfill(2),{'SPY':v,'QQQ':1}) for i,v in enumerate(prices)]
class Budget(unittest.TestCase):
    def test_one_fill_per_side(self):
        b=e.Balance('standard','retain')
        r=b.run_month(month([100]*5),{'SPY':1},True)
        gross=39999/1.0005
        self.assertAlmostEqual(b.cash,gross*.9995-1)
        self.assertEqual(r['buys'],1)
        self.assertEqual(r['closures'],1)
        self.assertAlmostEqual(r['fees'],-r['net'])
    def test_no_repeated_fees_on_mark(self):
        b=e.Balance('standard','retain')
        c=month([100]*5)
        a=b.run_month(c,{'SPY':1},False)
        d=b.run_month(c,{'SPY':1},False)
        f=b.run_month(c,{'SPY':1},True)
        self.assertAlmostEqual(a['closing'],f['closing'])
        self.assertAlmostEqual(d['fees'],0)
        self.assertAlmostEqual(d['net'],0)
        self.assertAlmostEqual(f['net'],0)
        self.assertEqual(f['closures'],1)
    def test_internal_cash(self):
        b=e.Balance('stress','retain')
        c=month([100,250,10,250,100])
        row=b.run_month(c,{},True)
        self.assertEqual(0,row['fees']+row['drawdown']+row['net'])
    def test_stop_losses_not_invented(self):
        b=e.Balance('lower','retain')
        row=b.run_month(month([100,10,100,100]),{'SPY':1},True)
        self.assertGreater(row['drawdown'],.9)
        self.assertLess(abs(row['net']),15)
    def test_signal_not_execution_profit(self):
        b=e.Balance('standard','retain')
        row=b.run_month(month([300]*4),{'SPY':1},True)
        self.assertLess(row['net'],0)
    def test_tplus3(self):
        b=e.Balance('standard','retain')
        b.run_month(month([100]*4),{'QQQ':1.},False)
        r=b.run_month(month([1,10,20,100]),{'SPY':1.},True)
        self.assertEqual(1,r['buys']);self.assertEqual(2,r['closures'])
        self.assertAlmostEqual(r['net'],-r['fees']+(39999/1.0005*.0005+1))
        self.assertLess(b.cash,40000.)
    def test_wealth_not_sum_of_teams(self):
        b=e.Balance('standard','retain')
        c=month([100]*4)
        with self.assertRaises(ValueError):b.run_month(c,{'SPY':.8,'QQQ':.5},True)
        with self.assertRaises(ValueError):b.run_month(c,{'SPY':-.5},True)
    def test_payout_in_cents(self):
        b=e.Balance('standard','pay')
        c=month([100,100,100,101])
        r=b.run_month(c,{'SPY':1.},False)
        self.assertEqual(r['paid'],math.floor(100*r['net'])/100)
        self.assertGreater(r['paid'],0)
        s=b.run_month(month([1,2,4,8]),{'SPY':1.},True)
        self.assertEqual(s['paid'],0)
        self.assertLess(s['net'],0)
        self.assertLess(b.cash,40000.)
    def test_only_surplus(self):
        b=e.Balance('stress','pay')
        r=b.run_month(month([100,210,300,120]),{'SPY':1},False)
        self.assertEqual(r['paid'],4000.)
        self.assertAlmostEqual(r['net'],r['closing']+4000-40000)
    def test_small_trades(self):
        b=e.Balance('standard','retain')
        r=b.run_month(month([100]*4),{'SPY':.00045},True)
        self.assertEqual(r['buys'],0)
        self.assertEqual(r['fees'],0)
    def test_residual(self):
        b=e.Balance('standard','retain')
        b.run_month(month([100]*6),{'SPY':.25,'QQQ':.5},False)
        self.assertAlmostEqual(b.cash,9983.)
        c=b.run_month(month([100]*4),{'SPY':.125,'QQQ':.5},False)
        self.assertEqual(c['closures'],0)
        self.assertEqual(c['sales'],1)
    def test_spent_twice(self):
        b=e.Balance('stress','retain')
        for _ in range(8):
            b.run_month(month([100.,99.,98.,80.]),{'SPY':.5,'QQQ':.5},False)
            self.assertGreaterEqual(b.cash,-1e-6)
    def test_missing(self):
        with self.assertRaises(ValueError):e.Balance('standard','retain').run_month(month([1]*3),{},True)
        with self.assertRaises(KeyError):e.Balance('lower','pay').run_month(month([1]*4),{'absent':1},False)
    def test_no_current_prices_in_target(self):
        days=[month([100.]*5)for i in range(139)]
        for i,c in enumerate(days):
            for k,(d,p) in enumerate(c):
                c[k]=(f'{2000+i:04}-01-01',dict.fromkeys('COST EEM EFA GLD GOOGL IEF IWM JNJ JPM KO NVDA QQQ SPY WMT XLB XLE XLF XLI XLK XLP XLU XLV XLY XOM'.split(),100.))
        original=e.signals(days)
        days[13][-1][1]['SPY']=120.
        after=e.signals(days)
        self.assertEqual({k:r[0]for k,r in original.items()},{k:r[0]for k,r in after.items()})
        self.assertNotEqual(original['index_trend'][1],after['index_trend'][1])
        for name,m in after.items():self.assertTrue(all(sum(s.values())<=1+1e-10 for s in m))
if __name__=='__main__':unittest.main()
