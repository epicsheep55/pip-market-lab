import json
import unittest
from unittest.mock import patch

import diagnose as d
import council_check as c


class Ballots(unittest.TestCase):
    def test_council_credit_removal_keeps_13_required(self):
        a = c.review(dict(votes="Y"*12 + "YNN", signal12="1", signal15="1"))
        b = c.review(dict(votes="Y"*12 + "NNN", signal12="1", signal15="0"))
        stats = c.measure([a, b])
        self.assertEqual(stats["pass12"], 2)
        self.assertEqual(stats["pass15"], 1)
        self.assertEqual(stats["extra"][13]["lost_if_credit_withheld_at_13"], 1)
        self.assertEqual(stats["extra"][14]["lost_if_credit_withheld_at_13"], 0)
        with self.assertRaises(ValueError):
            c.review(dict(votes="N" + "Y"*14, signal12="0", signal15="1"))

    def test_phi(self):
        def pair(mask):
            return d.pair([d.Row(str(i), frozenset(v), False, False, False)
                           for i, v in enumerate(mask)], "a", "b")["phi"]
        self.assertIsNone(pair([]))
        self.assertIsNone(pair(["a", "ab"]))
        self.assertEqual(pair(["a", "b"]), -1)
        self.assertEqual(pair(["", "ab"]), 1)
        self.assertEqual(pair(["a", "b", "ab", ""]), 0)

    def test_only_passes_can_survive_and_credit_is_not_renormalised(self):
        def visit(ids, passed=True):
            return d.Row("same", d.REQUIRED | ids, False, passed, True)
        cross = {"TG_SCANNER", "WHALE_TRACKER"}
        x = d.supports([visit(d.HISTORY), visit(d.FLOW), visit(cross),
                        visit(d.FLOW | d.HISTORY), visit(cross, False)])
        self.assertEqual(x["passed"], {"mints": 1, "reviews": 4})
        for key in ("passed_without_history_credit", "passed_without_flow_credit",
                    "passed_with_both_families"):
            self.assertEqual(x[key], {"mints": 1, "reviews": 2})

    def test_paper_is_never_filtered_or_labeled_by_original_watch_state(self):
        valid = dict(cycle=1, token="a"*64, votes=sorted(d.ROSTER), watch=True, both=True,
                     approved=True, good=True, quoted=True)
        data = {"rows": [valid, {"good": False}, {"good": True}]}
        with patch.object(d.Path, "read_bytes", return_value=json.dumps(data).encode()):
            x = d.run("replay-4")
        self.assertEqual(x["total_voted"], 1)
        self.assertEqual(x["original_watch_rows"], 1)
        self.assertTrue(x["paper_projection"])
        self.assertEqual(x["skipped"], {"bad_rows": 1, "unvoted_followup": 1})
        self.assertEqual(x["strata"]["primary"]["passed"]["reviews"], 1)

    def test_invalid_pass_or_duplicate_aborts(self):
        valid = dict(cycle=1, token="a"*64, votes=sorted(d.ROSTER), watch=True, both=True,
                     approved=True, good=True, quoted=True)
        for rows in ([valid, valid], [dict(valid, votes=sorted(d.ROSTER - d.VETO), both=False)],
                     [dict(valid, votes=sorted(d.REQUIRED))],
                     [dict(valid, votes=valid["votes"] + ["WHATEVER"])]):
            with patch.object(d.Path, "read_bytes", return_value=json.dumps({"rows": rows}).encode()):
                with self.assertRaises(ValueError):
                    d.run("replay-1")

    def test_reproducible_original(self):
        x = d.run("baseline")
        self.assertFalse(x["paper_projection"])
        self.assertEqual(x["total_voted"], 4307)
        self.assertEqual(x["strata"]["reference_only"]["all"]["reviews"], 3321)
        p = x["strata"]["primary"]
        self.assertEqual(p["all"], {"reviews": 986, "mints": 74})
        self.assertEqual(len(p["pairs"]), 66)
        self.assertEqual(p["passed_without_history_credit"]["reviews"], 0)
        self.assertEqual(p["passed_without_flow_credit"]["reviews"], 3)
        self.assertEqual(p["passed_with_both_families"]["reviews"], 0)


if __name__ == "__main__":
    unittest.main()
