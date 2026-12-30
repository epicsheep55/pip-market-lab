import json
import unittest
from graphlib import TopologicalSorter
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch


spec = spec_from_file_location("controls_59", Path(__file__).with_name("audit.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)

DISCOVERY = "reviewed_market identity first_in_order within_90s migration rug_guard macro_chief no_veto".split()
PAIR = "same_scan unique_refs exact_500000 minimum_lot supported_routes quote_times independent_pair_review".split()
COST = "independent_cost_review complete_expenses cap_620000 recovery_95 recorded_net_sale".split()
FIELDS = DISCOVERY + PAIR + COST


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = audit.proof()
        cls.graph = cls.result["review_prerequisites"]

    def ready(self, supplied):
        return audit._available(self.graph, self.result["order"], FIELDS, supplied)

    def test_exact_cumulative_cuts(self):
        self.assertEqual(json.loads(json.dumps(self.result)), self.result)
        self.assertEqual(self.result["required_fields"], {
            "1": [], "2": DISCOVERY, "3": DISCOVERY + PAIR, "4": FIELDS})

    def test_all_single_omissions(self):
        self.assertEqual(self.result["omissions_checked"], 20)
        self.assertEqual(self.result["blocked_checks"], {
            **dict.fromkeys(DISCOVERY, [2, 3, 4]), **dict.fromkeys(PAIR, [3, 4]),
            **dict.fromkeys(COST, [4])})

    def test_diagnostics_cannot_grant_credit(self):
        self.assertEqual(self.ready([]), {"check_1", "diagnostic_pricing"})
        self.assertIn("diagnostic_pricing", self.graph["macro_chief"])

    def test_missing_vote_allows_diagnostics_but_blocks_credit(self):
        for vote in ("macro_chief", "rug_guard", "migration", "no_veto"):
            with self.subTest(vote=vote):
                ready = self.ready(set(FIELDS) - {vote})
                self.assertTrue({"diagnostic_pricing", "price_review"} <= ready)
                self.assertTrue({"check_2", "check_3", "check_4"}.isdisjoint(ready))

    def test_no_final_cost_acceptance_needed_for_pair(self):
        ready = self.ready(DISCOVERY + PAIR)
        self.assertTrue({"price_review", "check_3"} <= ready)
        self.assertTrue({"cost_acceptance", "check_4"}.isdisjoint(ready))

    def test_order_and_counterfactual_cycles(self):
        order = self.result["order"]
        self.assertEqual(order, list(TopologicalSorter(self.graph).static_order()))
        for step, required in self.graph.items():
            for prior in required:
                self.assertLess(order.index(prior), order.index(step))
        cycles = self.result["cycles_if_added"]
        for key, pair in (("require_macro_before_diagnostics", {"macro_chief", "diagnostic_pricing"}),
                          ("require_cost_before_price_review", {"price_review", "cost_acceptance"})):
            self.assertEqual(set(cycles[key]), pair)
            self.assertEqual(cycles[key][0], cycles[key][-1])

    def test_changed_source_stops(self):
        for path in audit.SOURCES:
            with self.subTest(path=path), patch.dict(audit.SOURCES, {path: "0"*64}):
                with self.assertRaises(ValueError):
                    audit.proof()

    def test_no_execution_or_ambiguous_groups(self):
        literal = "_GROUPS = (('macro_chief',),('pair',),('cost',))\n"
        self.assertEqual(audit._groups("raise AssertionError\n" + literal)[1], ("pair",))
        for invalid in ("", literal * 2, "_GROUPS = make()", literal.replace("cost", "pair")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                audit._groups(invalid)

    def test_lost_requirement_detected(self):
        graph = audit._graph((tuple(DISCOVERY), tuple(PAIR[:-1]), tuple(COST)))
        with patch.object(audit, "_graph", return_value=graph):
            with self.assertRaisesRegex(ValueError, "independent_pair_review"):
                audit.proof()


if __name__ == "__main__":
    unittest.main()
