"""Exercise the static graph and controlled changes only."""
import json
import unittest
from copy import deepcopy
from graphlib import CycleError
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

spec = spec_from_file_location("controls_dependencies", Path(__file__).with_name("dependencies.py"))
dep = module_from_spec(spec)
spec.loader.exec_module(dep)


class Dependencies(unittest.TestCase):
    def test_all_edges_in_order(self):
        result = dep.verify()
        self.assertEqual(result, json.loads(json.dumps(result)))
        graph, order = result["dependencies"], result["order"]
        self.assertCountEqual(order, list(graph))
        for child, parents in graph.items():
            for parent in parents:
                self.assertLess(order.index(parent), order.index(child))

    def test_diagnostic_does_not_require_approval(self):
        graph = dep._dependencies()
        self.assertEqual(graph["inspect_prices"], ["watch_observation"])
        self.assertEqual(graph["watch_observation"], [])

    def test_counterexample_is_a_real_closed_path(self):
        graph = dep._dependencies()
        original = deepcopy(graph)
        _, cycle = dep._check(graph)
        self.assertEqual(graph, original)
        self.assertEqual(cycle, ["inspect_prices", "usable_reference_pair", "macro_yes",
                                 "inspect_prices"])
        graph["inspect_prices"].append("macro_yes")
        for parent, child in zip(cycle, cycle[1:]):
            self.assertIn(parent, graph[child])
        with self.assertRaises(CycleError):
            dep._check(graph)

    def test_discovery_safeguards(self):
        for required in ("rug_guard_yes", "macro_yes", "no_veto", "independent_discovery_review",
                         "verified_market", "migration_yes"):
            changed = dep._dependencies()
            changed["discovery_credit"].remove(required)
            with self.subTest(required=required), self.assertRaises(ValueError):
                dep._check(changed)

    def test_no_invented_cycle_without_quote_dependency(self):
        changed = dep._dependencies()
        changed["macro_yes"] = ["watch_observation"]
        with self.assertRaisesRegex(ValueError, "Missing counterexample"):
            dep._check(changed)

    def test_no_credit_or_permission_from_diagnostic(self):
        result = dep.verify()
        self.assertIs(result["credit_awarded"], False)
        self.assertIs(result["live_authority"], False)
        self.assertEqual(set(result["separate_evidence"]), {"paper_trial", "costs", "live_permission"})
        self.assertTrue(result["separate_evidence"].keys().isdisjoint(result["dependencies"]))

    def test_no_undeclared_edge(self):
        changed = dep._dependencies()
        changed["usable_reference_pair"].append("unknown_check")
        with self.assertRaisesRegex(ValueError, "Undeclared"):
            dep._check(changed)

    def test_source_change_withholds_result(self):
        with patch.object(Path, "read_bytes", return_value=b"changed"), self.assertRaises(ValueError):
            dep.verify()


if __name__ == "__main__":
    unittest.main()
