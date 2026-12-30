"""Python 3.12 -B -I -S test_audit.py. Faults affect in-memory copies only."""
from decimal import Decimal as D, localcontext
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("account_audit_39", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class AccountAudit(unittest.TestCase):
    def test_only_six_pinned_pairs(self):
        expected = {f"ideas/round{n}/{file}" for n in (25,27,29,31,35,37) for file in ("Plan.md","Accounts.csv")}
        seen = set()
        original = Path.read_bytes
        def tracked(path):
            key = path.relative_to(audit.ROOT).as_posix()
            self.assertIn(key, expected)
            seen.add(key)
            return original(path)
        with patch.object(Path, "read_bytes", tracked):
            p = audit.proof()
        self.assertEqual(seen, expected)
        self.assertEqual(p, json.loads(json.dumps(p, allow_nan=False)))

    def test_denominators_and_terms(self):
        p = audit.proof()
        self.assertEqual((p["settled"], p["matched_control_pairs"], p["passive_differences_checked"]), (48,8,4))
        self.assertEqual(p["rows_per_extra_micro_usd_per_side"], {"0":24,"200":24})
        self.assertEqual([p[k] for k in ("missing", "unresolved", "residuals")], [0,0,0])
        self.assertEqual(p["terms_usd"]["minimum_principal"], "0.42")
        self.assertEqual(D(p["terms_usd"]["extra_each_way"][1]), D(200)/1_000_000)
        self.assertTrue(all(v["rows"] == 24 for v in p["by_window"].values()))

    def test_gross_cost_and_removal_denominators(self):
        f = audit.proof()["by_window"]["full"]
        self.assertEqual([f[k] for k in ("positive_gross","above_start","above_daily","above_passive",
                            "at_least_100","no_best_above_start","no_asset_above_start")], [20,18,0,20,20,15,0])
        r = audit.proof()["by_window"]["restart"]
        self.assertEqual((r["above_start"], r["above_passive"], r["no_positive_sale"]), (0,0,2))

    def test_exact_wins_before_display_rounding(self):
        p = audit.proof()
        r = p["by_window"]["restart"]
        self.assertEqual((r["above_daily"], r["above_daily_rounded"]), (17,16))
        hidden = p["hidden_daily_differences"]
        self.assertEqual(len(hidden), 3)
        winner, = (row for row in hidden if D(row["cash"]) > D(row["daily"]))
        self.assertEqual((winner["round"], winner["feed"], winner["micro"], winner["displayed"]),
                         (35,"binance",0,"7.75"))
        with localcontext() as ctx:
            ctx.prec = 4
            self.assertEqual(p, audit.proof())

    def test_unsettled_or_tiny_residual_withheld(self):
        row = audit._grid(25)["full","kucoin","200"]
        for field, value in (("missing",1),("unresolved",1),("problem","gap"),("outstanding_debit",D("0.01")),
                             ("remaining_cash",D(8)),("gross", row["gross"] + D("0.000000000001"))):
            self.assertRaises(ValueError, audit._settled, dict(row, **{field:value}))

    def test_fees_are_per_side(self):
        row = audit._grid(27)["full","kucoin","200"]
        too_low = row["sales"] * (D("0.0002") + D("0.42") * D("0.001"))
        with self.assertRaisesRegex(ValueError, "Cost below"):
            audit._settled(dict(row, cost=too_low))

    def test_invalid_removals_withheld(self):
        row = audit._grid(25)["full","kucoin","0"]
        for change in (dict(no_best=row["cash"]), dict(top=""), dict(no_zec=row["cash"])):
            self.assertRaises(ValueError, audit._settled, dict(row, **change))
        zero = audit._grid(31)["restart","kucoin","0"]
        self.assertRaises(ValueError, audit._settled, dict(zero, no_best=zero["cash"]-D("0.0001")))

    def test_missing_duplicate_or_spurious_key_withheld(self):
        actual = audit._read(25, "Accounts.csv").splitlines()
        read = audit._read
        for lines in (actual[:-1], actual+[actual[-1]], actual[:1]+[actual[1].replace(",0,",",310,",1)]+actual[2:]):
            def edited(n, name):
                return "\n".join(lines) if name == "Accounts.csv" else read(n, name)
            with patch.object(audit, "_read", edited):
                self.assertRaises(ValueError, audit._grid, 25)

    def test_nonmatching_control_withheld(self):
        grids = {n:audit._grid(n) for n in audit.PINS}
        grids[37]["restart","binance","200"]["control"] += D("0.000000000001")
        self.assertRaisesRegex(ValueError, "Mismatched control", audit._compare, grids)

    def test_changed_input_withheld(self):
        with patch.object(Path, "read_bytes", return_value=b""):
            self.assertRaisesRegex(ValueError, "Changed source", audit.proof)


if __name__ == "__main__":
    unittest.main()
