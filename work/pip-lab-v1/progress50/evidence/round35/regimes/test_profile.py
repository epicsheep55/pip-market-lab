"""Only fixed prior results. No invented approval, funding state or market record."""
import json
from pathlib import Path
from runpy import run_path
import unittest


module = run_path(str(Path(__file__).with_name("profile.py")))


class Transfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, compare = module["_reviewed"]()
        cls.compare = staticmethod(compare)
        cls.result = module["proof"]()

    def test_all_retained_comparisons_reproduce(self):
        self.assertEqual(len(self.report["comparisons"]), 10)
        for record in self.report["comparisons"]:
            a, b = record["left"], record["right"]
            self.assertEqual(record, dict(left=a, right=b, **self.compare(a, b)))
            self.assertIs(record["wallet_performance"], False)

    def test_only_own_lot_can_be_checked(self):
        for buy in ("practice_buy", "filtered_buy"):
            for sale in ("practice_sale", "filtered_sale"):
                result = self.compare(buy, sale)
                same = buy.split("_")[0] == sale.split("_")[0]
                self.assertEqual(result["relation"], "same_exercise" if same else "separate")
                self.assertEqual("token_lot" in result["mismatches"], not same)
                self.assertIn("risk_provenance", result["missing"])

    def test_same_amount_does_not_link_profiles(self):
        for a in ("watch_50", "sim_refund"):
            record = self.compare(a, "practice_buy")
            self.assertNotIn("principal", record["mismatches"] + record["missing"])
            self.assertIn("profile", record["missing"])
            self.assertEqual(record["relation"], "separate")

    def test_different_simulations_cannot_substitute(self):
        record = self.compare("sim_8", "sim_828")
        self.assertIn("profile", record["mismatches"])
        self.assertIn("principal", record["mismatches"])
        self.assertTrue(self.report["profiles"]["sizing"]["synthetic"])

    def test_later_indication_cannot_supply_initial_receipt(self):
        later = self.compare("practice_sale", "practice_later")
        self.assertIn("quote_vintage", later["mismatches"])
        self.assertEqual(later["relation"], "separate")
        self.assertIs(self.report["months"]["within_12s_by_completion"]["later"], False)
        self.assertIn("quote_vintage", self.compare("inferred", "practice_sale")["missing"])

    def test_no_historical_credit(self):
        self.assertEqual(self.report["calculator"]["fresh_trades"], 0)
        self.assertEqual(self.report["calculator"]["restart_only"], 0)
        self.assertIn("quote_vintage", self.compare("ohlc_full", "ohlc_restart")["missing"])

    def test_no_borrowed_costs_or_votes(self):
        practice = self.report["fees"]["practice"]
        for field in ("actual_fees", "actual_deposit", "actual_return"):
            self.assertIsNone(practice[field])
        self.assertEqual(self.report["controls"]["both_risk_yes_50c"], 0)
        self.assertEqual(self.compare("watch_50", "protected")["relation"], "unavailable")

    def test_evidence_handoff_has_no_credit(self):
        self.assertEqual(set(self.result["required_match"]),
                         {"profile", "rule", "amount", "source", "fees", "clock", "risk"})
        self.assertEqual(self.result["verified_trades"], 0)
        for field in ("transferable", "wallet_performance", "live_authority"):
            self.assertIs(self.result[field], False)
        self.assertEqual(self.result, json.loads(json.dumps(module["proof"](), allow_nan=False)))


if __name__ == "__main__":
    unittest.main()
