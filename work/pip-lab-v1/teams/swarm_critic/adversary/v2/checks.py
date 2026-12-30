"""Offline challenges on handcrafted examples. No full data scored here."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import challenge as c

BASE = c.Message("B0", "base", 97, 98, 1)


class Check(unittest.TestCase):
    def test_conflict(self):
        with self.assertRaisesRegex(ValueError, "conflicting"):
            c.select([BASE, c.Message("B0", "copy", 98, 99, 0)], 100)

    def test_same_moment(self):
        rev = c.Message("B0", "revision", 100, 132, 0)
        self.assertEqual(c.select([BASE, rev], 100), ["B0"])
        self.assertEqual(c.select([BASE, rev], 100, inclusive=True), ["B0"])
        self.assertEqual(c.select([BASE, rev], 100, use_receipt=False), ["B0"])
        self.assertEqual(c.select([BASE, rev], 100, use_receipt=False, inclusive=True), [])

    def test_backdated_previous(self):
        rev = c.Message("B0", "revision", 99, 132, 0)
        self.assertEqual(c.select([rev, BASE], 100), ["B0"])
        self.assertEqual(c.select([rev, BASE], 100, use_receipt=False), [])

    def test_arrival_tie(self):
        self.assertEqual(c.select([c.Message("B0", "base", 99, 100, 1)], 100), [])

    def test_stale(self):
        self.assertEqual(c.select([c.Message("B0", "base", 85, 99, 1)], 100), ["B0"])
        self.assertEqual(c.select([c.Message("B0", "base", 84, 99, 1)], 100), [])

    def test_bad(self):
        for item in (c.Message("?", "base", 97, 99, 1), c.Message("B0", "base", 98, 97, 1),
                     c.Message("B0", "base", 98, 99, 7), c.Message("B0", "base", 98.0, 99, 1)):
            with self.assertRaises(ValueError):
                c.select([item], 100)

    def test_identity(self):
        self.assertEqual(c.select([BASE] * 99, 100), ["B0"])
        self.assertEqual(c.select([BASE] * 99, 100, aliases="current"), ["B0"] * 99)

    def test_unidentified(self):
        stats = c.summary(["B0"], {"B0": c.ToySale(101, 131, 132, -200, True)}, True, 100)
        scores = c.generic(stats)["charges"]["100"]
        self.assertEqual(scores, dict(visible=None, full_known_only=None, truth="-300/1",
                                      lower="-300/1", upper="100/1"))

    def test_no_silent_use_of_unpriced(self):
        table = {"B0": c.ToySale(101, 131, 132, -200, True),
                 "A1": c.ToySale(101, 131, 132, 200, False)}
        stats = c.summary(["B0", "A1"], table, True, 100)
        scores = c.generic(stats)["charges"]["40"]
        self.assertEqual(scores, dict(visible="160/1", full_known_only=None, truth="-40/1",
                                      lower="-40/1", upper="160/1"))

    def test_exit_order(self):
        with self.assertRaises(ValueError):
            c.summary(["B0"], {"B0": c.ToySale(101, 101, 132, -200, False)}, False, 100)

    def test_bounds(self):
        for i in (-1, c.N, False):
            with self.assertRaises(ValueError):
                c.make(i)

    def test_method_flags_and_outcomes(self):
        clean = dict(missing=0, charges={"40":{"visible":"-40","truth":"-40","lower":"-40","upper":"-40"}},
                     admissible_counterfactual=True)
        other = dict(clean, admissible_counterfactual=False)
        apparent = dict(other, charges={"40":{"visible":"10","truth":"10","lower":"10","upper":"10"}})
        missing = dict(apparent, missing=1,
                       charges={"40":{"visible":"10","truth":"-40","lower":"-40","upper":"10","full_known_only":None}})
        cases = dict(cleaned=clean, untouched=clean, strict_event_only=other, strict_receipt_inclusive_event=other,
                     missing=missing, leak=apparent, repeat_current=apparent)
        c.verdict({"cases":cases})
        with self.assertRaisesRegex(ValueError, "event check"):
            c.verdict({"cases":dict(cases, strict_event_only=apparent)})
        with self.assertRaisesRegex(ValueError, "admission"):
            c.verdict({"cases":dict(cases, strict_event_only=clean)})


if __name__ == "__main__":
    unittest.main()
