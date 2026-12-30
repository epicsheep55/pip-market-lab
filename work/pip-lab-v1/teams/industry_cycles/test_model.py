import unittest
from math import isclose
from model import (EQUAL, INITIAL, ZERO, allocate, choose, january, month, parse_months,
                   payment_stats, simulate, stats, COLUMNS)

class Tests(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(month(0),"192607")
        self.assertEqual(month(18),"192801")
        self.assertEqual(month(january(1996)+359),"202512")
        self.assertEqual(month(january(2016)+129),"202610")
    def test_input(self):
        def table(second="192608",val="1"):
            return ("202610 CRSP\nAverage Value Weighted Returns -- Monthly\n,"
                + ",".join(COLUMNS)+"\n192607"+",1"*12+"\n"+second+(",1"*11)+","+val+"\n\n").encode()
        rows, vintage = parse_months(table())
        self.assertEqual(vintage,"202610")
        self.assertEqual(len(rows),2)
        for val in ("","-99.99","-999","nan","-100","inf"):
            self.assertRaises(ValueError,parse_months,table(val=val))
        for second in ("192607","192609"):
            self.assertRaises(ValueError,parse_months,table(second))
    def test_delay_and_order(self):
        rows = [ZERO]*20
        rows[0] = (.03,.02,.01,.04)+ZERO[4:]
        w = choose(rows,13)
        self.assertEqual(w,(4/36,4/36,0.,4/36)+ZERO[4:])
        rows[12:] = [(-.8,)*12]*8
        self.assertEqual(w,choose(rows,13))
        self.assertEqual(choose(rows,14),ZERO)
        rows[11] = (.1,)*12
        self.assertEqual(choose(rows,13), (1/3,1/3,0.,1/3)+ZERO[4:])
    def test_no_future_leakage(self):
        rows = [ZERO]*20
        rows[11] = (.1,)*12
        self.assertEqual(choose(rows,13),(1/3,)*3+ZERO[3:])
        self.assertEqual(choose(rows,13,1),(11/36,0.,11/36,11/36)+ZERO[4:])
        self.assertRaises(ValueError,choose,rows,12)
    def test_downside(self):
        rows = [ZERO]*20
        rows[0] = (1.,.03,.03,.03)+ZERO[4:]
        rows[1] = (-.40,)+ZERO[1:]
        self.assertEqual(choose(rows,13), (0.,)+(4/36,)*3 + ZERO[4:])
    def test_roundtrip(self):
        for c in (0,.002,.005):
            rows = [ZERO]*18
            s = simulate(rows,13,2,"equal",c)
            expect = INITIAL*(1-c)/(1+c)
            self.assertAlmostEqual(s.wealth[-1],expect)
            self.assertAlmostEqual(stats(s)["model_costs"],INITIAL-expect)
            self.assertEqual(stats(s)["full_sales"],12)
            s = simulate([(.5,)*12]*18,13,1,"hold",c)
            self.assertAlmostEqual(s.wealth[-1],1.5*expect)
            self.assertAlmostEqual(stats(s)["model_costs"],2.5*c*INITIAL/(1+c))
    def test_sales_and_cash(self):
        c=.005
        pos,cash,bought = allocate((100.,)+ZERO[1:],100.,(0.,.5)+ZERO[2:],c)
        self.assertAlmostEqual(cash,pos[1])
        self.assertAlmostEqual(cash + bought*(1+c)/(1-c),100.)
        self.assertAlmostEqual(sum(pos),bought)
        self.assertEqual(allocate(pos,100.,ZERO,c),(ZERO,100.,0.))
    def test_trigger_and_misses(self):
        rows=[ZERO]*400
        rows[24]=(1.25,)*12
        s=simulate(rows,13,360,"hold",0,spending="signal")
        self.assertEqual(s.first_signal,12)
        self.assertEqual(s.payouts[:12],[0.]*12)
        self.assertEqual(s.payouts[12:24],[4000.]*12)
        self.assertFalse(any(s.payouts[24:]))
        self.assertAlmostEqual(s.wealth[-1],42000.)
        m=payment_stats(s,12)
        self.assertEqual((m["immediate"],m["longest"]),(12,12))
        self.assertFalse(m["retained"])
        self.assertTrue(m["covered_12"])
        self.assertFalse(m["covered_60"])
        self.assertAlmostEqual(m["total_gain"],50000.)
    def test_fixed_clock(self):
        rows=[ZERO]*400
        rows[14]=(20.,)*12
        s=simulate(rows,13,360,"hold",.002,spending="fixed")
        self.assertEqual(s.payouts[:240],[0.]*240)
        self.assertEqual(s.payouts[240:],[4000.]*120)
        m=payment_stats(s,240)
        self.assertAlmostEqual(m["reference"]-m["terminal"],480000.)
        self.assertFalse(m["retained"])
        self.assertTrue(m["retained_40k"])
        b=simulate(rows,13,360,"hold",.002,spending="inflation")
        self.assertAlmostEqual(b.payouts[240],4000.*1.03**20)
        self.assertLess(payment_stats(b,240,True)["immediate"],120)
    def test_no_lookback_for_payments(self):
        rows=[ZERO]*400
        rows[253]=(20.,)*12
        s=simulate(rows,13,360,"hold",0,spending="fixed")
        self.assertEqual(s.payouts[240],0.)
        self.assertEqual(s.payouts[241],4000.)
    def test_peak(self):
        rows=[ZERO]*16
        rows[13]=(.5,)*12
        rows[14]=(-.25,)*12
        s=simulate(rows,13,3,"hold",0)
        self.assertAlmostEqual(stats(s)["max_drawdown"],-.25)
        b=simulate(rows,13,3,"hold",0,erased=0)
        self.assertAlmostEqual(b.wealth[3],30000.)
    def test_flat_cash(self):
        rows=[ZERO]*373
        s=simulate(rows,13,360,"adaptive",.005,[ZERO]*373,spending="signal")
        self.assertEqual(s.wealth,[INITIAL]*361)
        self.assertEqual(payment_stats(s,None)["eligible"],0)
        self.assertEqual(stats(s)["full_sales"],0)

if __name__=="__main__":
    unittest.main()
