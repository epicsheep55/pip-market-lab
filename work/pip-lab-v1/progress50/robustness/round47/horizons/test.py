from decimal import Decimal as D
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
ledger = module_from_spec(spec)
spec.loader.exec_module(ledger)


def trade(**updates):
    row = dict(decision="2025-11-30T18:00Z", entry="2025-11-30T19:00Z",
               exit="2025-12-01T00:00Z", symbol="A", debit="0.60",
               credit="0.63", net="0.03", settled="8.03")
    return dict(row, **updates)


class CashFlow(unittest.TestCase):
    def test_midnight_settlement_is_incoming(self):
        r = ledger.timeline([trade()])
        a, b = r["A"], r["B"]
        self.assertEqual((a["closing"], a["debit_out"], a["flow"]), ("7.40", "0.60", "-0.60"))
        self.assertEqual((b["opening"], b["debit_in"], b["flow"]), ("7.40", "0.60", "0.63"))
        self.assertEqual((b["carry_symbol"], b["carry_net"], b["closing"]), ("A", "0.03", "8.03"))
        self.assertEqual(b["min_cash"], "7.40")
        self.assertEqual(r["C"]["opening"], "8.03")

    def test_same_hour_stop_still_debits(self):
        r = ledger.timeline([trade(exit="2025-11-30T19:00Z", credit="0.51", net="-0.09", settled="7.91")])
        self.assertEqual((r["A"]["min_cash"], r["A"]["flow"], r["A"]["closing"]),
                         ("7.40", "-0.09", "7.91"))
        self.assertEqual(r["B"]["carry_symbol"], "")

    def test_pending_purchase_is_not_inherited_debit(self):
        r = ledger.timeline([trade(decision="2025-11-30T23:00Z", entry="2025-12-01T00:00Z")])
        self.assertEqual(r["A"]["closing"], "8")
        self.assertEqual((r["B"]["pending_symbol"], r["B"]["debit_in"], r["B"]["min_cash"]),
                         ("A", "0", "7.40"))

    def test_same_block_receives_and_sends_debit(self):
        second = trade(decision="2026-03-31T18:00Z", entry="2026-03-31T19:00Z",
                       exit="2026-04-01T19:00Z", debit="0.50", credit="0.44",
                       net="-0.06", settled="7.97")
        r = ledger.timeline([trade(), second])
        self.assertEqual(D(r["B"]["flow"]), D("0.03") + D("0.60") - D("0.50"))
        self.assertEqual(r["C"]["opening"], r["B"]["closing"])
        self.assertEqual(r["D"]["closing"], "7.97")

    def test_shape_and_independent_restart(self):
        cases = {(r, w, f, m): ([trade()] if w == "full" else [])
                 for r, f, m in ledger.SETTINGS for w in ("full", "restart")}
        out = json.loads(json.dumps(ledger.analyze(cases)))
        self.assertEqual(len(out), 36)
        for blocks in out.values():
            self.assertEqual(set(blocks), set("ABCDR"))
            self.assertEqual(blocks["D"]["opening"], "8.03")
            self.assertEqual(blocks["R"]["opening"], "8")
            self.assertEqual(blocks["R"]["flow"], "0")

    def test_bad_settlement(self):
        with self.assertRaises(ValueError):
            ledger.timeline([trade(settled="8.02")])

    def test_unresolved_sale(self):
        with self.assertRaises(ValueError):
            ledger.timeline([trade(exit="2026-12-01T00:00Z")])

    def test_zero_sale_credit(self):
        r = ledger.timeline([trade(credit="0", net="-0.60", settled="7.40")])
        self.assertEqual(r["B"]["carry_net"], "-0.60")
        self.assertEqual(D(r["B"]["flow"]), D(0))
        self.assertEqual(r["B"]["debit_out"], "0")

    def test_unfunded_purchase_before_same_hour_exit(self):
        with self.assertRaisesRegex(ValueError, "Unfunded"):
            ledger.timeline([trade(exit="2025-11-30T19:00Z", debit="9", credit="9.03")])


if __name__ == "__main__":
    unittest.main()
