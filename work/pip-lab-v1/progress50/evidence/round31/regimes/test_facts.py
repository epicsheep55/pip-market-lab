"""All substitutions occur in memory. Neither practice reader is imported."""
import json
from pathlib import Path
from runpy import run_path
import unittest


facts = run_path(str(Path(__file__).with_name("facts.py")))


class Agreement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = facts["_read"]()

    def change(self, name, old, new):
        original = self.records[name]
        edited = original.replace(old, new, 1)
        self.assertNotEqual(edited, original)
        with self.assertRaises(ValueError):
            facts["_check"]({**self.records, name: edited})

    def test_screen_settings_and_rounded_limit(self):
        result = facts["proof"]()
        self.assertEqual(result["screen_requested_bps"], 74)
        self.assertEqual(result["screen_reported_bps_range"], [0, 75])
        self.assertEqual(result["screen_max_after_rounding_bps"], 75)
        self.assertIn("Less than one", result["screen_rounding"])
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_practice_cannot_transfer(self):
        result = facts["proof"]()
        self.assertEqual(result["practice_configured_bps"], 75)
        self.assertEqual(result["practice_legs_with_75_bps"], 5)
        self.assertIn("rounding up", result["practice_rounding"])
        self.assertIs(result["transferable"], False)
        self.assertIs(result["endpoint_independently_verified"], False)

    def test_each_source_required_and_byte_exact(self):
        for name, contents in self.records.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    facts["_check"]({k: v for k, v in self.records.items() if k != name})
                with self.assertRaises(ValueError):
                    facts["_check"]({**self.records, name: contents + b" "})

    def test_endpoint_substitution(self):
        for name in ("steps/limit.py", "steps/pair.py", "execution/round27/lot_floor/rule.py"):
            self.change(name, b"api.jup.ag", b"example.invalid")

    def test_request_substitution(self):
        for name in ("steps/limit.py", "steps/pair.py"):
            self.change(name, b"slippageBps=75", b"slippageBps=74")
        self.change("execution/round27/lot_floor/rule.py", b'requested_bps"], 74', b'requested_bps"], 75')

    def test_rounding_substitution(self):
        self.change("execution/round25/fee_room/rule.py", b") < 10000", b") <= 10000")
        self.change("execution/round25/fee_room/rule.py", b">= out * 9925", b">= out * 9924")
        self.change("steps/pair.py", b"9925)<=10000", b"9925)<10000")

    def test_changed_reported_tolerance(self):
        for name in ("steps/initial.json", "steps/back.json", "steps/later.json", "steps/Filtered.json"):
            self.change(name, b'"tolerance": 75', b'"tolerance": 74')

    def test_other_leg_cannot_replace_original(self):
        with self.assertRaises(ValueError):
            facts["_check"]({**self.records, "steps/back.json": self.records["steps/later.json"]})

    def test_filtered_source_is_not_an_endpoint_receipt(self):
        report = json.loads(self.records["steps/Filtered.json"])
        self.assertRegex(report["source"], "^[0-9a-f]{64}$")
        self.assertNotEqual(report["source"], facts["proof"]()["declared_endpoint"])


if __name__ == "__main__":
    unittest.main()
