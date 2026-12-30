import unittest
from model import D, GOAL, cross, outbound, required, sensitivity, period, delta, payouts

class Test(unittest.TestCase):
    def test_units(self):
        self.assertEqual(cross("1.1","4.4"),D(4))
        self.assertEqual(outbound(GOAL,D(4),"none"),D(16000))
        self.assertEqual(outbound(GOAL,D(4),"example"),D("15900.10"))

    def test_fail_closed(self):
        self.assertIsNone(cross("N/A","1"))
        self.assertIsNone(cross("1",""))
        for a in ("0","-1","NaN","Infinity"):
            with self.assertRaises(AssertionError):
                cross("1",a)
        self.assertIsNone(outbound(GOAL,None,"none"))
        self.assertEqual(outbound(D(0),None,"example"),0)
        self.assertEqual(outbound(D(2),D(4),"example"),0)
        self.assertIsNone(delta(None,D(4)))
        self.assertIsNone(delta(D(3),None))

    def test_inverse(self):
        for rate in map(D,("3.17","2.1","3.99321","4")):
            for fee in ("none","example","high"):
                goal=D("14753.21")
                a=required(goal,rate,fee)
                self.assertGreaterEqual(outbound(a,rate,fee),goal)
                self.assertLess(outbound(a-D(".01"),rate,fee),goal)
        sensitivity_rows=list(sensitivity())
        self.assertEqual(len(sensitivity_rows),15)
        self.assertEqual([r["gross_usd_needed"] for r in sensitivity_rows if r["scenario"]=="none" and r["change_in_ils_per_usd_pct"]==-20],[D(5000)])

    def test_payment_timing(self):
        calendar={"2016-01":["1","2","3","4","5"]}
        row=dict(month="2016-01",paid="4000",opening="160000",closing="156000",pay_date="4",eligible="1")
        from model import END
        x,y=payouts(("245","fixed_ai","standard","2016-01","delayed"),[row],calendar,["0","5"],{"0":D(4),"4":D(3),"5":None,END:D(5)},D(16000))
        self.assertEqual((x[0]["ils_nominal_subtotal"],x[0]["ils_goal_count"]),(12000,0))
        self.assertEqual((x[3]["priced"],x[3]["missing"]),(0,1))
        self.assertIsNone(x[3]["lifetime_ils_gain_incl_paid"])
        self.assertIsNone(y[3]["net_ils"])
        self.assertEqual(x[0]["using_end_instead_of_dated_nominal_error_ils"],8000)

    def test_missing_and_sign(self):
        rows=[dict(month="m",usd_change=D(100),usd_start=D(40000),usd_end=D(40100),ils_start=D(120000),ils_end=D(110000),ils_change=D(-10000),ils_met=0),
              dict(month="n",usd_change=D(0),usd_start=D(40100),usd_end=D(40100),ils_start=D(110000),ils_end=None,ils_change=None,ils_met=None)]
        r=period(rows,0,2)
        self.assertEqual((r["priced_changes"],r["usd_up_ils_down"],r["ils_gain"]),(1,1,None))

if __name__=="__main__":
    unittest.main()
