"""Independent event sweep and synthetic refusals. Run Python 3.12 -B -I -S."""
from collections import Counter
from datetime import datetime, timedelta
import json
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parent
audit = runpy.run_path(str(HERE / "audit.py"))


def sweep(rows, level, count):
    """Count active intervals between event boundaries instead of enumerating buckets."""
    changes = Counter()
    for row in rows:
        begin, end = (datetime.fromisoformat(row[k]) for k in ("entry", "exit"))
        if level == "busy" or (level == "high" and row["reason"] == "stop"):
            end += timedelta(hours=1)
        changes[begin] += 1
        changes[end] -= 1
    active = union = shared = total = 0
    last = min(changes)
    for moment in sorted(changes):
        hours = (moment-last)//timedelta(hours=1)
        union += hours * (active != 0)
        shared += hours * (active == count)
        total += hours * active
        active += changes[moment]
        last = moment
    return total, union, shared


class Intervals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sales, cls.reviews, cls.accounts, cls.agreement = runpy.run_path(str(HERE.parent / "inputs.py"))["load"]()
        cls.report = audit["proof"](cls.sales, cls.reviews, cls.accounts, cls.agreement)

    def test_event_sweep(self):
        for window, result in self.report["groups"].items():
            rows = [s for s in self.sales if window in ("all",s["window"])]
            for level in ("low", "high", "busy"):
                stats = result[level]
                self.assertEqual(sweep(rows, level, result["accounts"]),
                                 (stats["account_sum"], stats["union"], stats["shared"]))
            counts = Counter((s["entry"],s["exit"]) for s in rows)
            self.assertEqual(len(counts), result["distinct_intervals"])
            self.assertEqual(sum(v == result["accounts"] for v in counts.values()), result["common_intervals"])

    def test_no_fresh_hours_and_partial_overlap(self):
        self.assertEqual(json.loads(json.dumps(self.report, allow_nan=False)), self.report)
        groups = self.report["groups"]
        for level in ("low", "high", "busy"):
            self.assertEqual(groups["all"][level]["union"], groups["full"][level]["union"])
        for level in ("low", "high"):
            result = groups["all"][level]
            self.assertEqual((result["shared"],result["from_common_intervals"],result["shared_other_labels"]),
                             (918, 792, 126))
        self.assertEqual(groups["all"]["distinct_intervals"], 119)
        self.assertEqual(groups["all"]["common_intervals"], 11)

    def test_stop_can_be_in_entry_hour(self):
        spans = audit["_span"](10,10,"stop")
        self.assertEqual(tuple(len(spans[k]) for k in ("low","high","busy")), (0,1,1))

    def test_timed_exit_busy_only(self):
        spans = audit["_span"](10,82,"time")
        self.assertEqual(tuple(len(spans[k]) for k in ("low","high","busy")), (72,72,73))

    def test_each_case_differences(self):
        for totals in self.report["accounts"].values():
            self.assertEqual(totals["busy"]-totals["low"], totals["intervals"])
            self.assertEqual(totals["high"]-totals["low"], totals["stops"])

    def test_bad_interval(self):
        for x, reason in ((9,"stop"), (82,"stop"), (81,"time"), (83,"time"), (10,"unknown")):
            with self.subTest(x=x,reason=reason), self.assertRaises(ValueError):
                audit["_span"](10,x,reason)

    def test_bad_utc_label(self):
        for stamp in ("2025-09-01T01:01Z","2025-09-01T01:00","2025-09-01 01:00Z",None):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                audit["_hour"](stamp)

    def test_duplicate_trade_and_wrong_review(self):
        bad = [self.sales[0], self.sales[0], *self.sales[2:]]
        with self.assertRaises(ValueError):
            audit["proof"](bad,self.reviews,self.accounts,self.agreement)
        bad = [dict(r,status="blank") if r["status"] == "busy" else r for r in self.reviews]
        with self.assertRaises(ValueError):
            audit["proof"](self.sales,bad,self.accounts,self.agreement)

    def test_incomplete_agreement(self):
        with self.assertRaises(ValueError):
            audit["proof"](self.sales,self.reviews,self.accounts,dict(self.agreement, unresolved=1))


if __name__ == "__main__":
    unittest.main()
