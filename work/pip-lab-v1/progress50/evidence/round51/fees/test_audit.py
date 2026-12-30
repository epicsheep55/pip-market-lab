"""Python 3.12 -B -I -S test_audit.py. Aggregate data and static HTML only."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("fee_review_51", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class CostReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (audit.ROOT/"outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if sha256(raw).hexdigest()!=audit.PAGE:
            raise ValueError("Only the approved page may be tested")
        cls.html = raw.decode("utf-8")
        cls.model = json.JSONDecoder().raw_decode(cls.html.split("const model=",1)[1])[0]
        cls.text = audit._read("Accounts.csv")

    def test_separate_stress_no_credit(self):
        p = audit.proof(self.model,self.html)
        self.assertEqual(p["issues"],[])
        self.assertFalse(p["referenced"] or p["live_authority"] or p["fresh_trades"])
        self.assertEqual(p["accounts"],dict(accounts=16,sales=1191,reviews=19488,stops=8))
        self.assertEqual(p["sales_by_micro_usd_per_side"],{"0":339,"200":339,"600":339,"30000":174})
        self.assertEqual((p["controls"]["accounts"],p["controls"]["sales"]),(8,678))
        self.assertEqual(p,json.loads(json.dumps(p,allow_nan=False)))

    def test_no_rounding_away_small_gain(self):
        rows = audit._accounts(self.text)
        self.assertEqual(rows["restart","binance",600]["cash"],audit.D("8.007062451639000"))
        self.assertLess(rows["restart","binance",600]["no_best"],8)
        self.assertEqual(rows["full","kucoin",600]["fixed"],audit.D(".1776"))
        self.assertEqual(rows["full","binance",30000]["min_possible_debit"],audit.D(".45042"))

    def test_grid_tamper(self):
        lines = self.text.splitlines()
        for bad in (lines[:-1],lines+[lines[1]]):
            self.assertRaises(ValueError,audit._accounts,"\n".join(bad))

    def test_fixed_charge_tamper(self):
        altered = self.text.replace(",0.1776,",",0.01776,",1)
        self.assertRaisesRegex(ValueError,"fixed fee",audit._accounts,altered)

    def test_false_claim_and_mismatched_controls(self):
        rows = audit._accounts(self.text)
        release = json.loads(audit._read("Release.json"))
        self.assertRaises(ValueError,audit._totals,rows,dict(release,fresh_trades=1))
        release["controls"]["sales"] += 1
        self.assertRaisesRegex(ValueError,"Control count",audit._totals,rows,release)

    def test_detached_table_units(self):
        rows = audit._accounts(self.text)
        review = audit._read("Review.md")
        for before,after in (("0.06¢ per side","0.6¢ per side"), ("$8.00706","$8.07060"),
                             ("39 / 38","40 / 38")):
            self.assertRaises(ValueError,audit._tables,review.replace(before,after),rows)

    def test_source_pin_tamper(self):
        with patch.object(Path,"read_bytes",return_value=b"changed"):
            self.assertRaisesRegex(ValueError,"changed PIP-400",audit.proof,self.model,self.html)

    def test_page_claim_would_need_separate_review(self):
        p = audit.proof(self.model,self.html+" PIP-400 ")
        self.assertTrue(p["issues"])
        self.assertEqual(p["fresh_trades"],0)


if __name__=="__main__":
    unittest.main()
