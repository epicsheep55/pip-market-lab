"""Python 3.12 -B -I -S test_watch.py. Only round35 aggregate metadata is read."""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from runpy import run_path
import json
import unittest
from unittest.mock import patch


w = run_path(str(Path(__file__).with_name("watch.py")))


class WatchTests(unittest.TestCase):
    def test_only_published_aggregates_read(self):
        allowed = {"evidence/round35/" + f for f in ("Tests.json", "Evidence.json", "Status.json")}
        self.assertEqual(set(w["SOURCES"]), allowed)
        read = Path.read_bytes
        seen = set()

        def observe(path):
            key = path.relative_to(w["_ROOT"]).as_posix()
            self.assertIn(key, allowed)
            seen.add(key)
            return read(path)

        with patch.object(Path, "read_bytes", observe):
            result = w["proof"]()
        self.assertEqual(seen, allowed)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_strict_utc_endpoints_and_gaps(self):
        result = w["proof"]()
        self.assertEqual(result["observed"], [
            {"start": "2026-12-29T22:22:00Z", "end": "2026-12-29T22:29:00Z"},
            {"start": "2026-12-29T22:32:00Z", "end": "2026-12-29T22:37:00Z"},
            {"start": "2026-12-29T22:42:00Z", "end": "2026-12-29T22:52:00Z"}])
        times = [datetime.strptime(i[k], "%Y-%m-%dT%H:%M:%SZ")
                 for i in result["observed"] for k in ("start", "end")]
        self.assertEqual([(b-a).total_seconds() for a, b in zip(times, times[1:])],
                         [420, 180, 300, 300, 600])
        self.assertIn("end exclusive", result["boundary"])
        self.assertEqual(result["outside_windows"], "unknown")

    def test_no_pooled_counts_or_new_credit(self):
        result = w["proof"]()
        counts = result["counts"]
        self.assertEqual(result["order"], ["discovery", "diagnosis", "impact"])
        self.assertEqual([counts[k]["reviews"] for k in result["order"]], [41, 30, 56])
        self.assertEqual(counts["discovery"]["qualifying"], 0)
        self.assertEqual([counts[k]["guard_50"] for k in ("diagnosis", "impact")], [6, 7])
        self.assertEqual(counts["impact"]["guard_50_markets"], 1)
        self.assertEqual(counts["impact"]["guard_50_repeats"], 6)
        self.assertFalse(result["eligible_as_untouched"])
        self.assertEqual(result["verified_trades"], 0)
        self.assertFalse(result["live_authority"])

    def test_invalid_count_time_or_status_is_rejected(self):
        originals = [w["_read"](w[k]) for k in ("_EVIDENCE", "_STATUS", "_TESTS")]
        for ix, path, key, bad in (
                (0, ("windows", "impact"), "utc", "22:32–22:37"),
                (0, ("windows", "diagnosis"), "guard_50", 7),
                (0, ("windows", "impact"), "guard_50_markets", 7),
                (0, ("windows", "discovery"), "qualifying", False),
                (0, ("windows",), "unexpected", {}),
                (0, ("profile_boundary",), "transferable", True),
                (1, (), "accepted_index", 0), (1, (), "price_pair", True),
                (1, (), "verified_trades", 1), (2, (), "status", "0"*64)):
            docs = deepcopy(originals)
            obj = docs[ix]
            for part in path:
                obj = obj[part]
            obj[key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                w["_summarize"](*docs)

    def test_missing_and_changed_summaries_withheld(self):
        with patch.object(Path, "is_file", return_value=False), self.assertRaises(ValueError):
            w["proof"]()
        with patch.object(Path, "read_bytes", return_value=b"{}"), self.assertRaises(ValueError):
            w["proof"]()


if __name__ == "__main__":
    unittest.main()
