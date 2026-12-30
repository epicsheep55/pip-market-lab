"""Exact independent sums and boundary checks for the sealed daily records."""
import json
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import unittest

audit = run_path(str(Path(__file__).with_name("audit.py")))


class Omissions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit["proof"]()
        cls.rows = audit["_groups"]("source/Sales.csv")
        cls.accounts = audit["_groups"]("source/Accounts.csv")

    def test_only_matched_daily_cases(self):
        self.assertEqual(len(self.report["cases"]),8)
        self.assertEqual(sum(map(len,self.rows.values())),949)
        self.assertEqual(json.loads(json.dumps(self.report,allow_nan=False)),self.report)
        for result in self.report["cases"].values():
            self.assertEqual(set(result),{"no_best","no_asset","top","best_sale","best_coin"})
            self.assertTrue(all(type(v) is str for v in result.values()))

    def test_independent_fraction_sums(self):
        for key, rows in self.rows.items():
            result, detail = self.report["cases"][key],self.report["details"][key]
            with self.subTest(key=key):
                winner = max(rows,key=lambda r:F(r["net"]))
                self.assertEqual(detail["best_sale_symbol"],winner["symbol"])
                self.assertEqual(detail["best_sale_exit_utc"],winner["exit"])
                self.assertEqual(F(result["best_sale"]),F(winner["net"]))
                coins = {r["symbol"] for r in rows}
                earnings = {s:sum(F(r["net"]) for r in rows if r["symbol"]==s) for s in coins}
                self.assertEqual(F(result["best_coin"]),max(0,*earnings.values()))
                cash = 8+sum(earnings.values())
                for held, removed, remaining in (("no_asset","best_coin","net_without_top"),
                                                ("no_best","best_sale","net_without_best")):
                    self.assertEqual(F(result[held]),cash-F(result[removed]))
                    self.assertEqual(F(detail[remaining]),F(result[held])-8)

    def test_full_dependence_and_no_restart_coin_deduction(self):
        for key, r in self.report["cases"].items():
            if key.startswith("full|"):
                self.assertEqual(r["top"],"ZEC")
                self.assertGreater(D(r["no_best"]),8)
                self.assertLess(D(r["no_asset"]),8)
            else:
                self.assertEqual((r["top"],D(r["best_coin"])),("",0))
                self.assertEqual(D(r["no_asset"]),D(self.accounts[key][0]["cash"]))

    def test_nonpositive_contributions_never_removed(self):
        r, details = audit["_remove"]([("A","1",D(-1)),("B","2",D(0))])
        self.assertEqual((D(r["no_asset"]),D(r["no_best"])),(7,7))
        self.assertEqual(r["top"],"")
        self.assertIsNone(details["best_sale_exit_utc"])

    def test_ties_use_first_sale_and_alphabetical_coin(self):
        r, detail = audit["_remove"]([("B","1",D(1)),("A","2",D(1))])
        self.assertEqual(r["top"],"A")
        self.assertEqual(detail["best_sale_symbol"],"B")

    def test_mismatch_withholds_case(self):
        key = "full|kucoin|0"
        account, = self.accounts[key]
        for change in (dict(missing="1"),dict(unresolved="1"),dict(no_asset="8"),
                       dict(no_best="8"),dict(top="")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit["_audit"](dict(account,**change),self.rows[key])
        with self.assertRaises(ValueError):
            audit["_audit"](account,self.rows[key][1:])


if __name__ == "__main__":
    unittest.main()
