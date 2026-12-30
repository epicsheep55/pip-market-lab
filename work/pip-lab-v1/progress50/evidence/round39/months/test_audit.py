"""Plan-only checks. Mutated examples are in memory."""
from datetime import date, timedelta
import json
from pathlib import Path
from runpy import run_path
import unittest

audit = run_path(str(Path(__file__).with_name("audit.py")))
calendar = audit["_calendar"]


def inputs(n):
    path = f"ideas/round{n}/"
    return audit["_read"](path + "Plan.md"), json.loads(audit["_read"](path + "Freeze.json"))


class AuditTest(unittest.TestCase):
    def test_allowed_sources_only(self):
        self.assertEqual(set(audit["SOURCES"]), {f"ideas/round{n}/{file}" for n in (25, 27, 29, 31, 35, 37)
                                                for file in ("Plan.md", "Freeze.json")})

    def test_all_dates_and_shared_days_by_enumeration(self):
        result = audit["proof"]()
        self.assertEqual(json.loads(json.dumps(result)), result)
        days = {}
        for kind, year, count in (("full", 2025, 487), ("restart", 2026, 122)):
            row = result[kind]
            self.assertEqual(row, dict(start=f"{year}-08-01", end="2026-12-01", days=count))
            days[kind] = {date(year, 8, 1)+timedelta(i) for i in range(count)}
            self.assertEqual(max(days[kind]), date(2026, 11, 30))
        self.assertEqual(len(days["full"] & days["restart"]), result["shared_days"])
        self.assertEqual(len(days["restart"] - days["full"]), result["new_days"])
        self.assertEqual(len(days["full"] | days["restart"]), 487)

    def test_all_six_calendars_agree(self):
        for n in (25, 27, 29, 31, 35, 37):
            with self.subTest(n=n):
                self.assertEqual(calendar(n, *inputs(n)), (date(2025, 8, 1), date(2026, 8, 1), date(2026, 12, 1)))

    def test_mismatched_controls_or_reference(self):
        text, freeze = inputs(31)
        for change in (dict(feeds=["kucoin"]), dict(fees=[0]), dict(inputs={}), dict(end_exclusive=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                calendar(31, text, dict(freeze, **change))

    def test_exclude_wrong_end_or_start(self):
        for n, old, new in ((27, "inclusive UTC", "exclusive UTC"), (35, "before December 1", "through December 1"),
                            (37, "August 1, 2026", "August 1, 2025"), (29, "122 days", "123 days")):
            text, freeze = inputs(n)
            with self.subTest(n=n), self.assertRaises(ValueError):
                calendar(n, text.replace(old, new), freeze)

    def test_clock_counts_are_per_start(self):
        text, freeze = inputs(25)
        freeze["clocks"]["full"] += freeze["clocks"]["restart"]
        with self.assertRaises(ValueError):
            calendar(25, text, freeze)


if __name__ == "__main__":
    unittest.main()
