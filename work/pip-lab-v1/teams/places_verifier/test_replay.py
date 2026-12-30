"""Small deterministic cases for timing, capacity boundaries and accounting."""
import unittest
from datetime import date, timedelta
from fractions import Fraction as Q

from replay import Bar, Ledger, RATES, START, TICKET, blocked, drawdowns, rank, schedules


MON = date(2024, 1, 1)
NXT = date(2024, 1, 8)


def candle(price, low=None):
    return Bar(Q(price), Q(price), Q(price if low is None else low), Q(price))


class BoundaryTests(unittest.TestCase):
    def test_breadth_and_ties(self):
        symbols = list("KJIHGFEDCBA")
        older = {s: candle(100) for s in symbols}
        newer = {s: candle(101 if s <= "E" else 100) for s in symbols}
        prices = {MON - timedelta(days=30): older, MON - timedelta(days=2): newer}
        self.assertEqual(rank(prices, MON, symbols), (list("ABCDE"), []))
        newer["F"] = candle(101)
        self.assertEqual(rank(prices, MON, symbols), (list("ABCDEF"), list("ABC")))
        self.assertEqual(rank(prices, MON, symbols[:-1]), (list("BCDEF"), list("BCD")))

    def test_calendar_cutoff(self):
        panel = {MON - timedelta(days=30): {"X": candle(1)},
                 MON - timedelta(days=2): {"X": candle(2)}}
        self.assertEqual(schedules(panel, MON, MON + timedelta(days=5), ["X"]), {})
        self.assertEqual(schedules(panel, MON, MON + timedelta(days=6), ["X"]), {MON: (["X"], ["X"])})

    def test_existing_rank_five_with_weak_breadth(self):
        for rule, expected in (("Keep", ["E"]), ("Replace", []), ("Reset", [])):
            book = Ledger(RATES["standard"], rule)
            for s in "EF":
                book.buy(MON, s, Q(100))
            book.next_day(NXT, {s: candle(100) for s in "EF"}, (list("ABCDE"), []), False, False)
            self.assertEqual(list(book.live), expected)

    def test_opening_preempts_reset_and_fourth_is_unused(self):
        book = Ledger(RATES["standard"], "Reset")
        for s in "BA":
            book.buy(MON, s, Q(100))
        prices = {"A": candle(85, 70), "B": candle(80, 57), "C": candle(101), "D": candle(110)}
        book.next_day(NXT, prices, (list("ABCD"), list("ABC")), False, False)
        self.assertEqual(list(book.live), ["C"])
        self.assertEqual([(s.name, s.exit_price, s.reason) for s in book.sales],
                         [("A", "85", "opening_stop"), ("B", "80", "opening_stop")])
        self.assertLess(book.sales[1].net, book.sales[0].net)

    def test_reset_repurchase_low_equality_and_sale_sequence(self):
        book = Ledger(RATES["standard"], "Reset")
        book.buy(MON, "X", Q(100))
        book.next_day(NXT, {"X": candle(100, 85)}, (["X"], ["X"]), False, True)
        self.assertEqual([(s.reason, s.elapsed_days) for s in book.sales], [("reset", 7), ("low_stop", 0)])
        self.assertEqual(book.sales[1].net, -101306)
        self.assertEqual(book.cash, START - 8678 - 101306)

    def test_preserve_rank_four_before_buying(self):
        book = Ledger(RATES["standard"], "Keep")
        book.buy(MON, "D", Q(100))
        book.next_day(NXT, {s: candle(100) for s in "ABCD"}, (list("ABCD"), list("ABC")), False, False)
        self.assertEqual(list(book.live), ["D", "A", "B"])

    def test_hold_ignores_stops_and_pays_both_fees_once(self):
        book = Ledger(RATES["standard"], "BTC")
        book.next_day(MON, {"BTC": candle(100, 10)}, None, True, False)
        book.next_day(NXT, {"BTC": candle(50, 1)}, None, False, True)
        self.assertEqual(len(book.sales), 1)
        self.assertEqual(book.sales[0].reason, "final")
        self.assertEqual(book.sales[0].principal, 3 * TICKET)
        self.assertEqual(book.sales[0].fixed, 6200)
        self.assertEqual(book.sales[0].gross, 930000)

    def test_debit_boundaries(self):
        for debit in (626200, 632400):
            self.assertIsNone(blocked(debit, debit, 10 * debit, False))
            self.assertEqual(blocked(debit, debit, 10 * debit - 1, False), "ten_percent")
            self.assertEqual(blocked(debit, debit - 1, 10 * debit, False), "insufficient_cash")
        self.assertIsNone(blocked(820000, 820000, 8200000, False))
        self.assertEqual(blocked(820001, 820001, 8200010, False), "absolute_limit")
        self.assertIsNone(blocked(1866200, 1866200, START, True))
        self.assertEqual(blocked(1866200, 1866199, START, True), "insufficient_cash")

    def test_unrounded_gross_proceeds(self):
        credit = RATES["standard"].proceeds
        self.assertEqual(credit(Q(620000)), 617522)
        self.assertEqual(credit(Q(6200009, 10)), 617523)
        self.assertNotEqual(credit(Q(6200009, 10)), credit(620000))

    def test_two_different_maximum_declines(self):
        closes = [(i + 1, balance) for i, balance in enumerate((6000000, 12000000, 9500000))]
        result = drawdowns(closes)
        self.assertEqual(result["by_percent"]["percentage"], 25.0)
        self.assertEqual(result["by_percent"]["recovery"], 2)
        self.assertEqual(result["by_amount"]["loss"], 2500000)
        self.assertIsNone(result["by_amount"]["recovery"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
