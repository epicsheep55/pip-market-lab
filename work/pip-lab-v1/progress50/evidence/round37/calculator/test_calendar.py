"""Calendar and sealed-metadata tests. No market bars are accessed."""
from datetime import date, timedelta
import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


calendar = run_path(str(Path(__file__).with_name("calendar.py")))


class CalendarTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = calendar["proof"]()
        cls.windows = cls.report["windows"]

    def roles(self, source, stamp):
        return {x["role"] for x in self.windows if x["source"] == source and x["start"] <= stamp < x["end"]}

    def test_exclusive_ends_and_horizon(self):
        self.assertEqual(self.roles("binance", "2024-07-01"), {"context"})
        self.assertEqual(self.roles("binance", "2024-07-08"), {"used"})
        self.assertEqual(self.roles("binance", "2026-11-30"), {"used"})
        self.assertFalse(self.roles("binance", "2026-12-01"))
        self.assertEqual(self.roles("kucoin", "2026-12-27"), {"used"})
        self.assertFalse(self.roles("kucoin", "2026-12-28"))

    def test_transfer_gap_was_previously_studied_on_binance(self):
        for i in range(7):
            day = (date(2025, 7, 25) + timedelta(days=i)).isoformat()
            self.assertEqual(self.roles("binance", day), {"context", "used"})
            self.assertEqual(self.roles("kucoin", day), {"context"})
        self.assertFalse(self.roles("kucoin", "2025-07-24"))
        for source in ("kucoin", "binance"):
            self.assertEqual(self.roles(source, "2025-08-01"), {"used"})
            self.assertEqual(self.roles(source, "2026-07-25"), {"context", "used"})

    def test_utc_dates_and_no_reservations(self):
        self.assertEqual(json.loads(json.dumps(self.report)), self.report)
        for row in self.windows:
            self.assertEqual(set(row), {"source", "start", "end", "role", "note"})
            self.assertIn(row["source"], ("binance", "kucoin"))
            self.assertIn(row["role"], ("used", "context"))
            span = date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])
            self.assertGreater(span.days, 0)
            if row["role"] == "context":
                self.assertEqual(span, timedelta(hours=168))
        for seconds in (True, 0.0, 1, 1754006400 - 3600):
            with self.assertRaises(ValueError):
                calendar["_day"](seconds)

    def test_reset_and_shared_windows_overlap(self):
        for metric, expected in (("early_days", 382), ("transfer_gap_days", 7), ("shared_days", 487),
                                 ("full_days", 514), ("restart_days", 149)):
            self.assertEqual(self.report[metric], expected)
        observed = {}
        for row in self.windows:
            if row["role"] != "used":
                continue
            begin, finish = (date.fromisoformat(row[k]) for k in ("start", "end"))
            days = observed.setdefault(row["source"], set())
            days.update(range(begin.toordinal(), finish.toordinal()))
        self.assertEqual(len(observed["kucoin"]), 514)
        self.assertEqual(len(observed["binance"]), 382 + 7 + 487)
        self.assertEqual(len(observed["kucoin"] & observed["binance"]), 487)

    def test_changed_seal_and_shifted_calendars(self):
        meta = calendar["_load"]()
        meta["transfer/Receipt.json"]["sealed"] = "0"*64
        with self.assertRaisesRegex(ValueError, "seal"):
            calendar["_derive"](meta)
        for period in ("early", "shared_a", "shared_b"):
            with self.subTest(period=period):
                meta = calendar["_load"]()
                meta["transfer/Sealed.json"]["clock"][period][1] += 86400
                with self.assertRaises(ValueError):
                    calendar["_derive"](meta)


if __name__ == "__main__":
    main()
