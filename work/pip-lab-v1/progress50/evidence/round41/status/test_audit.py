"""Run with Python 3.12 -B -I -S. Altered rows are invented and kept in memory."""
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from runpy import run_path
import unittest


audit = run_path(str(Path(__file__).resolve().with_name("audit.py")))
picks, review, flags = (audit[k] for k in ("_picks", "_review", "_flags"))
START = datetime(2026, 8, 1, tzinfo=UTC)
END = START + timedelta(hours=12)
TIMES = ["2026-08-01T00:00Z", "2026-08-01T06:00Z"]
NOMINATIONS = [[TIMES[0], "ETH", "BTC"], [TIMES[1], "", ""]]


def sample():
    rows = []
    for window, feed, micro in audit["CASES"]:
        symbol = "ETH" if feed == "kucoin" else "BTC"
        rows.append([window, feed, feed, "daily", micro, TIMES[0], symbol, "close", "first_computed"])
        rows.append([window, feed, feed, "daily", micro, TIMES[1], "", "blank", ""])
    return rows


def check(rows):
    return review(rows, picks(NOMINATIONS, START, END), {"full":START, "restart":START}, END)


class AuditTests(unittest.TestCase):
    def test_sealed_daily_dates_and_counts(self):
        results = audit["proof"]()
        self.assertEqual(json.loads(json.dumps(results)), results)
        self.assertEqual(len(results), 8)
        self.assertEqual(sum(x["reviews"] for x in results.values()), 9744)
        for key, result in results.items():
            full = key.startswith("full|")
            year = "2025" if full else "2026"
            self.assertEqual(result["start"], year + "-08-01T00:00Z")
            self.assertEqual(result["first_history_hour"], year + "-07-25T00:00Z")
            self.assertEqual(result["last_review"], "2026-11-30T18:00Z")
            self.assertEqual(result["end_exclusive"], "2026-12-01T00:00Z")
            self.assertEqual(result["reviews"], 1948 if full else 488)
            self.assertEqual(result["lookback_hours"], 168)
            self.assertEqual(result["gaps"], 0)
            self.assertEqual(result["unique"], result["reviews"])
            self.assertEqual(result["reviews"], result["elected"] + result["blank"])
            self.assertEqual(result["elected"], result["busy"] + result["late"] + result["eligible"])
            self.assertEqual(result["eligible"], result["close"] + result["open"] + result["bought"])

    def test_distinct_feed_choices(self):
        result = check(sample())
        self.assertTrue(all(x["elected"] == x["blank"] == x["eligible"] == 1 for x in result.values()))

    def test_duplicate_reordered_or_missing_picks(self):
        a, b = NOMINATIONS
        for rows in ([a,a], [b,a], [a], [a,b,b], [[TIMES[0],"OTHER",""],b]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                picks(rows, START, END)

    def test_no_repaired_or_inferred_times(self):
        for stamp in (TIMES[1], "2026-08-01T00:01Z", "2026-08-01T00:00:00Z", ""):
            rows = sample()
            rows[0][5] = stamp
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                check(rows)

    def test_duplicate_and_missing_reviews(self):
        rows = sample()
        for altered in (rows[1:], rows[:-1], rows[:-2], [rows[0], *rows], [rows[1],rows[0],*rows[2:]]):
            with self.assertRaises(ValueError):
                check(altered)

    def test_cannot_replace_matching_daily_case(self):
        for index, value in ((1,"binance"), (2,"binance"), (3,"continuation"), (4,"201")):
            rows = sample()
            rows[0][index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                check(rows)

    def test_ignores_other_modes_and_crossed_feeds(self):
        rows = sample()
        extras = [rows[0][:], rows[0][:]]
        extras[0][2] = "binance"
        extras[1][3] = "continuation"
        self.assertEqual(check(extras + rows), check(rows))

    def test_wrong_elected_coin_or_blank(self):
        for index, replacement in ((0,"BTC"), (0,""), (1,"ETH")):
            rows = sample()
            rows[index][6] = replacement
            with self.subTest(index=index), self.assertRaises(ValueError):
                check(rows)

    def test_invalid_sizing_sources_and_flags(self):
        for args in (("", "busy", ""), ("ETH", "blank", ""), ("ETH", "busy", "first_computed"),
                     ("ETH", "bought", ""), ("ETH", "close", "unknown"), ("ETH", "unknown", "")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                flags(*args)

    def test_eligible_and_unsized_states(self):
        for status in ("close", "open", "bought"):
            for origin in ("first_computed", "first_archive", "first_shared_day"):
                self.assertIsNone(flags("ETH", status, origin))
        for status in ("busy", "late"):
            self.assertIsNone(flags("ETH", status, ""))

    def test_nomination_sources_do_not_merge(self):
        calendar = picks(NOMINATIONS, START, END)
        counts = audit["_overlap"](calendar, START)
        self.assertEqual((counts["dates"], counts["union"], counts["shared"]), (2,2,0))
        self.assertEqual(counts["events"], {"both_blank":1, "conflict":1})


if __name__ == "__main__":
    unittest.main()
