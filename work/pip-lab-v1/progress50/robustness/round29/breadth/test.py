"""Synthetic checks only, including an exhaustive small schedule comparison."""
import json
from datetime import datetime, timedelta
from itertools import combinations
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def lot(hour, end, symbol="ETH"):
    def stamp(offset):
        return (datetime(2026, 8, 1) + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:%MZ")
    return dict(decision=stamp(hour), entry=stamp(hour+1), exit=stamp(end), symbol=symbol,
                reason="time" if end-hour == 25 else "stop")


def counts(rows, window="restart"):
    case = (window, "kucoin", "0")
    return analyze({case: rows})["|".join(case)]


def exhaustive(rows):
    ordered = sorted(rows, key=lambda r: r["decision"])
    for n in range(len(rows), -1, -1):
        for subset in combinations(ordered, n):
            if all(a["exit"] < b["decision"] for a, b in zip(subset, subset[1:])):
                return n


class MaximumCount(unittest.TestCase):
    def test_all_empty_cells_and_calendar(self):
        inputs = {(w, f, m): [] for w in ("full", "restart")
                  for f in ("binance", "kucoin") for m in ("0", "200")}
        out = json.loads(json.dumps(analyze(inputs)))
        self.assertEqual(len(out), 8)
        for key, value in out.items():
            self.assertEqual((value["count"], value["count_no_zec"]), (0, 0))
            self.assertEqual((value["day_slots"], value["unstopped_grid_cap"]),
                             (487, 389) if key.startswith("full") else (122, 97))

    def test_exit_hour_decision_excluded_even_if_entry_later(self):
        self.assertEqual(counts([lot(0, 6), lot(6, 31)])["count"], 1)

    def test_first_later_decision_included(self):
        self.assertEqual(counts([lot(0, 5), lot(6, 31)])["count"], 2)

    def test_faster_stop_beats_first_decision(self):
        self.assertEqual(counts([lot(12, 37), lot(0, 25), lot(6, 11)])["count"], 2)

    def test_remove_zec_before_scheduling(self):
        r = counts([lot(0, 25), lot(6, 11, "ZEC"), lot(12, 37)])
        self.assertEqual((r["count"], r["count_no_zec"]), (2, 1))

    def test_removal_can_reopen_alternative(self):
        r = counts([lot(0, 25), lot(6, 11, "ZEC"), lot(30, 55)])
        self.assertEqual((r["count"], r["count_no_zec"]), (2, 2))

    def test_stops_can_exceed_calendar_benchmarks(self):
        r = counts([lot(i, i+5) for i in range(0, 122*24-25, 6)])
        self.assertEqual(r["count"], 484)
        self.assertGreater(r["count"], max(r["day_slots"], r["unstopped_grid_cap"]))

    def test_no_stop_grid(self):
        r = counts([lot(i, i+25) for i in range(0, 122*24-25, 6)])
        self.assertEqual(r["count"], r["unstopped_grid_cap"])

    def test_reversed_interval_rejected(self):
        with self.assertRaises(ValueError):
            counts([lot(6, 5)])

    def test_all_256_subsets(self):
        pool = [lot(0, 25), lot(6, 12, "ZEC"), lot(12, 17), lot(18, 30),
                lot(24, 30, "ZEC"), lot(30, 55), lot(36, 41), lot(42, 67, "ZEC")]
        for n in range(len(pool)+1):
            for rows in combinations(pool, n):
                result = counts(rows[::-1])
                self.assertEqual(result["count"], exhaustive(rows))
                self.assertEqual(result["count_no_zec"],
                                 exhaustive([r for r in rows if r["symbol"] != "ZEC"]))


if __name__ == "__main__":
    unittest.main()
