"""Check calendar coverage independently from the archived six-hour review counts."""
import json
import unittest
from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

spec = spec_from_file_location("controls_cross", Path(__file__).with_name("cross.py"))
cross = module_from_spec(spec)
spec.loader.exec_module(cross)


def dates(w):
    start, end = (date.fromisoformat(w[k]).toordinal() for k in ("start", "end"))
    return set(range(start, end))


class CalendarExposure(unittest.TestCase):
    def setUp(self):
        self.result = cross.proof()
        self.windows = self.result["windows"]

    def test_schema(self):
        self.assertEqual(self.result, json.loads(json.dumps(self.result)))
        for w in self.windows:
            self.assertEqual(set(w), {"source", "start", "end", "role", "note"})
            self.assertIn(w["source"], {"kucoin", "binance"})
            self.assertIn(w["role"], {"used", "context"})
            self.assertTrue(dates(w))

    def test_full_dates_and_restart_share_one_end(self):
        for venue in ("binance", "kucoin"):
            windows = [w for w in self.windows if w["source"] == venue and w["role"] == "used"]
            full, restart = sorted(windows, key=lambda w: w["start"])
            self.assertEqual((full["start"], restart["start"]), ("2025-08-01", "2026-08-01"))
            self.assertEqual((full["end"], restart["end"]), ("2026-12-01", "2026-12-01"))
            self.assertEqual(len(dates(full)), 487)
            self.assertEqual(len(dates(restart) & dates(full)), 122)
            self.assertFalse(dates(restart) - dates(full))

    def test_warmup_is_used_but_not_new_scoring(self):
        for venue in ("binance", "kucoin"):
            relevant = [w for w in self.windows if w["source"] == venue]
            first_inputs = [w for w in relevant if w["role"] == "context"]
            self.assertEqual(sorted(w["start"] for w in first_inputs), ["2025-07-25", "2026-07-25"])
            self.assertEqual(sorted(w["end"] for w in first_inputs), ["2025-08-01", "2026-08-01"])
            self.assertTrue(all(len(dates(w)) == 7 for w in first_inputs))
            self.assertEqual(len(set().union(*(dates(w) for w in relevant))), 494)
        self.assertEqual(self.result["unique_scored_days"], 487)
        self.assertEqual(self.result["unique_exposed_days"], 494)

    def test_half_open_context_and_outcome_boundaries(self):
        for context in (w for w in self.windows if w["role"] == "context"):
            used, = (w for w in self.windows if w["role"] == "used"
                     and w["source"] == context["source"] and w["start"] == context["end"])
            self.assertFalse(dates(context) & dates(used))
            self.assertEqual(max(dates(context)) + 1, min(dates(used)))
            self.assertEqual(date.fromordinal(max(dates(used))).isoformat(), "2026-11-30")

    def test_prices_reused_across_four_pairings(self):
        pairs = {(p["signal"], p["execution"]) for p in self.result["pairs"]}
        self.assertEqual(pairs, {("binance", "binance"), ("binance", "kucoin"),
                                 ("kucoin", "binance"), ("kucoin", "kucoin")})
        self.assertEqual(self.result["accounts"], 32)
        self.assertEqual(self.result["new_restart_days"], 0)

    def test_common_times_do_not_mean_identical_nominations(self):
        for label, expected in (("full", (1948, 851, 923)), ("restart", (488, 195, 221))):
            span = self.result["spans"][label]
            self.assertEqual((span["review_times"], span["shared_nominations"],
                              span["nonempty_times"]), expected)

    def test_conflicting_names_do_not_create_new_times(self):
        for label, extra, keys in (("full", 6, 929), ("restart", 1, 222)):
            span = self.result["spans"][label]
            self.assertEqual(span["unique_nominations"], keys)
            self.assertEqual(span["conflicting_times"], extra)
            self.assertEqual(keys - span["nonempty_times"], extra)

    def test_changed_metadata_rejected(self):
        data = cross._metadata()
        data["Choices"]["overlap"]["restart"]["dates"] += 1
        with patch.object(cross, "_metadata", return_value=data), self.assertRaises(ValueError):
            cross.proof()

    def test_unsealed_document_rejected(self):
        with patch.object(Path, "read_bytes", return_value=b"changed"), self.assertRaises(ValueError):
            cross.proof()


if __name__ == "__main__":
    unittest.main()
