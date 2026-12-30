"""Read-only audit challenges. All altered examples remain in memory."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


audit = run_path(str(Path(__file__).with_name("audit.py")))


class TenthRuleTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.html = audit["_page"]()
        cls.raw, cls.review, cls.release = audit["_inputs"]()

    def test_installed_page(self):
        report = audit["proof"](self.model, self.html)
        self.assertEqual(report["issues"], [])
        self.assertEqual(json.loads(json.dumps(report)), report)
        r = report["result"]
        self.assertEqual(r["full"]["counts"], dict(cash=4, passive=4, control=0, no_best=4, no_asset=2,
                                                    extra=2, sales=4, no_month=3))
        self.assertEqual(r["restart"]["counts"], dict(cash=4, passive=4, control=4, no_best=0, no_asset=1,
                                                       extra=2, sales=0, no_month=0))
        self.assertEqual(r["restart"]["ranges"]["no_asset"], ["7.93", "8.0043"])
        self.assertEqual(r["no_asset_exact"]["restart|kucoin|200"], "7.999149103050")
        self.assertEqual(r["reused_restart_sales"], 96)

    def test_shift_between_windows_with_all_eight_keys_present(self):
        first, second = "full,kucoin,0,", "restart,kucoin,0,"
        shifted = self.raw.replace(first, "#,").replace(second, first).replace("#,", second)
        with self.assertRaisesRegex(ValueError, "shifted across released keys"):
            audit["_accounts"](shifted, self.review)

    def test_shifted_fee_and_reordered_table(self):
        first, second = "restart,kucoin,0,", "restart,kucoin,200,"
        shifted = self.raw.replace(first, "#,").replace(second, first).replace("#,", second)
        with self.assertRaisesRegex(ValueError, "shifted across released keys"):
            audit["_accounts"](shifted, self.review)
        header, *body = self.raw.splitlines()
        self.assertEqual(audit["_accounts"](self.raw, self.review),
                         audit["_accounts"]("\n".join([header]+body[::-1]), self.review))

    def test_omission_and_unresolved_account(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            audit["_accounts"]("\n".join(self.raw.splitlines()[:-1]), self.review)
        with self.assertRaisesRegex(ValueError, "unsettled"):
            audit["_accounts"](self.raw.replace("ZEC,0,0,", "ZEC,0,1,", 1), self.review)

    def test_shifted_published_counts_and_ranges(self):
        model = deepcopy(self.model)
        x = model["history"]["47"]
        x["full"]["counts"]["control"] = 4
        x["restart"]["counts"]["no_asset"] = True
        x["restart"]["ranges"]["no_asset"][1] = "8.00"
        self.assertEqual(len(audit["proof"](model, self.html)["issues"]), 3)

    def test_wrong_denominator_and_text(self):
        html = self.html.replace("key==='extra'?t.cases/2", "key==='extra'?t.cases")
        html = html.replace("All 96 sales already", "All 95 sales already")
        self.assertEqual(len(audit["proof"](self.model, html)["issues"]), 2)

    def test_release_mismatch(self):
        cases = audit["_accounts"](self.raw, self.review)
        with self.assertRaisesRegex(ValueError, "release totals"):
            audit["_verify"](cases, self.release | {"restart_reused_sales": 95})


if __name__ == "__main__":
    main()
