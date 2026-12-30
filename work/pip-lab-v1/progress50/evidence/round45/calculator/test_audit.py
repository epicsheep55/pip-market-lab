"""Read-only checks of ranges, counts and near-$8 exceptions."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


audit = run_path(str(Path(__file__).with_name("audit.py")))


class RoadmapTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.html = audit["_page"]()

    def test_allowed_summary_pins(self):
        manifest = audit["ROOT"] / "work/pip-lab-v1/progress50/steps/Proof-1f6c84e55ab7.json"
        receipt = json.loads(manifest.read_bytes())
        self.assertEqual(receipt["page"], audit["PAGE_HASH"])
        self.assertEqual(len(audit["SOURCES"]), 4)
        for name, pin in audit["SOURCES"].items():
            self.assertEqual(receipt["source"][name], pin)

    def test_all_sixteen_and_winning_restart(self):
        report = audit["proof"](self.model, self.html)
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(report["issues"], [])
        result = report["result"]
        self.assertEqual((result["accounts"], result["checked_counts"], result["checked_ranges"]), (16,28,20))
        self.assertEqual(result["restart"]["feed"], "binance")
        self.assertEqual(result["restart"]["cash"], "8.004047806366")
        self.assertEqual(result["restart"]["extra_cash"], "7.996442700503")
        self.assertIn("2.89–2.99¢", result["linked_review"]["replacement"])

    def test_wrong_count_range_and_denominator_detected(self):
        altered = deepcopy(self.model)
        altered["history"]["41"]["restart"]["ranges"]["cash"][1] = "8.00"
        altered["history"]["43"]["full"]["counts"]["control"] = 1
        altered["history"]["43"]["restart"]["daily_cases"] = 8
        self.assertEqual(len(audit["proof"](altered, self.html)["issues"]), 3)

    def test_incorrect_verdict_detected(self):
        changed = self.html.replace("Every restart beat the daily rule and still lost money.", "All won.")
        self.assertEqual(len(audit["proof"](self.model, changed)["issues"]), 1)

    def test_duplicate_and_missing_cases(self):
        raw = audit["_read"]()[audit["PREFIX"]+"41/Accounts.csv"]
        lines = raw.splitlines()
        for changed in (lines[:-1], lines+[lines[1]]):
            with self.assertRaises(ValueError):
                audit["_load"]("\n".join(changed))

    def test_equal_cash_is_not_a_gain(self):
        row = dict.fromkeys(("cash", "control", "passive", "no_best", "no_asset"), Decimal(8))
        rows = [dict(row, micro=micro, sales=100) for micro in ("0", "200")*2]
        result = audit["_metrics"](rows, "restart")
        self.assertEqual(result["counts"], dict(cash=0, control=0, passive=0, no_best=0, no_asset=0, extra=0, sales=4))


if __name__ == "__main__":
    main()
