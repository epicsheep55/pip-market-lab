"""Synthetic tests only. No archive access."""
import unittest
from unittest.mock import patch
import study as s

class Demo:
    symbols = ("A","B","C","D")
    def __init__(self, changed=None):
        self.changed = changed or {}
        self.read = []
    def valid(self, name, first, end):
        self.bounds = first, end
        return True
    def get(self, name, hour):
        self.read.append(hour)
        return self.changed.get(hour,(100.,99.,100.))

class Tests(unittest.TestCase):
    def test_stress_boundary(self):
        for n in (632399,632400,632401):
            self.assertEqual(s.clears_stress(s.Q(n,s.STAKE)/s.Q(995,1000)**2), n>632400)
    def test_friction(self):
        for charges, expected in [("standard",-8678),("stress",-18585)]:
            self.assertEqual(s.proceeds(s.Q(1),s.Q(1),s.COSTS[charges])["net"],expected)
    def test_entry_stop(self):
        self.assertEqual(s.position(Demo({1:(100,85,99)}),"A",1,97,s.COSTS["standard"])["status"],"stop")
    def test_open_gap(self):
        info = s.position(Demo({2:(72,70,72)}),"A",1,97,s.COSTS["standard"])
        self.assertEqual((info["status"],info["sale"]), ("gap_stop","72"))
    def test_scheduled_sale_has_priority(self):
        self.assertEqual(s.position(Demo({97:(101,40,99)}),"A",1,97,s.COSTS["standard"])["sale"],"101")
    def test_no_forward_fill(self):
        for hour in [1,2,97]:
            tape = Demo({hour:None})
            info = s.position(tape,"A",1,97,s.COSTS["standard"])
            self.assertEqual(info["status"],"no_entry" if hour==1 else "missing_exit")
            self.assertNotIn("net",info)
            self.assertEqual(max(tape.read),hour)
    def test_halt(self):
        stats, rows = s.run_account(Demo({7:None}),[(0,{"laggard":"A"}),(120,{"laggard":"B"})],"laggard",s.COSTS["standard"])
        self.assertIsNone(stats["final"])
        self.assertEqual(stats["cash_left"],7376900)
        self.assertEqual(rows[1]["status"],"after_gap")
    def test_passive_gap(self):
        self.assertIsNone(s.passive(Demo({7:None}),"A",1,120,s.COSTS["stress"])["final"])
    def test_calendar(self):
        tape = Demo()
        with patch.object(s, "choose",return_value={"state":"signal"}):
            seq = list(s.schedule(tape,720,720+10*24))
        self.assertEqual([h for h,x in seq if x["state"]=="signal"],[720,840])
        self.assertEqual((min(tape.read),max(tape.read)),(23,839))
        self.assertEqual(tape.bounds,(143,840))
    def test_eligibility(self):
        data = {key:[100]*30 for key in "ABCD"}
        self.assertEqual(s.choose(data)["state"],"breadth")
        for a in "AB":
            data[a][0] += 1
        self.assertEqual(s.choose(data)["state"],"breadth")
        self.assertEqual(s.choose({a:data[a] for a in "ABC"})["state"],"thin")
    def test_selection(self):
        past = [100-k+0.2*(k%2) for k in range(29)]
        data = {"A":[96]+past,"B":[102]+past,"C":[102]+past,"D":[103]+past}
        result = s.choose(data)
        self.assertEqual((result["laggard"],result["peer"]),("A","B"))
        data["A"][0] = 99.99
        self.assertEqual(s.choose(data)["state"],"no_pair")
    def test_constant_prior_changes(self):
        data = {name:[101]+[100]*29 for name in "ABCD"}
        data["A"] = [96]+[100]*6+[94]*23
        self.assertEqual(s.choose(data)["state"],"no_pair")
if __name__ == "__main__":
    unittest.main()
