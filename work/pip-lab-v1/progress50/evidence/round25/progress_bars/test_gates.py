"""Synthetic gate tests. Run python -B -I -S test_gates.py with Python 3.12."""
import itertools
import runpy
import unittest
from copy import deepcopy
from pathlib import Path

evaluate = runpy.run_path(str(Path(__file__).with_name("gates.py")))["evaluate"]


class GateTests(unittest.TestCase):
    def setUp(self):
        # All display claims below are deliberately untrustworthy.
        self.steps = [
            dict(who=who, measure=f"unit-{i}", gone=999, n=999, near="Done",
                 state="complete", todo=[["done", "old", "display"]])
            for i, who in enumerate(
                ("Execution", "Ideas", "Costs", "Evidence", "Robustness", "You"), 1)]
        self.facts = dict(market=[True]*4, rule=[True]*4, completed=100, open=0,
                          audited=True, challenges=[True]*4)

    def check(self, **changes):
        return evaluate(self.steps, self.facts | changes)

    def test_current_snapshot_and_shape(self):
        rows = self.check(market=[True, False, False, False], rule=[False]*4,
                          completed=0, challenges=[False]*4)
        self.assertEqual([r["gone"] for r in rows], [1, 0, 0, 0, 0, None])
        self.assertEqual([r["n"] for r in rows], [4, 1, 1, 100, 4, None])
        self.assertEqual([r["state"] for r in rows], ["current"] + ["waiting"]*5)
        for i, r in enumerate(rows, 1):
            self.assertEqual(set(r), {"step", "who", "gone", "n", "state", "measure", "blockers"})
            self.assertEqual(r["step"], i)
            self.assertEqual(r["who"], self.steps[i-1]["who"])
            self.assertEqual(r["measure"], f"unit-{i}" if i < 6 else "")
            self.assertTrue(r["blockers"] and all(type(x) is str for x in r["blockers"]))

    def test_market_is_strictly_sequential(self):
        for flags in itertools.product([False, True], repeat=4):
            rows = self.check(market=list(flags))
            credited = len(list(itertools.takewhile(bool, flags)))
            self.assertEqual(rows[0]["gone"], credited)
            if credited < 4:
                self.assertEqual([r["gone"] for r in rows[1:]], [0, 0, 0, 0, None])

    def test_rule_is_all_or_nothing(self):
        for flags in itertools.product([False, True], repeat=4):
            rows = self.check(rule=list(flags))
            self.assertEqual(rows[1]["gone"], int(all(flags)))
            self.assertEqual(len(rows[1]["blockers"]), flags.count(False))
            if not all(flags):
                self.assertEqual([r["gone"] for r in rows[2:]], [0, 0, 0, None])

    def test_first_sale_counts_once_and_threshold_caps(self):
        for closed in (0, 1, 9, 10, 25, 50, 99, 100, 101, 266):
            rows = self.check(completed=closed)
            self.assertEqual(rows[2]["gone"], int(closed > 0))
            self.assertEqual(rows[3]["gone"], min(100, closed))
            self.assertEqual(rows[4]["gone"], 4 if closed >= 100 else 0)
            self.assertEqual(rows[5]["state"], "owner" if closed >= 100 else "waiting")

    def test_review_and_unresolved_sales_block_full_count(self):
        for unresolved, audited in ((1, True), (0, False), (2, False)):
            rows = self.check(open=unresolved, audited=audited)
            self.assertEqual(rows[3]["state"], "blocked")
            self.assertEqual(rows[3]["gone"], 100)
            self.assertEqual(len(rows[3]["blockers"]), int(unresolved > 0) + int(not audited))
            self.assertEqual(rows[4]["gone"], 0)
            self.assertEqual(rows[5]["state"], "waiting")

    def test_partial_and_open_are_distinct(self):
        rows = self.check(completed=10, open=1, audited=False)
        self.assertEqual(rows[3]["gone"], 10)
        self.assertEqual(len(rows[3]["blockers"]), 3)
        self.assertEqual(rows[4]["state"], "waiting")
        rows = self.check(completed=0, open=1)
        self.assertEqual(rows[2]["gone"], 0)
        self.assertEqual(rows[3]["state"], "waiting")

    def test_challenges_are_independent(self):
        for flags in itertools.product([False, True], repeat=4):
            rows = self.check(challenges=list(flags))
            self.assertEqual(rows[4]["gone"], sum(flags))
            self.assertEqual(len(rows[4]["blockers"]), flags.count(False))
            self.assertEqual(rows[5]["state"], "owner" if all(flags) else "waiting")

    def test_no_authority_or_score_even_after_success(self):
        rows = self.check()
        self.assertTrue(all(r["state"] == "complete" and not r["blockers"] for r in rows[:5]))
        self.assertEqual(rows[5]["state"], "owner")
        self.assertIsNone(rows[5]["gone"])
        self.assertIsNone(rows[5]["n"])
        self.assertIn("cannot authorize", " ".join(rows[5]["blockers"]))

    def test_revocation_clears_all_later_credit_without_changing_source(self):
        old = self.check()
        before = deepcopy((old, self.facts))
        for change, gate in ((dict(market=[True]*3+[False]), 1),
                             (dict(rule=[True, False, True, True]), 2),
                             (dict(completed=0), 3), (dict(audited=False), 4),
                             (dict(challenges=[False]*4), 5)):
            rows = evaluate({"steps": old}, self.facts | change)
            self.assertTrue(all(r["state"] == "waiting" for r in rows[gate:]))
            self.assertTrue(all(r["gone"] in (0, None) for r in rows[gate:]))
        self.assertEqual(before, (old, self.facts))

    def test_missing_or_mistyped_fact_cannot_pass(self):
        for key in self.facts:
            incomplete = self.facts.copy()
            del incomplete[key]
            with self.assertRaises(ValueError):
                evaluate(self.steps, incomplete)
        tests = dict(market=[None, [1]*4, [True]*3, [True]*5, (True,)*4],
                     rule=[[False]*3+[0]], challenges=[["true"]*4],
                     completed=[-1, True, 100.0, "100"], open=[False, -1, 0.0],
                     audited=[1, "yes", None])
        for key, bad in tests.items():
            for value in bad:
                with self.assertRaises(ValueError):
                    self.check(**{key: value})

    def test_bad_roadmap_cannot_pass(self):
        for steps in (None, {}, self.steps[1:], self.steps[::-1], [None]*6):
            with self.assertRaises(ValueError):
                evaluate(steps, self.facts)


if __name__ == "__main__":
    unittest.main()
