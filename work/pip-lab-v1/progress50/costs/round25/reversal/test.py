from pathlib import Path
from runpy import run_path
import unittest


allocate = run_path(str(Path(__file__).with_name("disposal.py")))["allocate"]


def sale_orders(units):
    if units == 0:
        yield ()
    for first in range(1, units + 1):
        for rest in sale_orders(units - first):
            yield (first,) + rest


class DisposalTests(unittest.TestCase):
    def test_partial_then_final(self):
        self.assertEqual(allocate(7, 19, 3, 12, 2), (4, 11, 10, 2))
        self.assertEqual(allocate(4, 11, 1, 3, 1), (3, 9, 2, 0))
        self.assertEqual(allocate(3, 9, 3, 4, 1), (0, 0, 3, -6))

    def test_negative_credit(self):
        self.assertEqual(allocate(9, 15, 2, 1, 4), (7, 12, -3, -6))

    def test_zero_basis_and_equal_fee(self):
        self.assertEqual(allocate(2, 0, 1, 3, 3), (1, 0, 0, 0))

    def test_large_integers(self):
        n = 10**40
        self.assertEqual(allocate(n, n + 1, n - 1, n, 0), (1, 2, n, 1))

    def test_no_sale(self):
        for minimum, fee in ((None, 0), (20, None), (None, None), (0, 0), (0, 4)):
            self.assertIsNone(allocate(4, 15, 1, minimum, fee))

    def test_invalid_types_and_negatives(self):
        for index in range(5):
            for bad in (False, True, 1.0, "1", -1, [], {}):
                args = [5, 10, 1, 3, 1]
                args[index] = bad
                with self.assertRaises(ValueError):
                    allocate(*args)
        for index in range(3):
            args = [5, 10, 1, 3, 1]
            args[index] = None
            with self.assertRaises(ValueError):
                allocate(*args)

    def test_zero_quantities_and_oversell(self):
        for held, sold in ((0, 1), (1, 0), (0, 0), (4, 5)):
            with self.assertRaises(ValueError):
                allocate(held, 3, sold, 1, 0)

    def test_invalid_inputs_before_no_sale(self):
        for args in ((2, 1, 3, None, 0), (2, 1, 1, 0, -1), (2, 1, 1, False, None)):
            with self.assertRaises(ValueError):
                allocate(*args)

    def test_all_small_orderings(self):
        paths = sales = 0
        for initial_units in range(1, 8):
            for order in sale_orders(initial_units):
                for initial_basis in range(12):
                    held, basis = initial_units, initial_basis
                    total_net = total_credit = 0
                    for index, sold in enumerate(order):
                        minimum, fee = sold + 1, index % 5
                        left, retained, credit, net = allocate(held, basis, sold, minimum, fee)
                        consumed = basis - retained
                        self.assertEqual(left + sold, held)
                        self.assertEqual(credit + fee, minimum)
                        self.assertEqual(net + consumed, credit)
                        self.assertLessEqual(consumed * held, basis * sold)
                        self.assertLess(basis * sold, (consumed + 1) * held)
                        total_net += net
                        total_credit += credit
                        self.assertEqual(total_net + initial_basis - retained, total_credit)
                        held, basis = left, retained
                        sales += 1
                    self.assertEqual((held, basis), (0, 0))
                    self.assertEqual(total_net, total_credit - initial_basis)
                    paths += 1
        self.assertEqual((paths, sales), (1524, 5376))


if __name__ == "__main__":
    unittest.main()
