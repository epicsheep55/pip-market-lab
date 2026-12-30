"""Recheck only the matched daily sequences. Faults affect in-memory copies only."""
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from runpy import run_path
import unittest


reader = run_path(str(Path(__file__).with_name("audit.py")))


class DailySequence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = reader["_read"]()
        cls.results = reader["proof"]()
        cls.totals = Counter()
        for counts in cls.results.values():
            cls.totals.update(counts)

    def test_matched_cases_only(self):
        self.assertEqual(set(self.results), {
            f"{w}|{f}|{n}" for w in ("full", "restart")
            for f in ("kucoin", "binance") for n in (0, 200)})
        for key, case in self.records.items():
            for rows in case.values():
                for row in rows:
                    self.assertEqual(row["signal"], row["execution"])
                    self.assertEqual(row["mode"], "daily")
                    self.assertEqual(key, "|".join(row[k] for k in ("window", "signal", "micro")))

    def test_reviews_and_busy_nominees(self):
        self.assertEqual(self.totals["reviews"], 9744)
        self.assertEqual(self.totals["busy"], 1922)
        for key, counts in self.results.items():
            self.assertEqual(counts["reviews"], 1948 if key.startswith("full|") else 488)
            covered = ("blank", "busy", "purchases", "refused_close", "refused_open", "late")
            self.assertEqual(counts["reviews"], sum(counts[k] for k in covered))

    def test_one_sale_per_purchase_with_one_hour_delay(self):
        for case in self.records.values():
            events = [r for r in case["Reviews"] if r["status"] == "bought"]
            self.assertEqual(len({r["decision"] for r in events}), len(events))
            for event, sale in zip(events, case["Sales"], strict=True):
                self.assertEqual((event["decision"], event["symbol"]), (sale["decision"], sale["symbol"]))
                expected = datetime.fromisoformat(event["decision"]) + timedelta(hours=1)
                self.assertEqual(expected, datetime.fromisoformat(sale["entry"]))

    def test_stop_and_time_counts(self):
        self.assertEqual(self.totals["sales"], 949)
        self.assertEqual(self.totals["purchases"], 949)
        self.assertEqual(self.totals["timed"], 943)
        self.assertEqual(self.totals["stops"], 6)
        for counts in self.results.values():
            self.assertEqual(counts["timed"] + counts["stops"], counts["purchases"])
            for field in ("duplicate_purchases", "missing", "unresolved", "extensions"):
                self.assertEqual(counts[field], 0)

    def test_equality_is_a_boundary_check_only(self):
        self.assertEqual(self.totals["sale_hour_reviews"], 0)
        self.assertEqual(self.totals["sale_hour_picks"], 0)
        for case in self.records.values():
            for sale in case["Sales"]:
                at = datetime.fromisoformat(sale["exit"])
                self.assertTrue(reader["_busy"](at, at))
                self.assertFalse(reader["_busy"](at + timedelta(hours=1), at))

    def test_open_refusal_is_not_an_unresolved_purchase(self):
        counts = self.results["full|kucoin|200"]
        self.assertEqual(counts["refused_open"], 1)
        self.assertEqual(counts["unresolved"], 0)
        self.assertEqual(counts["sales"], 202)

    def test_omitted_or_repeated_sale_is_rejected(self):
        key = "full|kucoin|0"
        case = self.records[key]
        rows = case["Sales"]
        for altered in (rows[:-1], [rows[0], *rows]):
            with self.assertRaises(ValueError):
                reader["_audit"](key, dict(case, Sales=altered))

    def test_incorrect_sale_annotations_are_rejected(self):
        key = "full|kucoin|0"
        case = self.records[key]
        first, *remaining = case["Sales"]
        for altered in (dict(first, extended="1"), dict(first, reason="stop"),
                        dict(first, entry=first["decision"]), dict(first, exit=first["entry"])):
            with self.assertRaises(ValueError):
                reader["_audit"](key, dict(case, Sales=[altered, *remaining]))

    def test_incorrect_busy_status_is_rejected(self):
        key = "restart|binance|200"
        case = self.records[key]
        rows = case["Reviews"].copy()
        n = next(i for i, row in enumerate(rows) if row["status"] == "busy")
        rows[n] = dict(rows[n], status="bought")
        with self.assertRaises(ValueError):
            reader["_audit"](key, dict(case, Reviews=rows))


if __name__ == "__main__":
    unittest.main()
