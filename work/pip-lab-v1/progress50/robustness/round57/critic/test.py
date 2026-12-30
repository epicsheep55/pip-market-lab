"""Read-only PIP-418 challenge. Run under Python 3.12 -B -I -S."""
import unittest
from datetime import timedelta
from pathlib import Path
from runpy import run_path

M = run_path(str(Path(__file__).with_name("module.py")))
amount, blocks, validate = (M[k] for k in ("amount", "blocks", "validate"))
A, B, C, D, END = M["EDGES"]
H = timedelta(hours=1)


def trade(entry, exit_time, symbol, paid, received):
    return entry, exit_time, symbol, amount(paid), amount(received)


class Synthetic(unittest.TestCase):
    def test_exit_exactly_on_boundary(self):
        a = blocks([trade(B-2*H, B, "X", "0.5", "0.6")])
        self.assertEqual((a["A"]["sales"], a["A"]["net"], a["A"]["free_change"]),
                         (0, "0.000000000000", "-0.500000000000"))
        self.assertEqual((a["B"]["sales"], a["B"]["net"], a["B"]["free_change"]),
                         (1, "0.100000000000", "0.600000000000"))
        self.assertEqual(a["B"]["residual"], "0.000000000000")

    def test_net_by_coin_before_tie(self):
        rows = [trade(A+i*4*H, A+(i*4+1)*H, s, "0.5", v) for i, (s, v) in
                enumerate([("Z", "0.7"), ("Y", "0.6"), ("X", "0.6"), ("Z", "0.35")])]
        a = blocks(rows)["A"]
        self.assertEqual((a["coin"], amount(a["coin_net"]), amount(a["residual"])),
                         ("X", amount("0.1"), amount("0.15")))

    def test_losses_and_empty_blocks(self):
        a = blocks([trade(A, A+H, "X", "0.5", "0.5"),
                    trade(A+4*H, A+5*H, "Z", "0.5", "0.499999999999")])
        for b in a.values():
            self.assertEqual((b["coin"], amount(b["coin_net"]), b["residual"]), ("", 0, b["net"]))
        self.assertEqual((amount(a["A"]["residual"]), a["A"]["sales"], a["B"]["sales"]), (-1, 2, 0))

    def test_reset_leader_each_block(self):
        a = blocks([trade(A+H, A+2*H, "X", "0.3", "0.6"),
                    trade(B+H, B+2*H, "X", "0.3", "0.1"),
                    trade(B+8*H, B+9*H, "Y", "0.3", "0.4")])
        self.assertEqual([a[k]["coin"] for k in "ABCD"], ["X", "Y", "", ""])
        self.assertEqual(amount(a["B"]["residual"]), amount("-0.2"))

    def test_locked_cash_can_reverse_both_signs(self):
        a = blocks([trade(A+H, A+2*H, "X", "0.5", "0.6"),
                    trade(B-H, B+H, "Y", "0.6", "0.55")])
        self.assertGreater(amount(a["A"]["net"]), 0)
        self.assertLess(amount(a["A"]["free_change"]), 0)
        self.assertLess(amount(a["B"]["net"]), 0)
        self.assertGreater(amount(a["B"]["free_change"]), 0)

    def test_bad_cash_calendar_and_support(self):
        acc = dict(sales="1", missing="0", unresolved="0", cash="8.10")
        row = dict(decision="2025-08-01T00:00Z", entry="2025-08-01T01:00Z",
                   exit="2025-08-02T01:00Z", debit="0.5", credit="0.6", cap="0.62",
                   symbol="X", net="0.1", settled="8.10")
        self.assertEqual(len(validate(acc, [row], 1)), 1)
        for field, bad in (("sales", "0"), ("cash", "8.09"), ("outstanding_debit", "0.01"),
                           ("missing", "1"), ("unresolved", "1"), ("problem", "gap")):
            with self.assertRaises(ValueError):
                validate({**acc, field: bad}, [row], 1)
        for field, bad in (("entry", "2025-08-01T02:00Z"), ("exit", "2026-12-01T00:00Z"),
                           ("credit", "0.599999999999"), ("net", "-0.1"), ("settled", "8.09"),
                           ("symbol", ""), ("debit", "0.4999999999999")):
            with self.assertRaises(ValueError):
                validate(acc, [{**row, field: bad}], 1)
        with self.assertRaises(ValueError):
            validate({**acc, "sales": "2", "cash": "8.2"}, [row, {**row, "settled": "8.2"}], 1)


class Archive(unittest.TestCase):
    def test_complete_ledger_totals(self):
        cases = M["analyze"]()
        self.assertEqual(len(cases), 52)
        self.assertEqual(sum(b["sales"] for case in cases.values() for b in case.values()), 7678)
        for case in cases.values():
            self.assertEqual(set(case), set("ABCD"))
            self.assertEqual(sum(amount(b["free_change"]) for b in case.values()),
                             sum(amount(b["net"]) for b in case.values()))
            for b in case.values():
                self.assertEqual(amount(b["net"])-amount(b["coin_net"]), amount(b["residual"]))
                self.assertEqual(bool(b["coin"]), amount(b["coin_net"]) > 0)


if __name__ == "__main__":
    unittest.main()
