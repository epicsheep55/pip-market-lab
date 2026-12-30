"""Independent recount from the anonymous window. No market or wallet access."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from progress import report, verify


def groups(rows):
    market = [r for r in rows if r["asset"] != r["pool"] and
              all(r[k] is True for k in ("dex","covered","confirmed","source","same_mint","same_pool"))
              and 0 <= r["at"] - r["migration_at"] <= 90]
    preliminary = [r for r in market if r["migration"] and r["rug"]]
    usable = [r for r in preliminary if r["quote"] and not r["exit_skipped"]
              and r["amount"] == r["principal"] and r["back"] is not None]
    return [rows,market,preliminary,usable,[r for r in usable if r["macro"] and not r["veto"]]]


class IndependentProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT.parents[1] / "steps" / "window" / "Rows.json"
        cls.rows = json.loads(path.read_text(encoding="utf-8-sig"))
        cls.base = deepcopy(report())

    def tearDown(self):
        self.assertEqual(report(), self.base)

    def reject(self, path, value):
        altered = deepcopy(self.base)
        target = altered
        for key in path[:-1]:
            target = target[key]
        if isinstance(target,list) or path[-1] in target:
            old = target[path[-1]]
            self.assertNotEqual((type(old),old), (type(value),value))
        target[path[-1]] = value
        with self.subTest(path=path, replacement=repr(value)), self.assertRaises(ValueError):
            verify(altered)

    def test_independent_recount(self):
        self.assertEqual([r["i"] for r in self.rows], list(range(179)))
        self.assertEqual(self.base["stages"], ["all","market","preliminary","usable","qualifies"])
        for key, data, expected in (("all",self.rows,[179,144,37,1,0]),
                                    ("exact50",[r for r in self.rows if r["principal"]==500000],[105,82,18,1,0])):
            stages = groups(data)
            totals = [len(rows) for rows in stages]
            pools = [len({(r["asset"],r["pool"]) for r in rows}) for rows in stages]
            repeats = [len(rows) - len({(r["asset"],r["pool"],r["principal"]) for r in rows}) for rows in stages]
            self.assertEqual(totals,expected)
            self.assertEqual(self.base[key],totals)
            self.assertEqual(self.base["pools"][key],pools)
            self.assertEqual(self.base["repeats"][key],repeats)
            self.assertEqual([c[key] for c in self.base["checks"]],totals)
            self.assertEqual([c["id"] for c in self.base["checks"]],self.base["stages"])
        self.assertIn("size",self.base["repeat_scope"].lower())
        self.assertEqual(self.base["all"][0] - self.base["pools"]["all"][0],136)
        self.assertEqual(self.base["repeats"]["all"][0],124)

    def test_original_fee_not_cleared(self):
        [row] = [r for r in self.rows if r["quote"]]
        self.assertEqual(row["i"],132)
        self.assertTrue(row["veto"])
        self.assertFalse(row["macro"])
        self.assertEqual(row["macro_reason"],"cost")
        before = row["principal"]
        back = row["back"]
        zero_floor = before*95//100
        self.assertEqual(row["threshold"],zero_floor + 2*row["fee"])
        self.assertEqual(row["ceiling"],(back-zero_floor)//2)
        self.assertLess(zero_floor,back)
        self.assertLess(back,before)
        self.assertLess(back,row["threshold"])
        self.assertEqual(self.base["fee_test"], dict(unit="microdollars", principal=before, minimum=back,
                         fee_per_side=row["fee"], required=row["threshold"],
                         zero_fee_required=zero_floor, zero_fee_gain=back-before))

    def test_no_official_credit(self):
        self.assertIs(verify(json.loads(json.dumps(self.base))),True)
        self.assertEqual(self.base["market"],{"done":1,"total":4})
        self.assertEqual(self.base["paper"],{"done":0,"total":100})
        self.assertEqual(self.base["approved_markets"],0)
        self.assertIs(self.base["live_authority"],False)
        self.assertIs(self.base["diagnostic_only"],True)
        self.assertIn("Four profitable historical daily cases",self.base["paper_example"])
        for args,kwargs in [((self.rows,),{}), ((),{"paper":0}), ((),{"approved_markets":1})]:
            with self.assertRaises((TypeError,ValueError)):
                report(*args,**kwargs)

    def test_aliases_and_replays(self):
        for path,value in [
            (("market","done"),True),(("market","done"),2),(("market","total"),3),
            (("paper","done"),1),(("paper","done"),4),(("paper","done"),0.0),
            (("paper","total"),0),(("approved_markets",),False),(("approved_markets",),1),
            (("live_authority",),True),(("diagnostic_only",),False),
            (("paper_example",),"One profitable historical daily case counts toward the 100."),
            (("paper_example",),"Five profitable historical daily cases add zero new paper trades."),
            (("percent",),25),(("market","percent"),25),(("paper","percent"),0),
            (("profitable_replays",),4),(("chance_of_profit",),0.25),(("verified_trades",),1),
            (("repeat_scope",),"Repeat means a repeated pool regardless of size."),
            (("repeats","all",0),136),(("repeats","exact50",0),74),
            (("pools","all",0),55),(("pools","exact50",0),105),
            (("checks",3,"all"),0),(("checks",4,"exact50"),1),
            (("checks",3,"id"),"approved"),(("checks",1,"percent"),80),
            (("stages",3),"approved"),(("exact50",3),True),(("all",4),False)]:
            self.reject(path,value)
        for key in tuple(self.base):
            changed = deepcopy(self.base)
            del changed[key]
            with self.subTest(removed=key), self.assertRaises(ValueError):
                verify(changed)

    def test_fee_and_count_changes(self):
        for key,value in dict(unit="dollars",principal=750000,minimum=482296,fee_per_side=0,
                              required=475000,zero_fee_required=500000,zero_fee_gain=7295).items():
            self.reject(("fee_test",key),value)
        for scope in ("all","exact50"):
            for i,n in enumerate(self.base[scope]):
                self.reject((scope,i),n+1)
                self.reject(("checks",i,scope),n+1)
        # A consistent but forged aggregate must fail even if both displays agree.
        changed = deepcopy(self.base)
        changed["checks"][4]["all"] = changed["all"][4] = 1
        changed["checks"][4]["exact50"] = changed["exact50"][4] = 1
        changed["approved_markets"] = 1
        changed["market"]["done"] = 2
        with self.assertRaises(ValueError):
            verify(changed)


if __name__ == "__main__":
    unittest.main()
