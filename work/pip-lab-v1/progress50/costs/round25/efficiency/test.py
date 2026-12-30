"""Synthetic tests, runnable in isolated Python with site packages disabled."""
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main

total = run_path(str(Path(__file__).with_name("charges.py")))["total"]


def breakdown(**parts):
    return dict({"network": 2, "priority": 3, "setup": 5, "other": 7}, **parts)


def native(**overrides):
    return dict({"units": 9000, "denomination": "lamports",
                 "micro_usdc": 11, "included": False}, **overrides)


class Charges(TestCase):
    def test_integer_sum(self):
        self.assertEqual(total(breakdown()), 17)
        self.assertEqual(total(breakdown(other=10**25)), 10**25 + 10)
        zero = total(dict.fromkeys(breakdown(), 0))
        self.assertIs(type(zero), int)
        self.assertEqual(zero, 0)

    def test_missing_or_unknown(self):
        self.assertIsNone(total(None))
        self.assertIsNone(total({}))
        for key in breakdown():
            row = breakdown()
            del row[key]
            self.assertIsNone(total(row))
            row[key] = None
            self.assertIsNone(total(row))

    def test_valuation_and_inclusion(self):
        row = breakdown(network=native(), priority=native(included=True),
                        setup=native(denomination="micro_usdc", units=11),
                        other=native(included=True, micro_usdc=None))
        self.assertEqual(total(row), 22)
        self.assertEqual(total(row), 22)
        self.assertEqual(row["network"], native())

    def test_unvalued_cost(self):
        for denomination in ("lamports", "micro_usdc"):
            item = native(denomination=denomination, micro_usdc=None)
            self.assertIsNone(total(breakdown(network=item)))
            del item["micro_usdc"]
            self.assertIsNone(total(breakdown(network=item)))
            self.assertEqual(total(breakdown(network=native(
                denomination=denomination, units=0, micro_usdc=None))), 15)
            self.assertEqual(total(breakdown(network=native(
                denomination=denomination, units=0, micro_usdc=0))), 15)

    def test_types(self):
        for bad in (True, False, -1, 1.0, "1", [], (1,)):
            with self.subTest(bad=bad):
                for row in (bad, breakdown(network=bad), breakdown(setup=native(units=bad)),
                            breakdown(other=native(micro_usdc=bad))):
                    self.assertRaises(ValueError, total, row)
        self.assertRaises(ValueError, total, breakdown(extra=0))
        self.assertRaises(ValueError, total, breakdown(network=None, other=-1))
        self.assertRaises(ValueError, total, {"priority": False})

    def test_unknown_inclusion(self):
        # Earlier contract, retained for review. Both assertions were superseded.
        # item = native()
        # del item["included"]
        # self.assertRaises(ValueError, total, breakdown(other=item))
        # self.assertRaises(ValueError, total, breakdown(network=native(included=None)))
        for item in (native(), native(units=0, micro_usdc=0), native(micro_usdc=None)):
            del item["included"]
            self.assertIsNone(total(breakdown(other=item)))
            item["included"] = None
            self.assertIsNone(total(breakdown(network=item)))

    def test_unknown_inclusion_cannot_hide_errors(self):
        for item in (native(units=-1), native(micro_usdc=True), native(extra=0),
                     native(micro_usdc=0), native(denomination="micro_usdc")):
            del item["included"]
            self.assertRaises(ValueError, total, breakdown(network=item))
            item["included"] = None
            self.assertRaises(ValueError, total, breakdown(network=item))

    def test_bad_shape_and_metadata(self):
        for key in ("units", "denomination"):
            item = native()
            del item[key]
            self.assertRaises(ValueError, total, breakdown(other=item))
        for item in ({}, native(extra=None), native(units=None), native(included=1),
                     native(included=0), native(denomination=[]), native(denomination="SOL")):
            self.assertRaises(ValueError, total, breakdown(network=item))

    def test_inconsistent_even_if_embedded(self):
        for embedded in (True, False):
            for item in (native(units=0), native(micro_usdc=0),
                         native(denomination="micro_usdc")):
                item["included"] = embedded
                self.assertRaises(ValueError, total, breakdown(setup=item))


if __name__ == "__main__":
    main()
