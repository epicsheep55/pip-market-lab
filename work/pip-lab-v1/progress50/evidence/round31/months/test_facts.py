"""Run with Python 3.12 -B -I -S. All counterexamples are in memory."""
import json
import unittest
from datetime import timedelta
from pathlib import Path
from runpy import run_path

facts = run_path(str(Path(__file__).with_name("facts.py")))
compare = facts["_compare"]


class VintageTest(unittest.TestCase):
    def setUp(self):
        self.rows = facts["_records"]()

    def test_sealed_receipts(self):
        result = facts["proof"]()
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(result["minimum_ray_units_each_reversal"], 395910)
        self.assertEqual(result["seconds_from_initial_finish"], {"back": "2.646908", "later": "1166.321396"})
        self.assertEqual(result["seconds_from_back_to_later"], "1163.674488")
        self.assertEqual(result["within_12s_by_completion"], {"back": True, "later": False})
        self.assertEqual(result["over_60s_at_later_finish"], {"initial": True, "back": True})

    def test_start_changes_never_substitute_for_finishes(self):
        expected = compare(self.rows)
        self.rows["back"]["start"] = "2026-12-29T22:05:56.000000+00:00"
        self.rows["later"]["start"] = "2026-12-29T22:25:18.000000+00:00"
        self.assertEqual(compare(self.rows), expected)

    def test_exact_pair_boundary(self):
        self.rows["back"]["start"] = "2026-12-29T22:06:06.000000+00:00"
        for tail, valid in (("614070", True), ("614071", False)):
            self.rows["back"]["finish"] = f"2026-12-29T22:06:06.{tail}+00:00"
            self.assertIs(compare(self.rows)["within_12s_by_completion"]["back"], valid)

    def test_sixty_seconds_is_inclusive(self):
        self.rows["back"]["start"] = "2026-12-29T22:24:20.000000+00:00"
        for tail, expired in (("935466", False), ("935465", True)):
            self.rows["back"]["finish"] = f"2026-12-29T22:24:20.{tail}+00:00"
            self.assertIs(compare(self.rows)["over_60s_at_later_finish"]["back"], expired)

    def test_wrong_clock_and_reversed_order(self):
        for value in (None, "2026-12-29T22:05:57.260978", "2026-12-29T22:05:57.260978+02:00",
                      "2026-12-29T22:05:54.614070+00:00", "2026-12-29T22:25:20.935466+00:00"):
            self.rows["back"]["finish"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                compare(self.rows)

    def test_later_outside_window(self):
        self.rows["later"]["finish"] = "2026-12-29T22:26:00.000000+00:00"
        self.rows["Rehearsal"]["received_after_seconds"] = "1205.385930"
        with self.assertRaises(ValueError):
            compare(self.rows)

    def test_wrong_elapsed_reference(self):
        self.rows["Rehearsal"]["received_after_seconds"] = "1163.674488"
        with self.assertRaises(ValueError):
            compare(self.rows)

    def test_no_lot_substitution(self):
        for stage in ("back", "later"):
            for field, value in (("input_units", self.rows["initial"]["expected"]),
                                 ("input_units", 395910.0), ("input_mint", "different")):
                rows = facts["_records"]()
                rows[stage][field] = value
                with self.subTest(stage=stage, field=field), self.assertRaises(ValueError):
                    compare(rows)

    def test_no_clock_wrap(self):
        self.assertEqual(facts["_seconds"](timedelta(days=1, microseconds=1)), "86400.000001")
        with self.assertRaises(ValueError):
            facts["_seconds"](timedelta(microseconds=-1))


if __name__ == "__main__":
    unittest.main()
