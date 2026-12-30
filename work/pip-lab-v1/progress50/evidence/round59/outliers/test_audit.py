"""No observation files. Synthetic values come only from the shared fiction fixture."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

HERE = Path(__file__).resolve().parent
example = run_path(str(HERE.parent/"fiction.py"))["example"]
valid = run_path(str(HERE/"audit.py"))["valid"]


class Pair(unittest.TestCase):
    def test_accepted_boundary_and_no_mutation(self):
        case = example()
        saved = deepcopy(case)
        self.assertIs(valid(case),True)
        self.assertEqual(case,saved)
        for side in ("buy","sale"):
            case["pair"][side]["impact_ppm"] = -10000
        self.assertIs(valid(case),True)

    def test_wrong_size_and_lot(self):
        for side,values in (("buy",(499999,500001,750000,500000.0,True)),
                            ("sale",(992,994,1000,993.0,True))):
            for value in values:
                c = example()
                c["pair"][side]["units_in"] = value
                with self.subTest(side=side,value=value):
                    self.assertIs(valid(c),False)

    def test_selected_index_and_type(self):
        for obj,key in (("pair","scan_i"),("market","selected"),("selected","i")):
            for value in (0,2,-1,True,1.0,None):
                c = example()
                target = c["market"]["rows"][1] if obj=="selected" else c[obj]
                target[key] = value
                self.assertIs(valid(c),False)
        c = example()
        c["market"]["selected"] = c["pair"]["scan_i"] = 0
        self.assertIs(valid(c),True)  # identity only, a separate vote check owns eligibility

    def test_distinct_legs_cannot_be_swapped_or_reused(self):
        for side,other in (("buy","sale"),("sale","buy")):
            c = example()
            c["pair"][side] = c["pair"][other]
            self.assertIs(valid(c),False)
        c = example()
        p = c["pair"]
        p["buy"],p["sale"] = p["sale"],p["buy"]
        self.assertIs(valid(c),False)

    def test_different_market_or_inconsistent_identity(self):
        for side in ("buy","sale","selected"):
            for field in ("pool","asset"):
                for value in (True,3,None,"1"):
                    c = example()
                    row = c["market"]["rows"][1] if side=="selected" else c["pair"][side]
                    row[field] = value
                    self.assertIs(valid(c),False)
        c = example()
        for row in (c["market"]["rows"][1],c["pair"]["buy"],c["pair"]["sale"]):
            row["pool"] = row["asset"]
        self.assertIs(valid(c),False)

    def test_strict_route_profile_and_bps(self):
        for side in ("buy","sale"):
            for key,value in (("bps",75),("bps",74.0),("bps",None),("route",False),
                              ("route",1),("impact_ppm",-10001),("impact_ppm",10001),
                              ("impact_ppm",True),("impact_ppm",1.0),("impact_ppm",None)):
                c = example()
                c["pair"][side][key] = value
                with self.subTest(side=side,key=key,value=value):
                    self.assertIs(valid(c),False)
        c = example()
        c["pair"]["profile"]="rehearsal75"
        self.assertIs(valid(c),False)

    def test_nonpositive_and_out_of_range_minimums(self):
        for value in (0,-1,None,True,2**64):
            c = example()
            c["pair"]["buy"]["minimum"] = c["pair"]["sale"]["units_in"] = value
            self.assertIs(valid(c),False)
            c = example()
            c["pair"]["sale"]["minimum"] = value
            self.assertIs(valid(c),False)
        c = example()
        c["pair"]["sale"]["minimum"] = 1
        self.assertIs(valid(c),True)

    def test_malformed_and_absent(self):
        for bad in (None,{},[],True,dict(example(),mode="other"),dict(example(),market=None)):
            self.assertIs(valid(bad),False)
        for key in example()["pair"]:
            c = example()
            del c["pair"][key]
            self.assertIs(valid(c),False)
        for side in ("buy","sale"):
            c = example()
            c["pair"][side] = None
            self.assertIs(valid(c),False)
            for field in example()["pair"][side]:
                c = example()
                del c["pair"][side][field]
                self.assertIs(valid(c),False)


if __name__ == "__main__":
    unittest.main()
