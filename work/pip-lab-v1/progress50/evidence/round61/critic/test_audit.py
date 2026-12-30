"""Test real table bindings and isolated identity-key examples, without trading logic."""
import json
import unittest
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
audit = run_path(str(HERE / "audit.py"))
proof = audit["proof"]
key = audit["key"]


class ArchiveChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = run_path(str(HERE.parent / "inputs.py"))["load"]()
        cls.result = json.loads(json.dumps(proof(*cls.data), allow_nan=False))

    def test_distinct_levels(self):
        scopes = self.result["scopes"]
        fields = "review_slots decision choice interval path purchased closed priced flow exit".split()
        for window, n, independent, by_feed in (
                ("all", 420, [1948,118,120,119,121,156,158,220,358,119],
                 [3896,180,180,180,180,221,221,221,360,180]),
                ("restart", 60, [488,19,19,19,19,34,34,46,58,19],
                 [976,30,30,30,30,47,47,47,60,30])):
            self.assertEqual(scopes[window]["rows"], n)
            self.assertEqual(scopes[window]["global_keys"], dict(zip(fields, independent)))
            self.assertEqual(scopes[window]["with_feed"], dict(zip(fields, by_feed)))
        self.assertEqual(scopes["full"], dict(scopes["all"], rows=360))

    def test_no_false_milestone(self):
        self.assertEqual(self.result["fresh_trades"], 0)
        self.assertEqual(self.result["new_restart_flows"], 0)
        self.assertEqual(self.result["full_cases_at_100"], 0)
        self.assertEqual(self.result["false_passes"], 4)
        self.assertFalse(self.result["live_authority"])
        for label, row in self.result["lineage"].items():
            self.assertEqual(row["misleading_stack"], 105)
            self.assertEqual(row["distinct_flows"], row["full"])
            self.assertEqual(row["different_settled"], row["restart"])
            self.assertEqual(row["full_gap_to_100"], 9 if label.startswith("kucoin") else 11)

    def test_cross_feed_numeric_collision(self):
        same = self.result["same_flow_across_feeds"]
        self.assertEqual(same, [
            dict(decision="2026-08-02T18:00Z", symbol="SOL",
                 cases=["binance|"+rate, "kucoin|"+rate]) for rate in ("0", "200")])
        rows = [r for r in self.data[0] if r["window"] == "full"
                and r["decision"] == same[0]["decision"]]
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({key(r, "priced") for r in rows}), 1)
        self.assertEqual(len({key(r, "flow") for r in rows}), 2)
        self.assertEqual(len({key(r, "flow", True) for r in rows}), 4)

    def test_exact_decimal_identity(self):
        row = self.data[0][0]
        for field in ("units", "buy", "sell", "debit", "credit", "net"):
            alias = dict(row, **{field: row[field]+"0000"})
            delta = dict(row, **{field: row[field]+"0"*23+"1"})
            self.assertEqual(key(row, "flow"), key(alias, "flow"))
            self.assertEqual(float(row[field]), float(delta[field]))
            self.assertNotEqual(key(row, "flow"), key(delta, "flow"))

    def test_reject_spliced_balances_and_sales(self):
        sales, reviews, accounts, agreement = self.data
        copy = list(sales)
        start = next(i for i, r in enumerate(copy) if r["window"] == "restart")
        twin = next(r for r in sales[:start] if key(r, "flow", True) == key(copy[start], "flow", True))
        copy[start] = dict(copy[start], settled=twin["settled"])
        for test in (proof, audit["reconcile"]):
            with self.assertRaises(ValueError):
                test(copy, reviews, accounts, agreement)
        for damaged in (sales[:-1], [sales[1],sales[0]] + sales[2:], sales[:1] + sales[:-1]):
            with self.assertRaises(ValueError):
                proof(damaged, reviews, accounts, agreement)

    def test_reject_promoted_refusal_totals_or_authority(self):
        sales, reviews, accounts, agreement = self.data
        i = next(i for i, r in enumerate(reviews) if r["status"] == "close")
        altered = list(reviews)
        altered[i] = dict(altered[i], status="bought")
        with self.assertRaises(ValueError):
            proof(sales, altered, accounts, agreement)
        with self.assertRaises(ValueError):
            proof(sales, reviews, [dict(accounts[0], sales="105")] + accounts[1:], agreement)
        with self.assertRaises(ValueError):
            proof(sales, reviews, accounts, dict(agreement, accepted_for_live_use=True))


if __name__ == "__main__":
    unittest.main()
