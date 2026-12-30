"""Check slot sets against every compatible schedule of a synthetic example."""
from datetime import datetime, timedelta
from itertools import combinations
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze, supports


def lot(hour, end, symbol="ETH"):
    def stamp(n):
        return (datetime(2025, 8, 31) + timedelta(hours=n)).strftime("%Y-%m-%dT%H:%MZ")
    return dict(decision=stamp(hour), entry=stamp(hour+1), exit=stamp(end), symbol=symbol)


class SlotSupport(unittest.TestCase):
    def test_exhaustive(self):
        rows = [lot(0, 25), lot(6, 12), lot(12, 17, "SOL"), lot(18, 23, "SOL"),
                lot(24, 49), lot(30, 35), lot(36, 42, "SOL"), lot(42, 67, "SOL")]
        checks = 0
        for size in range(len(rows)+1):
            schedules = [s for s in combinations(range(len(rows)), size)
                         if all(rows[a]["exit"] < rows[b]["decision"] for a, b in zip(s, s[1:]))]
            for design in ("count", "ordered"):
                def label(s):
                    return () if design == "count" else tuple(
                        (rows[i]["symbol"], rows[i]["decision"][:7]) for i in s)
                for actual in schedules:
                    selected = [rows[i] for i in actual]
                    valid = [s for s in schedules if label(s) == label(actual)]
                    expect = [sorted({s[j] for s in valid}) for j in range(size)]
                    self.assertEqual(supports(rows, selected, design), expect)
                    r = analyze(rows, selected, design)
                    self.assertEqual(r["forced"], sum(len(l) == 1 for l in expect))
                    self.assertEqual(r["viable"], len(set().union(*valid)))
                    self.assertEqual(r["per_slot"], list(map(len, expect)))
                    checks += 1
        print("Observed schedule and design checks", checks)

    def test_previous_sale_hour_blocks_decision(self):
        rows = [lot(0, 6), lot(6, 10), lot(12, 19)]
        with self.assertRaises(ValueError):
            analyze(rows, rows[:2], "count")

    def test_later_shorter_interval_opens_slot(self):
        rows = [lot(0, 25), lot(6, 11), lot(12, 37)]
        self.assertEqual(supports(rows, rows[1:], "count"), [[1], [2]])

    def test_distinct_support_union(self):
        rows = [lot(0, 5), lot(6, 11), lot(12, 17)]
        result = analyze(rows, rows[:2], "ordered")
        self.assertEqual(result["per_slot"], [2, 2])
        self.assertEqual(result["viable"], 3)
        self.assertEqual(result["forced_slots"], [])

    def test_month_comes_from_decision(self):
        rows = [lot(18, 43), lot(24, 49)]
        self.assertEqual(supports(rows, rows[:1], "ordered"), [[0]])

    def test_missing_decision(self):
        with self.assertRaises(ValueError):
            analyze([lot(0, 25)], [lot(6, 31)], "count")

    def test_altered_symbol(self):
        with self.assertRaises(ValueError):
            analyze([lot(0, 25)], [lot(0, 25, "SOL")], "ordered")

    def test_duplicate_decision(self):
        with self.assertRaises(ValueError):
            analyze([lot(0, 25), lot(0, 25)], [lot(0, 25)], "count")

    def test_unsupported_design(self):
        with self.assertRaises(ValueError):
            analyze([], [], "unknown")


if __name__ == "__main__":
    unittest.main()
