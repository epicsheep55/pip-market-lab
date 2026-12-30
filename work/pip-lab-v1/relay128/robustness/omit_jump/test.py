"""Compare the membership sweep with an exhaustive synthetic hourly scan."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def example(points, window="restart", override=None):
    key = ("24", window, "kucoin", "0")
    start = datetime(2025 if window == "full" else 2026, 8, 1, tzinfo=timezone.utc)
    hours = 24*(487 if window == "full" else 122)
    stamp = lambda t: (start + timedelta(hours=t)).strftime("%Y-%m-%dT%H:00Z")
    rows = [dict(exit=stamp(t), net=x, debit=".5", credit=str(D(".5")+D(x))) for t, x in points]
    cash = str(8 + sum(D(x) for t, x in points))
    case = dict(sales=rows, account=dict(sales=str(len(rows)), missing="0", unresolved="0"), cash=cash)
    samples = [tuple(i for i, (t, _) in enumerate(points) if s <= t < s+168)
               for s in range(hours-167)]
    totals = [sum((D(points[k][1]) for k in sample), D(0)) for sample in samples]
    maximum = max(totals)
    winners = [i for i, total in enumerate(totals) if total == maximum]
    best = dict(start=stamp(winners[0]), end=stamp(winners[0]+168), net=str(maximum),
                count=len(samples[winners[0]]), ties=len(winners))
    if override:
        best.update(override)
    result = json.loads(json.dumps(analyze({key: case}, {key: best})))["|".join(key)]
    expected = dict(windows=len(samples), empty=samples.count(()), one=sum(len(x)==1 for x in samples),
                    distinct_sets=len(set(samples)), best_sets=len({samples[i] for i in winners}),
                    best_starts=len(winners), memberships=sum(map(len, samples)),
                    first_edge=0 in winners, last_edge=len(samples)-1 in winners,
                    first_best=stamp(winners[0]), last_best=stamp(winners[-1]))
    for field, value in expected.items():
        if result[field] != value:
            raise AssertionError((field, result[field], value))
    return result


class Sparse(unittest.TestCase):
    def test_first_and_last_hour(self):
        x = example([(0, ".02"), (2927, ".02")])
        self.assertTrue(x["first_edge"] and x["last_edge"])
        self.assertEqual((x["best_starts"], x["best_sets"], x["longest_gap_hours"]), (2, 2, 2926))

    def test_exactly_168_apart(self):
        x = example([(0, ".1"), (168, ".1")])
        self.assertEqual((x["first_count"], x["multiple"], x["best_starts"], x["best_sets"]),
                         (1, 0, 169, 2))
        self.assertEqual(D(x["first_net"]), D(".1"))

    def test_167_apart(self):
        x = example([(0, ".1"), (167, ".1")])
        self.assertEqual((x["best_starts"], x["first_count"], x["best_sets"]), (1, 2, 1))

    def test_empty_both_calendars(self):
        for window, n in (("full", 11521), ("restart", 2761)):
            x = example([], window)
            self.assertEqual((x["empty"], x["best_starts"], x["best_sets"]), (n, n, 1))
            self.assertFalse(x["positive"])

    def test_loss_separates_identical_empty_sets(self):
        x = example([(600, "-.1")])
        self.assertEqual((x["one"], x["best_sets"], x["best_starts"]), (168, 1, 2761-168))
        self.assertFalse(x["positive"])

    def test_loss_only_no_empty_windows(self):
        x = example([(t, "-.01") for t in range(100, 2928, 150)])
        self.assertEqual(x["empty"], 0)
        self.assertLess(D(x["first_net"]), 0)
        self.assertFalse(x["positive"])

    def test_same_best_set_repeated(self):
        x = example([(720, ".000000000001")])
        self.assertEqual((x["best_starts"], x["best_sets"], x["repeated_best_starts"]), (168, 1, 167))

    def test_multiple_counts_for_distinct_tie(self):
        x = example([(400, ".1"), (900, ".04"), (960, ".06")])
        self.assertEqual((x["best_sets"], x["best_min_sales"], x["best_max_sales"]), (2, 1, 2))

    def test_wrong_maximum_or_latest_tie_rejected(self):
        for change in (dict(ties=1), dict(net=".2"), dict(count=2),
                       dict(start="2026-08-17T16:00Z", end="2026-08-24T16:00Z")):
            with self.assertRaises(ValueError):
                example([(400, ".1")], override=change)


if __name__ == "__main__":
    unittest.main()
