"""Offline fixtures. No archive needed."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import policy as p
import study

def quote(j, credit=618000,spot=620000):
    return p.Exit(j*60,spot,1,credit+5000,5000)

def timeline():
    return [quote(j) for j in range(16)]

class Boundary(unittest.TestCase):
    def test_budget(self):
        self.assertEqual(p.admission(104220000)["minimum_required"],926311)
        self.assertEqual(p.admission(105280000)["ticket_required"],1151664)
        self.assertEqual(p.admission(105280000)["stop_possible"]["target_165"],False)
    def test_ranking(self):
        slots={a:[set(range(x)) for x in sizes] for a,sizes in (
            ("A",[9,9,9,9,0]),("B",[6,6,5,6,5]),("C",[6,6,5,5,5]),
            ("D",[6,6,5,6,5]),("E",[7,7,7,7,7]),("F",[6,6,6,6,6]))}
        groups={x:x for x in slots}
        groups["F"]="E"
        self.assertEqual(study.leaders(slots,groups),(["E","B","D"],5))
    def test_delayed_loss(self):
        seq=timeline()
        seq[1]=quote(1,625000)
        seq[2]=quote(2,625001)
        seq[3]=quote(3,790000)
        seq[4]=quote(4,590000)
        trigger=p.follow(625000,seq,"strict","separate")
        self.assertEqual((trigger["signal"],trigger["due"],trigger["change"]),(2,4,-35000))
        self.assertEqual(p.follow(625000,seq,"strict","clock")["due"],15)
    def test_equal_stop_priority(self):
        seq=timeline()
        seq[1]=quote(1,626000,531250)
        for rule in ("clock","separate"):
            result=p.follow(625000,seq,"strict",rule)
            self.assertEqual((result["reason"],result["due"]),("stop",3))
    def test_gap(self):
        seq=timeline()
        seq[1]="absent"
        seq[2]=quote(2,700000)
        seq[4]="event_exception"
        self.assertEqual(p.follow(625000,seq,"strict","separate")["status"],"unresolved_check")
        self.assertEqual(p.follow(625000,seq,"observed","separate")["status"],"unresolved_sale")
        self.assertEqual(p.follow(625000,seq,"observed","clock")["status"],"sold")
    def test_deadline(self):
        seq=timeline()
        seq[14]=quote(14,750000)
        self.assertEqual(p.follow(625000,seq,"strict","separate")["reason"],"deadline")
        seq[13]=quote(13,630000)
        self.assertEqual(p.follow(625000,seq,"strict","separate")["due"],15)
    def test_ignored_intervening_gap(self):
        seq=timeline()
        seq[1]=quote(1,700000)
        seq[2]="absent"
        self.assertEqual(p.follow(625000,seq,"strict","separate")["status"],"sold")
    def test_no_sale_debit(self):
        seq=timeline()
        seq[15]="absent"
        one=p.fill_cost(True,105280000,True,"new")
        remaining=p.follow(one["paid"],seq,"strict","clock")
        self.assertEqual(remaining["status"],"sold")
        other=p.fill_cost(True,105280000,False,"new")
        unresolved=p.follow(other["paid"],seq,"strict","clock")
        account=p.ledger([{**one,**remaining},{**other,**unresolved},dict(status="no_entry")],-177)
        self.assertIsNone(account["terminal"])
        self.assertEqual(account["open_debit"],other["paid"])
        self.assertEqual(account["reserve"],one["reserved"]+other["reserved"])
        self.assertEqual(account["cash"],p.CASH-one["paid"]-other["paid"]+618000)

if __name__=="__main__":
    unittest.main()
