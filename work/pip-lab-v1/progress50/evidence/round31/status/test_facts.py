"""Synthetic crossed receipts. No quote lookup or execution."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


functions = run_path(str(Path(__file__).resolve().with_name("facts.py")))
compare, same_lot = functions["_compare"], functions["_same_lot"]


def example():
    purchase = dict(input_mint="input", output_mint="coin", input_units=500_000,
                    minimum=23, expected=31, transaction=False, labels=["A"], allowed_labels=True)
    sale = dict(input_mint="coin", output_mint="input", input_units=23, transaction=False,
                labels=["A", "B"], allowed_labels=False)
    filtered = dict(allowed=["A"], same_quantity=True,
        purchase=dict(purchase, minimum=31, labels=["A", "A"], fits_shape=True,
                      paths=[["start", "bridge"], ["bridge", "end"]]),
        sale=dict(sale, input_units=31, labels=["A", "A"], allowed_labels=True,
                  paths=[["start", "other"], ["other", "end"]], fits_shape=False, screen=False))
    return purchase, sale, filtered


class FactsTests(unittest.TestCase):
    def test_native_lots_and_separate_routes(self):
        pair = example()
        before = deepcopy(pair)
        out = compare(*pair)
        self.assertEqual(pair, before)
        self.assertEqual(out["first"]["excluded_sale_labels"], ["B"])
        self.assertIsNone(out["first"]["sale_paths"])
        self.assertEqual(out["filtered"]["excluded_sale_labels"], [])
        self.assertEqual(out["filtered"]["outside_sale_edges"], [["start", "other"], ["other", "end"]])
        self.assertFalse(out["first_buy_matches_filtered_sale"])
        self.assertFalse(out["filtered_buy_matches_first_sale"])

    def test_swapping_sales_fails_in_both_directions(self):
        a, b, other = example()
        self.assertTrue(same_lot(a, b))
        self.assertTrue(same_lot(other["purchase"], other["sale"]))
        self.assertFalse(same_lot(a, other["sale"]))
        self.assertFalse(same_lot(other["purchase"], b))
        with self.assertRaises(ValueError):
            compare(a, other["sale"], dict(other, sale=b))

    def test_expected_amount_cannot_replace_minimum(self):
        a, b, other = example()
        with self.assertRaises(ValueError):
            compare(a, dict(b, input_units=a["expected"]), other)

    def test_equal_lots_do_not_support_a_difference_claim(self):
        a, b, other = example()
        other["sale"]["input_units"] = other["purchase"]["minimum"] = a["minimum"]
        with self.assertRaises(ValueError):
            compare(a, b, other)

    def test_reversed_asset_identity(self):
        for field in ("input_mint", "output_mint"):
            a, b, other = example()
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare(a, dict(b, **{field: "different"}), other)

    def test_exact_integers_only(self):
        for raw in (23.0, "23", True, None, 0, -1):
            a, b, other = example()
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                compare(a, dict(b, input_units=raw), other)

    def test_borrowing_the_purchase_path(self):
        a, b, other = example()
        other["sale"]["paths"] = other["purchase"]["paths"]
        for flag in (False, True):
            other["sale"]["fits_shape"] = flag
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                compare(a, b, other)

    def test_swapped_path_lists_with_flags(self):
        a, b, other = example()
        first, second = other["purchase"], other["sale"]
        for key in ("paths", "fits_shape"):
            first[key], second[key] = second[key], first[key]
        with self.assertRaises(ValueError):
            compare(a, b, other)

    def test_unrecorded_path_is_unavailable(self):
        a, b, other = example()
        del other["sale"]["paths"]
        with self.assertRaises(ValueError):
            compare(a, b, other)

    def test_crossed_labels_alone(self):
        a, b, other = example()
        other["sale"]["labels"] = b["labels"]
        with self.assertRaises(ValueError):
            compare(a, b, other)

    def test_inconsistent_path_length(self):
        a, b, other = example()
        other["sale"]["paths"].pop()
        with self.assertRaises(ValueError):
            compare(a, b, other)

    def test_route_labels_do_not_override_unknown_roles(self):
        a, b, other = example()
        other["sale"]["paths"][0][1] = "unknown"
        with self.assertRaises(ValueError):
            compare(a, b, other)


if __name__ == "__main__":
    unittest.main()
