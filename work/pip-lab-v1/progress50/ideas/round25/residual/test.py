"""Offline synthetic checks for the sibling gate. No price files or replay imports."""
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "retest"))
from rolling import Rolling, precheck

H = 3600
END = 250 * H


def simulate(events):
    """One synthetic unit plus a fixed 0.001 debit. Only quote decisions read prices."""
    account = Rolling()
    busy = -H
    for hour, name, price, duration in events:
        entry = (hour + 1) * H
        code = precheck(account, hour * H, name, busy, END)
        yield (hour, code)
        if code == "quote" and price is not None:
            principal = D(price)
            debit = principal + D("0.001")
            if principal >= D("0.42") and debit <= account.remaining(name, entry):
                account.funded(name, entry, debit)
                busy = entry + duration * H


class Causality(unittest.TestCase):
    def test_precedence(self):
        class Guard:
            def allows(self, symbol, entry):
                raise AssertionError("premature budget lookup")

        self.assertEqual(precheck(Guard(), 225*H, None, 225*H, END), "blank")
        self.assertEqual(precheck(Guard(), 225*H, "A", 225*H, END), "busy")
        self.assertEqual(precheck(Guard(), 225*H, "A", 224*H, END), "late")
        self.assertEqual(precheck(Rolling(), 224*H, "A", 223*H, END), "quote")

    def test_exact_window_and_actual_debit(self):
        for amount in ("0.421", "0.5173", "0.620"):
            with self.subTest(amount=amount):
                account = Rolling()
                account.funded("A", H, D(amount))
                self.assertEqual(account.remaining("A", 168*H), D(".62") - D(amount))
                self.assertFalse(account.allows("A", 169*H - 1))
                self.assertTrue(account.allows("B", 168*H))
                self.assertTrue(Rolling().allows("A", 168*H))
                self.assertEqual(precheck(account, 167*H, "A", 2*H, END), "budget")
                self.assertEqual(precheck(account, 168*H, "A", 2*H, END), "quote")
                self.assertEqual(account.remaining("A", 169*H), D("0.62"))

    def test_only_successful_buys_count(self):
        tape = [
            (0, "A", None, 0),          # no opening quote
            (1, "A", ".419", 0),        # below principal floor
            (2, "A", ".620", 0),        # all-in debit too high
            (3, "A", ".420", 1),        # funded at hour 4, exit at 5
            (5, "B", "unread", 0),      # exit hour is busy even for B
            (6, "A", "unread", 0),      # no refund or replacement
            (7, "B", ".619", 1),
            (170, "A", "unread", 0),
            (171, "A", ".499", 1),
            (174, "A", "unread", 0),
        ]
        self.assertEqual([code for _, code in simulate(tape)],
                         ["quote"] * 4 + ["busy", "budget", "quote", "budget", "quote", "budget"])

    def test_unseen_open_and_orders(self):
        past = [(0, "A", ".5", 1), (2, "B", None, 0), (3, "A", None, 0)]
        first = past + [(4, "B", ".5", 1), (7, "B", "unread", 0), (8, "A", None, 0)]
        second = past + [(4, "B", ".3", 1), (7, "B", ".6", 1), (8, "C", None, 0)]
        a, b = list(simulate(first)), list(simulate(second))
        self.assertEqual(a[:4], b[:4])
        self.assertEqual(a[:4], [(0, "quote"), (2, "busy"), (3, "budget"), (4, "quote")])
        self.assertEqual(a[4], (7, "budget"))
        self.assertEqual(b[4], (7, "quote"))
        for tape in (first, second):
            for i in range(len(tape)):
                h, coin, _, _ = tape[i]
                prefix = tape[:i] + [(h, coin, None, 0)]
                self.assertEqual(list(simulate(prefix)), list(simulate(tape))[:i + 1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
