"""Run directly from any directory using python -B path/to/test_audit.py."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("public_quote_audit", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.data = audit.load()
        self.q = self.data["comparison-01.json"]["rows"][0]
        self.terms = self.data["Freeze.json"]["terms"]
        self.pool = next(r for r in self.data["Cases.csv"] if r["when"] == "delayed" and r["sale_usdc_micros"])

    def test_report_counts_and_net(self):
        r = audit.run(self.data)
        self.assertEqual(r["signal_reviews_overlapping_groups"]["smart_flow"]["clear"], 0)
        p = r["independent_pool_models"]
        self.assertEqual((p["starts"], p["complete"], p["gross_delayed_positive"]), (54, 15, 2))
        self.assertEqual(p["cases_on_complete_subset"]["two"]["cap"], 0)
        self.assertEqual(p["cases_on_complete_subset"]["existing"]["positive_given_bounds"], 0)
        self.assertEqual(r["independent_jupiter_reference_first_release_only"]["cost_cases"]["existing"]
                         ["minimum_net_usd"], "-0.01772")

    def test_exact_cap_and_failed_resale(self):
        self.assertTrue(audit.gates(797000, 60, 0, 797000)["bounds"])
        self.assertFalse(audit.gates(797001, 60, 0, 797001)["cap"])
        self.assertTrue(audit.gates(620000, 60, 0, 595000)["resale"])
        self.assertFalse(audit.gates(620000, 60, 0, 594999)["resale"])
        self.assertFalse(audit.gates(620000, 60, 1521825, 609214)["stop"])

    def test_no_lot_substitution(self):
        self.pool["entry_token_atoms"] = str(int(self.pool["entry_token_atoms"]) + 1)
        with self.assertRaisesRegex(ValueError, "pool mismatch"):
            audit.pool_checks(self.data)

    def test_delayed_quote_missing(self):
        self.pool["sale_usdc_micros"] = ""
        p = audit.pool_checks(self.data)
        self.assertEqual((p["opening_and_immediate"], p["complete"], p["missing_delayed"]), (15, 14, 1))

    def test_bank_order(self):
        opening = self.data["Openings.csv"][0]
        opening["exit_slot"] = opening["opening_slot"]
        with self.assertRaisesRegex(ValueError, "bank clock"):
            audit.pool_checks(self.data)

    def test_duplicate_pool_key(self):
        self.data["Cases.csv"].append(self.pool)
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            audit.pool_checks(self.data)

    def test_impact_and_age(self):
        self.q["later"]["impacts"] = ["-1001/1000"]
        with self.assertRaisesRegex(ValueError, "impact"):
            audit.quote(self.q, self.terms)
        self.q["later"]["impacts"] = ["1"]
        self.q["last_end"] = self.q["planned"][1] + 120
        with self.assertRaisesRegex(ValueError, "window"):
            audit.quote(self.q, self.terms)

    def test_quote_asset(self):
        self.q["asset"] = "JUP"
        with self.assertRaisesRegex(ValueError, "quote identity"):
            audit.quote(self.q, self.terms)

    def test_threshold(self):
        self.q["last"] -= 2
        with self.assertRaisesRegex(ValueError, "sale threshold"):
            audit.quote(self.q, self.terms)

    def test_size_sensitivity(self):
        outputs = audit.size_stress(self.data["Results.json"])
        self.assertTrue(all(x["complete"] == 25 and x["positive_reuse_50000"] == 0
                            for x in outputs.values()))
        self.assertEqual(outputs["750000"]["cap_with_storage"], 18)
        self.assertEqual(outputs["620000"]["positive_reuse_5000"], 1)

    def test_reject_cross_window_size(self):
        rows = self.data["Results.json"]["sheets"][1]["rows"]
        next(r for r in rows if r["small"]["sale"])["opening"] += 1
        with self.assertRaisesRegex(ValueError, "different size windows"):
            audit.size_stress(self.data["Results.json"])

    def test_sizing_denominators(self):
        self.data["Size.json"]["sets"]["all"]["n"] += 1
        with self.assertRaisesRegex(ValueError, "sizing denominator"):
            audit.routes(self.data["Summary.csv"], self.data["Size.json"])


if __name__ == "__main__":
    unittest.main()
