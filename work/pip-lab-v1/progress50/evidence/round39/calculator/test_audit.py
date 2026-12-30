"""Local checks of exact thresholds and altered in-memory summary records."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


audit = run_path(str(Path(__file__).with_name("audit.py")))


class AuditTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blobs = {k: (audit["BASE"]/k).read_bytes() for k in audit["SOURCES"]}
        cls.data = audit["_load"](cls.blobs)

    def setUp(self):
        self.rows, self.agree, self.release, self.plan, self.review = deepcopy(self.data)

    def run_audit(self):
        return audit["_audit"](self.rows, self.agree, self.release, self.plan, self.review)

    def test_report_and_order_independence(self):
        result = audit["proof"]()
        self.assertEqual(result["round"], 25)
        self.assertEqual(result["full"], dict(cash=2, passive=4, control=0, no_best=2, no_asset=0, sales=4, extra=1))
        self.assertEqual(result["restart"], dict(cash=0, passive=0, control=4, no_best=0, no_asset=0, sales=0, extra=0))
        self.rows.reverse()
        self.assertEqual(self.run_audit(), json.loads(json.dumps(result)))

    def test_strict_thresholds_and_exact_decimal(self):
        equal = dict(cash="8.0", passive="8.00", control="8", no_asset="8", no_best="8", sales="99", micro="200")
        self.assertFalse(any(audit["_flags"](equal).values()))
        above = "8.00000000000000000001"
        passing = dict(equal, cash=above, no_asset=above, no_best=above, sales="100")
        self.assertTrue(all(audit["_flags"](passing).values()))
        self.assertFalse(audit["_flags"](dict(passing, micro="0"))["extra"])
        for invalid in ("", "NaN", "-Infinity", None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                audit["_flags"](dict(passing, control=invalid))

    def test_changed_inputs_are_rejected(self):
        for name in self.blobs:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "changed input"):
                audit["_load"](self.blobs | {name: self.blobs[name]+b" "})

    def test_independent_pin_and_comparison_mismatch(self):
        self.agree["critic"]["Accounts.csv"] = "0"*64
        with self.assertRaisesRegex(ValueError, "critic pin"):
            self.run_audit()
        self.agree = deepcopy(self.data[1])
        self.agree["comparisons"]["full|binance|0"]["tests"]["above_cash"] = True
        with self.assertRaisesRegex(ValueError, "comparison differs"):
            self.run_audit()

    def test_changed_dates_or_hours(self):
        self.plan = self.plan.replace("December 1, 2026 exclusive", "December 2, 2026 exclusive")
        with self.assertRaisesRegex(ValueError, "calendar"):
            self.run_audit()
        self.plan = self.data[3]
        self.release["restart_hours"] -= 1
        with self.assertRaisesRegex(ValueError, "duration"):
            self.run_audit()

    def test_incomplete_cases_are_rejected(self):
        for field, value in (("missing", "1"), ("unresolved", "1"), ("problem", "gap"),
                             ("outstanding_debit", "0.01"), ("remaining_cash", "8")):
            self.rows = deepcopy(self.data[0])
            self.rows[0][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "incomplete account"):
                self.run_audit()
        self.rows = deepcopy(self.data[0][:-1])
        with self.assertRaisesRegex(ValueError, "incomplete review"):
            self.run_audit()
        self.rows.append(self.rows[0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.run_audit()


if __name__ == "__main__":
    main()
