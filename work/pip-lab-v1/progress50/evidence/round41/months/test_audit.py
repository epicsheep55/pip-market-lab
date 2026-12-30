"""Reconcile sealed daily controls and exercise changes on in-memory copies only."""
from decimal import Decimal as D
import json
from pathlib import Path
from runpy import run_path
import unittest

audit = run_path(str(Path(__file__).with_name("audit.py")))
compare = audit["_compare"]


class TestOverlap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = audit["proof"]()
        cls.rows = audit["_groups"]("source/Sales.csv")["restart", "kucoin", "0"]

    def test_four_matched_pairs(self):
        self.assertEqual(json.loads(json.dumps(self.result, allow_nan=False)), self.result)
        pairs = self.result["pairs"]
        self.assertEqual(len(pairs), 4)
        self.assertEqual({(r["feed"], r["micro"]) for r in pairs},
                         {(feed, fee) for feed in ("kucoin", "binance") for fee in (0, 200)})
        for r in pairs:
            for k in ("full_overlap_sales", "restart_sales", "same_purchases", "same_exits",
                      "same_units", "economic_duplicates"):
                self.assertEqual(r[k], 35)
            self.assertEqual(r["same_settled_balance"], 0)
            self.assertEqual(r["changes"], [])

    def test_prior_and_overlap_accounting(self):
        for r in self.result["pairs"]:
            self.assertEqual(r["full_sales"], r["prior_sales"] + r["full_overlap_sales"])
            self.assertEqual(D(r["full_end"]) - D(r["full_start"]), D(r["prior_net"]) + D(r["restart_net"]))
            self.assertEqual(D(r["full_end"]) - D(r["restart_end"]), D(r["full_at_restart"]) - D(r["restart_start"]))
            for segment in ("prior", "full_overlap", "restart"):
                self.assertEqual(D(r[segment+"_gross"]) - D(r[segment+"_cost"]), D(r[segment+"_net"]))
            self.assertGreater(D(r["prior_net"]), 0)
            self.assertLess(D(r["restart_gross"]), 0)
            self.assertEqual(D(r["restart_net"]), D(r["full_overlap_net"]))

    def test_balance_is_not_a_trade_field(self):
        one = self.rows[0]
        changed = dict(one, settled="25")
        matched = compare([one], [changed])
        self.assertEqual((matched["economic_duplicates"], matched["same_settled_balance"]), (1, 0))

    def test_asset_and_entry_both_required(self):
        one = self.rows[0]
        for change in ({"symbol": "other"}, {"entry": self.rows[1]["entry"]}):
            result = compare([one], [dict(one, **change)])
            self.assertEqual(result["same_purchases"], 0)
            self.assertEqual({c[-1] for c in result["changes"]}, {"restart_only", "full_only"})

    def test_changed_fields_detected_at_same_purchase(self):
        one = self.rows[0]
        for key in ("decision", "exit", "reason", "extended") + audit["MONEY"]:
            value = str(D(one[key])+1) if key in audit["MONEY"] else "changed"
            result = compare([one], [dict(one, **{key: value})])
            self.assertEqual(result["economic_duplicates"], 0)
            self.assertEqual(result["same_purchases"], 1)
            self.assertEqual(result["same_units"], int(key != "units"))
            self.assertEqual(result["same_exits"], int(key != "exit"))
            self.assertEqual(result["changes"], [[one["entry"], one["symbol"], key]])

    def test_reject_duplicate_entry_key(self):
        with self.assertRaises(ValueError):
            compare([self.rows[0]] * 2, self.rows)

    def test_reject_missing_or_altered_settlement(self):
        account, = audit["_groups"]("source/Accounts.csv")["restart", "kucoin", "0"]
        for rows in (self.rows[1:], [self.rows[0], dict(self.rows[1], settled="25"), *self.rows[2:]]):
            with self.assertRaises(ValueError):
                audit["_check"](account, rows)


if __name__ == "__main__":
    unittest.main()
