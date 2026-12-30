"""Exercise edge cases and reconcile the 16 recorded comparisons independently."""
import csv
import json
from collections import defaultdict
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from module import analyze

CASE = ("full", "kucoin", "daily", "0")
FIELDS = ("window", "signal", "mode", "micro")


def sale(source, hour, symbol="ETH", day=1):
    start = f"2025-08-{day:02d}T"
    return dict(zip(FIELDS, CASE), execution=source, symbol=symbol,
                decision=start + f"{hour:02d}:00Z", entry=start + f"{hour+1:02d}:00Z")


def index(rows):
    cases = defaultdict(lambda: ({}, {}))
    for row in rows:
        case = tuple(row[f] for f in FIELDS)
        by_time = cases[case][("kucoin", "binance").index(row["execution"])]
        if row["decision"] in by_time:
            raise ValueError("duplicate sale before dictionary conversion")
        by_time[row["decision"]] = row
    return dict(cases)


def one(*rows):
    return analyze(index(rows))["|".join(CASE)]


class Coverage(unittest.TestCase):
    def test_empty(self):
        self.assertTrue(all(v == 0 for v in analyze({CASE: ({}, {})})["|".join(CASE)].values()))

    def test_single_source(self):
        a = one(sale("binance", 6))
        self.assertEqual((a["binance_only"], a["singletons"], a["paired"]), (1, 1, 0))

    def test_shared_day_different_decisions(self):
        a = one(sale("kucoin", 6), sale("binance", 18))
        self.assertEqual((a["singletons"], a["paired"], a["same_day_without_pair"]), (2, 0, 1))

    def test_exact_match_and_extra_same_day(self):
        a = one(sale("kucoin", 0), sale("binance", 0), sale("kucoin", 18))
        self.assertEqual((a["funded_union"], a["paired"], a["same_day_without_pair"]), (2, 1, 0))

    def test_disjoint_dates(self):
        a = one(sale("kucoin", 18), sale("binance", 0, day=2))
        self.assertEqual((a["entry_days_union"], a["entry_days_intersection"]), (2, 0))

    def test_duplicate_before_index(self):
        with self.assertRaises(ValueError):
            one(sale("kucoin", 0), sale("kucoin", 0))

    def test_conflicting_symbol(self):
        with self.assertRaises(ValueError):
            one(sale("kucoin", 0), sale("binance", 0, "XRP"))

    def test_inconsistent_entry(self):
        with self.assertRaises(ValueError):
            one(sale("kucoin", 0), dict(sale("binance", 0), entry="2025-08-01T02:00Z"))

    def test_inconsistent_index(self):
        with self.assertRaises(ValueError):
            analyze({CASE: ({"wrong": sale("kucoin", 0)}, {})})

    def test_ledger(self):
        with (HERE.parents[2] / "source" / "Sales.csv").open(encoding="utf-8-sig", newline="") as f:
            cases = index(csv.DictReader(f))
        results = json.loads(json.dumps(analyze(cases)))
        self.assertEqual(len(results), 16)
        for case, (k, b) in sorted(cases.items()):
            result = results["|".join(case)]
            dates = defaultdict(set)
            for row in (*k.values(), *b.values()):
                dates[row["entry"][:10]].add(row["execution"])
            overlap = {day for day, sides in dates.items() if len(sides) == 2}
            matches = [d for d in k if d in b and k[d]["entry"] == b[d]["entry"]
                       and k[d]["symbol"] == b[d]["symbol"]]
            paired_days = {k[d]["entry"][:10] for d in matches}
            self.assertEqual(result, dict(
                funded_union=len(k)+len(b)-len(matches), paired=len(matches),
                kucoin_only=len(k)-len(matches), binance_only=len(b)-len(matches),
                singletons=len(k)+len(b)-2*len(matches), entry_days_union=len(dates),
                entry_days_intersection=len(overlap), paired_entry_days=len(paired_days),
                same_day_without_pair=len(overlap-paired_days)))
            print("|".join(case), result["paired"], "/", result["funded_union"],
                  "shared dates without a pair", sorted(overlap-paired_days))


if __name__ == "__main__":
    unittest.main()
