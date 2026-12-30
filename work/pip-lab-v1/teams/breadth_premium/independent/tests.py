"""Synthetic chronology and ledger checks for the second reader."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import Book, DAY, D, Bar
from replay import options, run, schedule, credits, admitted, USD


class Replay(unittest.TestCase):
    def setUp(self):
        self.tape = Book()
        self.monday = schedule("later")[0]
        self.empty = {d: {"wide": []} for d in schedule("later")}
        self.empty[self.monday]["wide"] = ["A"]
        for name in "ABCDEFG":
            for offset in range(-30,7):
                price = D("10") if offset != -2 else D(20+ord(name))
                self.tape.add(name,self.monday+offset*DAY,Bar(price,price,price,price,D("300000")))

    def simulate(self):
        return run(self.tape,"later",20,"fixed","wide",self.empty)

    def test_chronology(self):
        expected = options(self.tape,self.monday)
        self.assertEqual(expected["wide"], ["G","F","E"])
        self.assertEqual(expected["narrow"], ["F","E","D"])
        for d in range(-1,7):
            del self.tape.days["G"][self.monday+d*DAY]
        self.assertEqual(expected,options(self.tape,self.monday))
        del self.tape.days["G"][self.monday-3*DAY]
        self.assertNotIn("G",options(self.tape,self.monday)["roster"])

    def test_deny_missing_open(self):
        del self.tape.openings["A",self.monday]
        case,sales,_,_ = self.simulate()
        self.assertEqual((case["denied"],case["net"],len(sales)),(1,0,0))

    def test_mark_unavailable(self):
        del self.tape.closings["A",self.monday+DAY]
        case,sales,_,notes = self.simulate()
        self.assertEqual((case["dd_ppm"],len(sales),notes["lost_marks"]),(None,1,1))

    def test_missing_sale(self):
        del self.tape.closings["A",self.monday+6*DAY]
        case,sales,_,notes = self.simulate()
        self.assertEqual((case["cash"],case["net"],case["unpriced"],len(sales),notes["open_at_stop"]),
                         (None,None,1,0,["A"]))

    def test_later_gap_does_not_cancel_purchase(self):
        del self.tape.days["A"][self.monday]
        case,sales,_,_ = self.simulate()
        self.assertEqual((case["denied"],len(sales)),(0,1))
        self.assertLess(case["net"],0)
        self.assertEqual(case["net"],-case["costs"])

    def test_unknown_sale_limit(self):
        del self.tape.days["A"][self.monday+4*DAY]
        case,sales,_,notes = self.simulate()
        self.assertEqual((case["cash"],len(sales),notes["gaps"][0][-1]),(None,0,"missing_capacity"))

    def test_sizing(self):
        self.assertEqual(credits(30,D("2"),D("3"),20),(45,44))
        self.assertEqual(admitted(self.tape,"A",self.monday,5*USD),"")
        self.assertEqual(admitted(self.tape,"A",self.monday,5*USD-1),"size")
        self.assertEqual(admitted(self.tape,"A",self.monday,1000000000000),"capacity")


if __name__ == "__main__":
    unittest.main()
