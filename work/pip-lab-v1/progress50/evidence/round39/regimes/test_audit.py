"""Round 31 account-level checks. Fault tests use copies in memory."""
from copy import deepcopy
import csv
from decimal import Decimal as D, localcontext
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import unittest


audit = run_path(str(Path(__file__).with_name("audit.py")))


class Recount(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = audit["_records"]()
        cls.agreement = audit["_verify"](cls.files)
        cls.rows = list(csv.DictReader(StringIO(cls.files["Accounts.csv"].decode("ascii"))))
        cls.result = audit["proof"]()

    def test_scope_and_release(self):
        self.assertEqual(set(self.files), {"Agreement.json", "Accounts.csv", "Review.md",
                                           "Plan.md", "Release.json"})
        self.assertEqual(self.agreement["verified"]["Accounts"], 8)
        self.assertIs(self.agreement["passed"], False)
        self.assertEqual(self.result["round"], 31)

    def test_full(self):
        self.assertEqual(self.result["full"], dict(cash=4, passive=4, control=0, no_best=4,
                                                   no_asset=0, sales=4, extra=2))

    def test_restart(self):
        self.assertEqual(self.result["restart"], dict(cash=0, passive=0, control=4, no_best=0,
                                                      no_asset=0, sales=0, extra=0))
        self.assertIn("diagnostics", self.result["review"])

    def test_calendar_and_charge_denominators(self):
        for window, length in (("full", 487), ("restart", 122)):
            cases = [r for r in self.rows if r["window"] == window]
            self.assertEqual(len(cases), 4)
            self.assertEqual(sorted(r["micro"] for r in cases), ["0", "0", "200", "200"])
            results = self.agreement["comparisons"]
            self.assertTrue(all(v["days"] == length and v["hours"] == length * 24
                                for k, v in results.items() if k.startswith(window + "|")))

    def test_cent_rounding_never_used(self):
        gaps = [D(r["cash"]) - D(r["control"]) for r in self.rows if r["window"] == "full"]
        self.assertEqual(max(gaps), D("-0.021886993941"))
        with localcontext() as context:
            context.prec = 4
            self.assertEqual(self.result, audit["proof"]())

    def test_all_omissions_match_agreement(self):
        for r in self.rows:
            case = "|".join(r[k] for k in ("window", "feed", "micro"))
            profits = self.agreement["comparisons"][case]["net_by_symbol"]
            residual = D(8) + sum(map(D, profits.values())) - max([D(0)] + list(map(D, profits.values())))
            self.assertEqual(residual, D(r["no_asset"]))

    def test_swapped_independent_pins_fail(self):
        for name in ("critic/Accounts.csv", "critic/Arithmetic.json",
                     "critic/Receipt.json", "critic/Schedule.csv"):
            release = json.loads(self.files["Release.json"])
            release["files"][name] = release["files"]["Accounts.csv"]
            changed = {**self.files, "Release.json": json.dumps(release).encode()}
            with self.subTest(name=name), self.assertRaises(ValueError):
                audit["_verify"](changed)

    def test_duplicate_or_missing_cases_fail(self):
        lines = self.files["Accounts.csv"].splitlines(keepends=True)
        for replacement in (lines[:-1], lines[:-1] + [lines[1]]):
            changed = {**self.files, "Accounts.csv": b"".join(replacement)}
            with self.assertRaises(ValueError):
                audit["_count"](changed, self.agreement)

    def test_wrong_calendar_fails(self):
        agreement = deepcopy(self.agreement)
        agreement["comparisons"]["full|binance|0"]["days"] = 122
        with self.assertRaises(ValueError):
            audit["_count"](self.files, agreement)


if __name__ == "__main__":
    unittest.main()
