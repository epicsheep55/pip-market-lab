"""Challenge the four cross-feed comparisons without repricing any record."""
import json
import runpy
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
AUDIT = runpy.run_path(str(HERE / "audit.py"))


class CrossFeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = runpy.run_path(str(HERE.parent / "inputs.py"))["load"]()
        cls.results = AUDIT["proof"](*cls.inputs)

    def test_match_levels_and_one_sided_extras(self):
        self.assertEqual(set(self.results), {"full|0", "full|200", "restart|0", "restart|200"})
        self.assertEqual(self.results, json.loads(json.dumps(self.results, allow_nan=False)))
        for case, row in self.results.items():
            full = case.startswith("full")
            fees = case.endswith("|200")
            bought, closed = ((54, 53) if fees else (55, 54)) if full else ((7, 7) if fees else (9, 9))
            both = {"decision": 62, "choice": 60, "interval": 61, "exit": 61, "path": 59} if full else {
                name: 11 for name in ("decision", "choice", "interval", "exit", "path")
            }
            both.update(purchased_lot=bought, closed_lot=closed, priced_lot=1, flow=1,
                        review=1948 if full else 488)
            for name, n in both.items():
                with self.subTest(case=case, name=name):
                    k, b = (n, n) if name == "review" else ((91, 89) if full else (14, 16))
                    self.assertEqual(row["counts"][name], dict(both=n, kucoin_only=k-n, binance_only=b-n))
                    self.assertEqual(row["with_feed"][name], dict(both=0, kucoin_only=k, binance_only=b))

    def test_full_blank_and_refusal_precede_different_funded_symbols(self):
        for fee in ("0", "200"):
            row = self.results["full|" + fee]
            self.assertEqual(row["first_slot"], "2025-08-01T00:00Z")
            d = row["differences"]
            self.assertEqual(d["review"]["first"], {
                "decision": "2025-08-03T18:00Z", "kucoin": {"symbol": "", "status": "blank"},
                "binance": {"symbol": "TAO", "status": "close"},
            })
            self.assertEqual(d["symbol_at_common_time"]["count"], 2)
            self.assertEqual(d["funded_choice"]["first"], {
                "decision": "2025-08-04T00:00Z", "kucoin": {"symbol": "XRP"}, "binance": {"symbol": "ETH"},
            })
            self.assertEqual(row["first_sale"]["kucoin"]["exit"], "2025-08-07T01:00Z")
            self.assertIsNone(d["funded_time"]["first"]["kucoin"])
            self.assertEqual(d["funded_time"]["first"]["decision"], "2025-08-22T18:00Z")

    def test_exit_labels_and_units_do_not_stand_in_for_prices(self):
        for fee in ("0", "200"):
            d = self.results["full|" + fee]["differences"]
            path = d["path_at_common_choice"]
            self.assertEqual(path["count"], 1)
            self.assertEqual(path["first"]["decision"], "2025-10-08T18:00Z")
            self.assertEqual(path["first"]["kucoin"]["exit"], "2025-10-11T19:00Z")
            self.assertEqual(path["first"]["binance"]["exit"], "2025-10-10T21:00Z")
            self.assertEqual(path["first"]["binance"]["reason"], "stop")
            self.assertEqual(d["units_at_common_choice"]["count"], 5 if fee == "0" else 6)
            self.assertEqual(d["prices_at_common_choice"]["count"], 59)
            self.assertEqual(d["net_at_common_choice"]["count"], 59)
            self.assertEqual(d["net_at_common_priced_lot"], {"count": 0, "first": None})

    def test_restart_price_and_net_differ_before_the_funded_schedule(self):
        for fee in ("0", "200"):
            d = self.results["restart|" + fee]["differences"]
            for field in ("symbol_at_common_time", "path_at_common_choice", "exit_at_common_choice"):
                self.assertEqual(d[field], {"count": 0, "first": None})
            self.assertEqual(d["funded_choice"]["first"]["decision"], "2026-08-12T12:00Z")
            for field in ("paid_flow", "prices_at_common_closed_lot", "net_at_common_choice"):
                self.assertEqual(d[field]["first"]["decision"], "2026-08-06T00:00Z")
            self.assertNotEqual(d["paid_flow"]["first"]["kucoin"]["net"],
                                d["paid_flow"]["first"]["binance"]["net"])

    def test_same_flow_recurs_in_overlapping_history(self):
        for case, row in self.results.items():
            flow, = row["shared_flows_ignoring_feed"]
            self.assertEqual((flow["decision"], flow["symbol"]), ("2026-08-02T18:00Z", "SOL"))
            self.assertEqual(flow["net"], "0.00529528" if case.endswith("|0") else "0.00489528")
            self.assertNotIn("settled", flow)

    def test_exact_decimals_exclude_running_cash(self):
        sale = self.inputs[0][0]
        key = lambda row: AUDIT["_key"](row, AUDIT["FLOW"])
        self.assertEqual(key(sale), key(dict(sale, net=sale["net"] + "0", settled="0")))
        self.assertNotEqual(key(sale), key(dict(sale, net=sale["net"] + "000000000001")))

    def test_changed_records_or_seal_stop_proof(self):
        s, r, a, g = self.inputs
        for args in ((s[:-1], r, a, g), ([s[1], *s[1:]], r, a, g),
                     (s, [dict(r[0], status="bought"), *r[1:]], a, g),
                     (s, r, [dict(a[0], sales="100"), *a[1:]], g),
                     (s, r, a, dict(g, missing=1))):
            with self.assertRaises(ValueError):
                AUDIT["proof"](*args)

    def test_unchanged_totals_cannot_hide_reused_slot_or_swapped_symbol(self):
        s, r, a, g = self.inputs
        key = "full", "kucoin", "0"
        with self.assertRaisesRegex(ValueError, "review"):
            AUDIT["_index"](s, [dict(r[0], decision=r[1]["decision"]), *r[1:]], a, g, key)
        with self.assertRaisesRegex(ValueError, "purchases"):
            AUDIT["_index"]([dict(s[0], symbol="ETH"), *s[1:]], r, a, g, key)


if __name__ == "__main__":
    unittest.main()
