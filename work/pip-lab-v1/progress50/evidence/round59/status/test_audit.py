import json
from pathlib import Path
from runpy import run_path
import unittest
from unittest.mock import patch


audit = run_path(str(Path(__file__).with_name("audit.py")))


class StepOne(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit["proof"]()
        cls.panel = cls.report["panel"]
        cls.page, cls.rule, cls.example = [
            audit["_read"](audit[name]) for name in ("PAGE", "RULE", "EXAMPLE")]

    def test_position(self):
        self.assertEqual(self.panel["headline"], "Check one usable market")
        self.assertEqual(self.panel["ratio"], "1 of 4 steps checked")
        self.assertEqual(self.panel["pct"], "25%")
        self.assertIn("0/100", self.report["result"])
        self.assertEqual(json.loads(json.dumps(self.report)), self.report)

    def test_jobs(self):
        self.assertEqual([(r["status"], r["label"]) for r in self.panel["jobs"]], [
            ("Done", "Identify markets Pip accepts"),
            ("Pending", "Find a qualifying coin"),
            ("Pending", "Check both prices"),
            ("Pending", "Add up the costs"),
        ])

    def test_instructions(self):
        self.assertEqual(self.panel["Next action"], "Check both prices on a fresh PumpSwap market so the risk agents can decide. Keep the 50¢ practice test separate from the order size allowed by an $8 balance.")
        self.assertEqual(self.panel["failure"], "If the route fails or a cost is missing, record why. Move to the next candidate and keep the same checks.")
        self.assertEqual(self.panel["read"], "See the 30-minute sample ↗")
        self.assertIn("90 seconds", self.panel["jobs"][1]["detail"])
        self.assertIn("exact minimum units within 12 seconds", self.panel["jobs"][2]["detail"])
        self.assertIn("60 seconds", self.panel["jobs"][2]["detail"])
        self.assertIn("62¢ including setup. Check 95% recovery", self.panel["jobs"][3]["detail"])

    def test_expanded_distinction(self):
        expanded = self.report["expanded"]
        self.assertIn("distinct pool", expanded["market"][0])
        self.assertIn("even if Macro vetoed", expanded["preliminary"][1])
        self.assertIn("with no veto", expanded["qualifies"][0])
        self.assertIn("first fresh qualifying market in scan order", expanded["qualifies"][1])
        self.assertNotIn("first", self.panel["failure"])
        self.assertIn("stale first choice", self.report["issues"][0])

    def test_separate_period_labels(self):
        self.assertIn("00:35–00:45 UTC sample", self.panel["Last check"])
        self.assertIn("30-minute sample", self.panel["read"])
        self.assertIn("ten-minute counts", self.report["issues"][-1])

    def test_unsubstantiated_copy(self):
        for phrase in ("cannot replace a stale first choice", "95% of principal before rent"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                audit["_compare"](self.page, self.rule.replace(phrase, ""), self.example)
        with self.assertRaises(ValueError):
            audit["_compare"](self.page, self.rule, self.example.replace("is invented", ""))

    def test_changed_progress(self):
        with self.assertRaises(ValueError):
            audit["_compare"](self.page.replace('"done"', '"wait"', 1), self.rule, self.example)

    def test_changed_bytes_refused(self):
        for name in audit["SOURCES"]:
            with self.subTest(name=name), patch.object(Path, "read_bytes", return_value=b"edited"):
                with self.assertRaises(ValueError):
                    audit["_read"](name)


if __name__ == "__main__":
    unittest.main()
