"""Python 3.12 -B -I -S test_audit.py. No study execution or direct file reads."""
import json
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parent
audit = runpy.run_path(str(HERE/"audit.py"))
proof = audit["proof"]


class FeeIntersections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = runpy.run_path(str(HERE.parent/"inputs.py"))["load"]()
        cls.result = proof(*cls.data)

    def test_paired_intersections_and_extras(self):
        cases = self.result["comparisons"]
        self.assertEqual(len(cases),4)
        for case, n, m in (("full|kucoin",91,68),("full|binance",89,71),
                           ("restart|kucoin",14,5),("restart|binance",16,8)):
            counts = cases[case]["counts"]
            for level in counts:
                common = n if level in ("choice","path") else (0 if level=="cash_flow" else m)
                self.assertEqual(counts[level],dict(common=common,only_0=n-common,only_200=n-common))
        self.assertEqual(self.result,json.loads(json.dumps(self.result,allow_nan=False)))

    def test_first_slot_first_sale_first_differences(self):
        dates = {"full|kucoin":"2025-08-04T00:00Z","full|binance":"2025-08-11T06:00Z",
                 "restart|kucoin":"2026-08-17T06:00Z","restart|binance":"2026-09-01T06:00Z"}
        for key,case in self.result["comparisons"].items():
            d = case["first_difference"]
            for name in ("review","status","symbol","choice","path","price"):
                self.assertIsNone(d[name])
            self.assertEqual(d["units"],dates[key])
            self.assertEqual(d["net"],case["first_funded_decision"]["0"])
            self.assertLess(case["first_review"],d["net"])
            self.assertLess(d["net"],case["first_sale"]["0"])

    def test_decimal_identity_normalized_and_settled_excluded(self):
        sale = self.data[0][0]
        altered = dict(sale, units=sale["units"]+"0", buy=sale["buy"]+"0", settled="1.0")
        self.assertEqual(audit["_keys"](sale),audit["_keys"](altered))

    def test_distinguish_price_from_lot(self):
        row = self.data[0][0]
        key = row["decision"]
        slots = {key:("bought",row["symbol"])}
        l = {key:audit["_keys"](row)}
        r = {key:audit["_keys"](dict(row,buy="4.1"))}
        diff = audit["_compare"](slots,slots,l,r)["first_difference"]
        self.assertEqual(diff["price"],key)
        self.assertIsNone(diff["units"])
        self.assertIsNone(diff["closed_lot"])

    def test_review_order_and_refusal(self):
        sales, reviews, accounts, agreement = self.data
        self.assertRaises(ValueError,proof,sales,reviews[1:2]+reviews[:1]+reviews[2:],accounts,agreement)
        i = next(i for i,r in enumerate(reviews) if r["status"]=="bought")
        changed = reviews.copy()
        changed[i] = dict(changed[i],status="close")
        self.assertRaisesRegex(ValueError,"funded choice",proof,sales,changed,accounts,agreement)

    def test_duplicate_missing_or_reordered_sale(self):
        sales, reviews, accounts, agreement = self.data
        for altered in (sales[:-1],sales[:1]+sales[:1]+sales[2:],sales[1:2]+sales[:1]+sales[2:]):
            self.assertRaises(ValueError,proof,altered,reviews,accounts,agreement)

    def test_invalid_flow_or_unresolved_account(self):
        sales, reviews, accounts, agreement = self.data
        for name,x in (("credit","0"),("settled","8"),("net","1.75"),("units","0"),("buy","NaN")):
            self.assertRaises(ValueError,proof,[dict(sales[0],**{name:x})]+sales[1:],reviews,accounts,agreement)
        self.assertRaises(ValueError,proof,sales,reviews,[dict(accounts[0],unresolved="1")]+accounts[1:],agreement)

    def test_mismatched_study_or_coverage(self):
        for change in (dict(study="different"),dict(hold_hours=24),dict(missing=1),dict(entry_delay_hours=0)):
            self.assertRaises(ValueError,proof,*self.data[:3],dict(self.data[3],**change))


if __name__=="__main__":
    unittest.main()
