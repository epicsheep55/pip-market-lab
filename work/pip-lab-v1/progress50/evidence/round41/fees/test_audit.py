"""Python 3.12 -B -I -S test_audit.py. All faults are injected in memory."""
from decimal import Decimal as D, localcontext
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("daily_fees41", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class DailySettlement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.accounts = list(audit._rows("source/Accounts.csv"))
        cls.sales = list(audit._rows("source/Sales.csv"))

    def test_matched_only(self):
        self.assertEqual(len(self.accounts), 8)
        self.assertEqual(len(self.sales), 949)
        for key, row in self.accounts + self.sales:
            self.assertEqual(row["mode"], "daily")
            self.assertEqual(row["signal"], row["execution"])
            self.assertEqual(key, (row["window"], row["execution"], row["micro"]))

    def test_each_case_uses_exact_strings(self):
        cases = audit.proof()["cases"]
        self.assertEqual(len(cases), 8)
        for key, row in self.accounts:
            result = cases["|".join(key)]
            self.assertEqual(result, dict(cash=row["cash"], gross=row["gross"], cost=row["cost"],
                                          sales=int(row["sales"])))
            self.assertEqual(D(result["cash"])-8, D(result["gross"])-D(result["cost"]))
            if key[0] == "full":
                self.assertGreater(D(result["gross"]), D(result["cost"]))
            else:
                self.assertLess(D(result["gross"]), 0)

    def test_exact_output_without_ambient_rounding(self):
        expected = json.loads(json.dumps(audit.proof(), allow_nan=False))
        with localcontext() as ctx:
            ctx.prec = 5
            self.assertEqual(audit.proof(), expected)

    def test_tiny_event_discrepancies(self):
        for micro in ("0", "200"):
            i = next(i for i,(k,r) in enumerate(self.sales) if k[2] == micro)
            key, row = self.sales[i]
            for field in ("debit", "credit", "net", "settled", "gross"):
                altered = self.sales.copy()
                amount = str(D(row[field])+D("0.000000000001"))
                altered[i] = key, dict(row, **{field:amount})
                self.assertRaisesRegex(ValueError, field, audit._reconcile, self.accounts, altered)

    def test_charge_omitted_on_one_leg(self):
        i = next(i for i,(key,row) in enumerate(self.sales) if key[2] == "200")
        key, row = self.sales[i]
        for field, change in (("debit", "-0.0002"), ("credit", "0.0002")):
            altered = self.sales.copy()
            altered[i] = key, dict(row, **{field:str(D(row[field])+D(change))})
            self.assertRaisesRegex(ValueError, field, audit._reconcile, self.accounts, altered)

    def test_missing_extension_or_unresolved(self):
        key, row = self.accounts[0]
        for field in ("missing", "extensions", "unresolved"):
            changed = [(key,dict(row, **{field:"1"}))] + self.accounts[1:]
            self.assertRaises(ValueError, audit._reconcile, changed, self.sales)

    def test_duplicate_or_incomplete_coverage(self):
        for accounts in (self.accounts[:-1], self.accounts + self.accounts[:1]):
            self.assertRaises(ValueError, audit._reconcile, accounts, self.sales)
        self.assertRaisesRegex(ValueError, "sales count", audit._reconcile, self.accounts, self.sales[:-1])
        self.assertRaisesRegex(ValueError, "order", audit._reconcile, self.accounts, self.sales[:1]+self.sales)

    def test_summary_adjustments_withheld(self):
        key, row = self.accounts[0]
        for field in ("cash", "cost", "gross"):
            changed = [(key, dict(row, **{field:"0"}))] + self.accounts[1:]
            self.assertRaisesRegex(ValueError, field, audit._reconcile, changed, self.sales)

    def test_expense_contradiction(self):
        key, row = self.sales[0]
        changed = [(key,dict(row, gross="-99"))] + self.sales[1:]
        self.assertRaisesRegex(ValueError, "expense", audit._reconcile, self.accounts, changed)

    def test_source_change_stops_read(self):
        with patch.object(Path, "read_bytes", return_value=b""):
            self.assertRaisesRegex(ValueError, "source pin", audit.proof)


if __name__ == "__main__":
    unittest.main()
