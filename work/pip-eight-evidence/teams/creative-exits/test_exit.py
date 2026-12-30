import json
import unittest
from decimal import Decimal as D

import exit_replay as er


class ExitChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = er.paths()
        cls.out = er.compile_results(cls.rows)
        cls.scenarios = cls.out["scenarios"]

    def test_exact_sources_and_output(self):
        self.assertEqual([len(r["bars"]) for r in self.rows], [12,12,12])
        self.assertTrue(all(all(r["bars"]) for r in self.rows))
        self.assertEqual(len({r["pair"] for r in self.rows}), 2)
        self.assertEqual(json.loads((er.HERE/"results.json").read_bytes()),
                         json.loads(json.dumps(self.out, default=float)))

    def test_stop_blocks_both_fee_levels(self):
        for suffix in (21000,50000):
            run = self.scenarios[f"both_new_{suffix}"]
            for r in run["independent"]:
                self.assertTrue(r["costs"]["opening_stop"])
                self.assertEqual(r["early"]["minutes"], 0)
                self.assertEqual(r["timing_delta"], 0)
            for seq in run["one_position"].values():
                self.assertEqual((seq["net"],seq["modeled_sales"]), (0,0))
        row = self.scenarios["both_new_50000"]["independent"][0]["costs"]
        self.assertEqual(row["token_locked"] + row["wrap_locked"], D(".09327265425"))
        self.assertEqual(row["opening_room"], D("-.0105510811125"))

    def test_no_oracle_profit_and_frictionless_bound(self):
        for s in self.scenarios.values():
            for event in s["independent"]:
                self.assertLess(event["oracle"]["net"], 0)
                for arm in ("baseline", "early"):
                    self.assertLessEqual(event[arm]["net"], event["oracle"]["net"])
                    self.assertLess(event[arm]["net_extra_1pct"], event[arm]["net"])
            self.assertLess(s["overlap_sums"]["oracle"]["frictionless"], er.MATERIAL)

    def test_no_overlapping_entry_or_repeat_wrap_deposit(self):
        c = self.scenarios["both_existing_50000"]
        self.assertEqual([r["early"]["minutes"] for r in c["independent"]], [20,10,10])
        base, early = (c["one_position"][k] for k in ("baseline", "early"))
        self.assertEqual([r["status"] for r in base["events"]], ["proxy","overlap","overlap"])
        self.assertEqual([r["status"] for r in early["events"]], ["proxy","overlap","proxy"])
        self.assertLess(early["net"], base["net"])
        self.assertTrue(all(row["timing_delta"] > 0 for row in c["independent"]))
        exits = self.scenarios["wrap_new_50000"]["one_position"]["early"]["events"]
        self.assertGreater(exits[0]["costs"]["wrap_locked"], 0)
        self.assertEqual(exits[2]["costs"]["wrap_locked"], 0)

    def test_required_missing_price_unresolved(self):
        r = dict(self.rows[1], bars=list(self.rows[1]["bars"]))
        q = er.costs(r,50000,False,False)
        r["bars"][2] = None
        self.assertIsNone(er.replay(r,q,True))
        self.assertIsNone(er.replay(r,q,False))
        self.assertIsNone(er.oracle(r,q))
        self.assertIsNone(er.sequence([r],50000,(False,False),True)["net"])

    def test_sale_uses_only_next_open_and_prior_stop_has_priority(self):
        r = dict(self.rows[1], bars=list(self.rows[1]["bars"]))
        q = er.costs(r,50000,False,False)
        reference = er.replay(r,q,True)
        r["bars"][2] = (r["bars"][2][0],D(10),D("0.0000001"),D(1))
        r["bars"][3] = None
        self.assertEqual(er.replay(r,q,True),reference)
        a,b,_,c = r["bars"][1]
        r["bars"][1] = (a,b,D("0.0000001"),c)
        self.assertEqual(er.replay(r,q,True)["reason"], "stop_bar_low")

    def test_last_close_and_reset(self):
        flat = (D(1),)*4
        down = (D(1),D(1),D(".99"),D(".99"))
        r = dict(self.rows[0], bars=[down,flat,down]+[flat]*7+[down,down])
        q = er.costs(r,50000,False,False)
        res = er.replay(r,q,True)
        self.assertEqual((res["reason"], res["minutes"], res["price_move"]), ("timeout",60,D("-.01")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
