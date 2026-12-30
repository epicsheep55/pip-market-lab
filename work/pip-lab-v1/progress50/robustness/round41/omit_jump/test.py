import json
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sample(day, own, peer, symbol="ETH", feed="kucoin", micro="0", phase="00", restart="1"):
    year = 2026 if restart == "1" else 2025
    return dict(feed=feed, micro=micro, phase=phase, restart=restart, symbol=symbol,
                decision=f"{year}-08-{day:02d}T{phase}:00Z", category="matched",
                picked=F(own), peer=F(peer), diff=F(own)-F(peer), peer_net="ignored rounded field")


def cell(rows, key="full|kucoin|0|00|all"):
    return json.loads(json.dumps(analyze(rows), allow_nan=False))[key]


class Sensitivity(unittest.TestCase):
    def test_empty_or_singleton(self):
        self.assertEqual(len(analyze([])), 64)
        for group in ([], [sample(1, 1, 0)]):
            x = cell(group)
            self.assertEqual((x["n"], x["both_positive"]), (len(group), 0))
            self.assertIsNone(x["min_diff"])
            self.assertIsNone(x["weakest_picked"])

    def test_positive_on_different_deletions(self):
        x = cell([sample(1, 1, 2), sample(2, -1, -2)])
        self.assertEqual((x["cash_positive"], x["peer_positive"], x["both_positive"]), (1, 1, 0))
        self.assertNotEqual(x["weakest_picked"], x["weakest_diff"])

    def test_zero_and_ties(self):
        rows = [sample(3, 1, 1), sample(1, 1, 1), sample(2, -1, -1)]
        x = cell(rows)
        self.assertEqual((x["min_picked"], x["max_picked"], x["max_diff"]), ("0", "1", "0"))
        self.assertEqual((x["cash_positive"], x["peer_positive"]), (1, 0))
        self.assertEqual(x["weakest_picked"], rows[1]["decision"])
        self.assertEqual(x, cell(rows[::-1]))

    def test_tiny_exact_gap(self):
        x = cell([sample(1, F(1, 3), 0), sample(2, F(2, 3), F(2, 3)-F(1, 10**30))])
        self.assertEqual(x["both_positive"], 2)
        self.assertEqual(x["min_diff"], str(F(1, 10**30)))

    def test_unmatched_excluded(self):
        excluded = dict(sample(3, 100, 1), category="sole", picked=None, peer=None, diff=None)
        rows = [sample(1, 1, 0), sample(2, 2, 0)]
        self.assertEqual(cell(rows), cell(rows + [excluded]))

    def test_all_cells_rebuilt_directly(self):
        rows = []
        for f, m, p in product(("kucoin", "binance"), ("0", "200"), ("00", "06", "12", "18")):
            for i in range(1, 7):
                rows.append(sample(i, F(i-3, 17), F((i % 3)-1, 11), "ZEC" if i == 4 else "SOL",
                                   f, m, p, "1" if i >= 3 else "0"))
        result = analyze(rows)
        self.assertEqual(len(result), 64)
        for key, x in result.items():
            w, f, m, p, c = key.split("|")
            group = [r for r in rows if r["feed"] == f and r["micro"] == m and r["phase"] == p
                     and (w == "full" or r["restart"] == "1") and (c == "all" or r["symbol"] != "ZEC")]
            remaining = []
            for skip in group:
                others = [r for r in group if r is not skip]
                a = sum(r["picked"] for r in others) / len(others)
                b = sum(r["peer"] for r in others) / len(others)
                remaining.append((a, a-b, skip["decision"]))
            self.assertEqual(x["n"], len(group))
            self.assertEqual(x["cash_positive"], sum(a > 0 for a, b, d in remaining))
            self.assertEqual(x["peer_positive"], sum(b > 0 for a, b, d in remaining))
            self.assertEqual(x["both_positive"], sum(a > 0 and b > 0 for a, b, d in remaining))
            for j, label in enumerate(("picked", "diff")):
                worst, date = min((r[j], r[2]) for r in remaining)
                self.assertEqual(x["weakest_" + label], date)
                self.assertEqual(x["min_" + label], str(worst))
                self.assertEqual(x["max_" + label], str(max(r[j] for r in remaining)))

    def test_invalid_or_missing(self):
        original = sample(1, 1, 0)
        with self.assertRaises(ValueError):
            analyze([original, original])
        for k, bad in (("missing", "1"), ("unresolved", "1"), ("diff", F(2)), ("peer", 0.0),
                       ("category", "missing"), ("phase", "02")):
            with self.subTest(field=k), self.assertRaises(ValueError):
                analyze([dict(original, **{k: bad})])


if __name__ == "__main__":
    unittest.main()
