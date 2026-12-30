"""Synthetic tests plus audit of the frozen replay files."""
from __future__ import annotations
import json
import unittest

import debate as d
import matched


class Proposals(unittest.TestCase):
    def setUp(self):
        self.t = 0
        # Prior 72h peak 120. Prior day range [99,106]. Latest 6h [98,101].
        self.q = {k: (100, 106, 99, 100, 500)
                  for k in range(-d.T - d.CH, 0, d.S)}
        self.q[-d.T - d.CH] = (100, 120, 99, 100, 500)
        for k in range(-d.CH, 0, d.S):
            self.q[k] = (100, 101, 98, 100, 500)

    def test_past_only_and_cap(self):
        old = d.review(self.q, 0)
        self.assertTrue(old["judge"]["accept"])
        self.assertAlmostEqual(old["idea"]["recovery"], 118)
        self.q[0] = (1, 9999, 1, 9999, 5)
        self.q[d.S] = (2, 3, 1, 1, 1)
        self.assertEqual(old, d.review(self.q, 0))

    def test_boundaries(self):
        self.q[-d.S] = (100, 102, 98, 100, 500)
        self.assertIsNotNone(d.review(self.q, 0))  # exact midpoint
        self.q[-d.S] = (100, 102, 98, 100, 499.9)
        self.assertIsNone(d.review(self.q, 0))
        self.q[-d.S] = (100, 102.1, 98, 100, 500)
        self.assertIsNone(d.review(self.q, 0))
        for k in range(-d.CH, 0, d.S):
            self.q[k] = (100, 101, 99, 100, 500)
        self.assertIsNone(d.review(self.q, 0))  # touch without breach
        self.q[-d.S] = (100, 101, 97, 99, 500)
        self.assertIsNone(d.review(self.q, 0))  # touch without reclaim

    def test_skeptic_independent_veto(self):
        self.q[-d.S] = (100, 101, 95.5, 100, 500)
        self.assertTrue(d.review(self.q, 0)["judge"]["accept"])
        self.q[-d.S] = (100, 101, 95, 100, 500)
        result = d.review(self.q, 0)
        self.assertEqual(result["judge"]["vetoes"], ["deep_breach"])
        self.q[-d.S] = (100, 101, 88, 100, 500)
        self.assertIn("retest_at_or_beyond_stop", d.review(self.q, 0)["judge"]["vetoes"])

    def test_analyst_and_judge(self):
        idea = d.proponent(self.q, 0)
        critic = d.downside(idea)
        terms = d.fees(dict(idea, recovery=101), critic)
        self.assertIn("no_stressed_profit", terms["vetoes"])
        terms = d.fees(dict(idea, recovery=104), critic)
        self.assertEqual(terms["vetoes"], [])
        self.assertEqual(d.judge(critic, terms)["vetoes"], ["insufficient_reward"])
        self.assertTrue(d.judge(critic, dict(terms, recovery_net=-terms["retest_net"]))["accept"])

    def test_quote_matches_native_stress_on_flat_sized_account(self):
        # Force both scenario exits at equal reference prices without hitting exits early.
        idea = dict(d.proponent(self.q, 0), recovery=115)
        terms = d.fees(idea, d.downside(idea))
        for price, label in [(115, "recovery_net"), (98, "retest_net")]:
            q = {k: (100, 100, 100, 100, 600) for k in range(0, d.T+d.S, d.S)}
            q[d.T] = (100, max(100, price), min(100, price), price, 600)
            outcome = d.m.path(q, [0], 0, d.T+d.S, d.m.CASES["stress"])
            self.assertEqual(outcome["trades"][0]["cash_in"], terms["input_micro"])
            self.assertAlmostEqual(terms[label], outcome["net"], places=12)

    def test_delay_embargo_gap_and_overlapping_orders(self):
        hi = d.T + d.CH
        self.q.update({k: (100, 100, 100, 100, 600) for k in range(0, hi, d.S)})
        self.assertEqual([r["idea"]["signal"] for r in d.calendar(self.q, 0, hi)], [0])
        state = d.m.path(self.q, [0, d.CH], 0, hi, d.m.CASES["primary"])
        self.assertEqual(state["skipped"]["overlap"], 1)
        self.assertEqual(state["trades"][0]["buy"], d.S)
        self.assertEqual(state["trades"][0]["sell"], d.T + d.S)
        del self.q[-d.S]
        with self.assertRaises(ValueError):
            d.calendar(self.q, 0, hi)


class Audit(unittest.TestCase):
    def test_resampling_and_attribution(self):
        self.assertEqual(matched.interval([0.0] * 10), [0.0, 0.0])
        self.assertEqual(matched.interval([0.5] * 10), [5.0, 5.0])
        self.assertEqual(matched.day_pnl([dict(sell=86400, net=1.0)], 0, 172800), [1.0, 0.0])
        read = lambda f: json.loads((d.HERE / f).read_bytes())
        for key, row in read("matched.json").items():
            a = read("proponent.json")["periods"][key]
            b = read("summary.json")["periods"][key]
            self.assertEqual(a["n"], row["shared_count"] + row["proponent_only"]["n"])
            self.assertEqual(b["n"], row["shared_count"] + row["judge_only"]["n"])
            self.assertAlmostEqual(b["net"]-a["net"], row["judge_minus_proponent"])
            self.assertAlmostEqual(a["net"], row["control_fills_accepted"]["net"]
                                   + row["control_fills_vetoed"]["net"])

    def test_records(self):
        read = lambda f: json.loads((d.HERE / f).read_bytes())
        self.assertEqual(read("freeze.json")["files"], d.locked_inputs())
        for key in d.PERIODS:
            ledger = read(f"ledger-{key}.json")
            signals = [r["idea"]["signal"] for r in ledger["debate"]]
            accepted = [r["idea"]["signal"] for r in ledger["debate"] if r["judge"]["accept"]]
            self.assertEqual(signals, ledger["proponent"]["signals"])
            self.assertEqual(accepted, ledger["judge"]["signals"])
            for name, result in [("judge", "summary"), ("proponent", "proponent")]:
                cases = ledger[name]["cases"]
                row = read(f"{result}.json")["periods"][key]
                self.assertEqual(row, d.stats(cases))
                for case in cases.values():
                    last = ledger["from_inclusive"] - 1
                    values = []
                    for x in case["trades"]:
                        self.assertIn(x["signal"], ledger[name]["signals"])
                        self.assertGreater(x["signal"], last)
                        self.assertEqual(x["buy"], x["signal"] + d.S)
                        self.assertLessEqual(x["sell"], x["buy"] + d.T)
                        self.assertLessEqual(x["buy"] + d.T, ledger["to_exclusive"])
                        last = x["sell"]
                        values.append((x["cash_out"]-x["cash_in"])/d.U-x["fee"]-x["deposit"])
                    self.assertEqual(case["n"], len(values))
                    self.assertEqual(case["win"], sum(x > 0 for x in values))
                    self.assertAlmostEqual(case["net"], sum(values))
                    self.assertAlmostEqual(case["no_best"], sum(values)-max(values, default=0))


if __name__ == "__main__":
    unittest.main()
