"""Synthetic tests. Requires no market files, wallet or network."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import calendar_lab as c
from calendar_lab import n

lo = n.stamp("2025-01-01")
hi = n.stamp("2025-02-01")


def bar(price):
    return (price, price, price, price, 600.)


def basic():
    q = dict.fromkeys(range(lo-56*n.D-n.S,hi,n.S),bar(100.))
    q[lo-56*n.D-n.S] = bar(90.)
    q[lo-7*n.D-n.S] = bar(101.)
    return q


class CalendarTest(unittest.TestCase):
    def test_only_closed_bars(self):
        q = basic()
        q = {t:v for t,v in q.items() if t < lo}
        self.assertTrue(c.signal(q,lo)["calendar"])
        q[lo] = bar(10.)
        q[lo+n.S] = bar(200.)
        self.assertTrue(c.signal(q,lo)["calendar"])

    def test_equal_prices_and_turnover(self):
        for offset in (56,7):
            q = basic()
            q[lo-offset*n.D-n.S] = bar(100.)
            signal = c.signal(q,lo)
            self.assertFalse(signal["calendar"])
            self.assertTrue(signal["blind"])
        q = basic()
        q[lo-n.S] = (*bar(100.)[:4],499.99)
        self.assertFalse(c.signal(q,lo)["blind"])
        self.assertFalse(c.signal(q,lo)["calendar"])

    def test_month_clock_and_gap(self):
        q = basic()
        roster,cover = c.roster(q,lo,hi)
        self.assertEqual([x["signal"] for x in roster],[lo])
        self.assertTrue(cover["valid"])
        self.assertEqual(c.roster(q,lo,lo+c.HORIZON)[0],[])
        del q[lo+n.D]
        roster,cover = c.roster(q,lo,hi)
        self.assertFalse(cover["valid"])
        self.assertEqual(roster,[])

    def test_isolated_horizon_and_delay(self):
        q = basic()
        q[lo] = bar(1.)
        self.assertEqual(n.T,72*n.H)
        native = n.path(q,[lo],lo,hi,n.CASES["primary"])
        custom = c.path14(q,[lo],lo,hi,n.CASES["primary"])
        for r,days in [(native,3),(custom,14)]:
            t = r["trades"][0]
            self.assertEqual(t["entry"],100.)
            self.assertEqual(t["buy"],lo+n.S)
            self.assertEqual(t["sell"],lo+n.S+days*n.D)
            self.assertEqual(t["reason"],"time")

    def test_stop_priority_and_target(self):
        q = basic()
        for price,expected,why in [((100.,120.,80.,100.,1000.),80.,"stop"),
                                    ((100.,121.,95.,116.,600.),116.,"target"),
                                    ((100.,123.,95.,120.,500.),118.,"target")]:
            q[lo+10*n.D] = price
            end,value,reason = c.exit14(q,lo+n.S)
            self.assertEqual(end,lo+10*n.D+n.S)
            self.assertEqual(reason,why)
            self.assertEqual(value,expected)

    def test_cost_and_reserves(self):
        q = basic()
        for key,fr in n.CASES.items():
            result = c.path14(q,[lo],lo,hi,fr)
            self.assertEqual(result["n"],int(key!="reserve"))
            c.audit(q,lo,hi,result,fr)
            if result["n"]:
                trade = result["trades"][0]
                self.assertEqual(trade["cash_in"],710000)
                self.assertAlmostEqual(result["fees"],.01)
                self.assertLess(result["net"],0)

    def test_matched_count(self):
        q = basic()
        dates = [dict(signal=lo,blind=True,calendar=True),
                 dict(signal=lo+15*n.D,blind=True,calendar=False)]
        first = c.path14(q,[lo],lo,hi,n.CASES["primary"])
        q[lo+20*n.D] = bar(112.) # no trigger
        q[lo+29*n.D] = bar(110.)
        ref = c.matched(q,dates,lo,hi,first)
        self.assertEqual(ref["total"],2)
        self.assertEqual(ref["upper_inclusive"],1)
        self.assertEqual(ref["blocked"],0)
        self.assertEqual(ref["below_zero"],1)


if __name__ == "__main__":
    unittest.main()

