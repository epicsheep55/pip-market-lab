import unittest
from pathlib import Path
from runpy import run_path


refund_decision = run_path(str(Path(__file__).with_name("reserve.py")))["refund_decision"]


class RefundTests(unittest.TestCase):
    def test_unknown_amount(self):
        self.assertEqual(refund_decision({"A": 1}, "A", None, None), "unknown")

    def test_unknown_precedes_open(self):
        self.assertEqual(refund_decision({"A": 1}, "A", None, "A"), "unknown")

    def test_open_precedes_excess(self):
        self.assertEqual(refund_decision({"A": 1}, "A", 2, "A"), "open")

    def test_absent_identifier_is_case_sensitive(self):
        self.assertEqual(refund_decision({"A": 1}, "a", 1, None), "absent")

    def test_excess_by_one(self):
        self.assertEqual(refund_decision({"A": 2}, "A", 3, None), "excess")

    def test_zero_balance_prevents_replay(self):
        self.assertEqual(refund_decision({"A": 0}, "A", 1, None), "excess")

    def test_full_refund_while_other_lot_is_open(self):
        self.assertEqual(refund_decision({"A": 1, "B": 8}, "A", 1, "B"), "accepted")

    def test_repeated_partials_use_callers_remaining_balance(self):
        reserves = {"A": 11, "B": 5}
        for amount, expected in ((4, "accepted"), (4, "accepted"), (4, "excess"),
                                 (3, "accepted"), (1, "excess")):
            before = reserves.copy()
            self.assertEqual(refund_decision(reserves, "A", amount, None), expected)
            self.assertEqual(reserves, before)
            if expected == "accepted":
                reserves["A"] -= amount
        self.assertEqual(reserves, {"A": 0, "B": 5})

    def test_maximum_length_and_allowed_characters(self):
        key = "Az9_" + "-" * 60
        self.assertEqual(refund_decision({key: 1}, key, 1, None), "accepted")

    def test_invalid_amounts_rejected_before_status(self):
        for value in (0, -1, False, True, 1.0, "1", []):
            with self.subTest(value=value):
                self.assertRaises(ValueError, refund_decision, {}, "A", value, "A")

    def test_invalid_balances_even_on_other_lots(self):
        for value in (-1, True, False, None, 1.0, "1"):
            with self.subTest(value=value):
                self.assertRaises(ValueError, refund_decision, {"B": value}, "A", None, None)

    def test_invalid_container(self):
        for value in (None, [], True, (("A", 1),)):
            with self.subTest(value=value):
                self.assertRaises(ValueError, refund_decision, value, "A", 1, None)

    def test_invalid_identifiers_in_all_fields(self):
        for value in ("", "a" * 65, "a b", "A\n", "a.b", "é", "９", False, 1):
            with self.subTest(value=value):
                self.assertRaises(ValueError, refund_decision, {}, value, 1, None)
                self.assertRaises(ValueError, refund_decision, {}, "A", 1, value)
                self.assertRaises(ValueError, refund_decision, {value: 1}, "A", 1, None)

    def test_null_identifier_allowed_only_for_open_lot(self):
        self.assertRaises(ValueError, refund_decision, {}, None, 1, None)
        self.assertRaises(ValueError, refund_decision, {None: 1}, "A", 1, None)


if __name__ == "__main__":
    unittest.main()
