"""Synthetic source matrices only. No prices or archived ledgers."""
from decimal import Decimal as D
from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def account(*amounts):
    cash = D("8")
    sales = []
    for net in amounts:
        cash += D(net)
        sales.append(dict(debit=".50", credit=str(D(".50")+D(net)), net=net, settled=str(cash)))
    return dict(reviews=[], sales=sales, cash=str(cash))


def panel(nets, window="full", micro="0"):
    pairs = product(("kucoin", "binance"), repeat=2)
    return {(window, s, e, micro): account(net) for (s, e), net in zip(pairs, nets, strict=True)}


def parts(*nets):
    return {k: D(v) for k, v in analyze(panel(nets))["full|0"].items()}


class Attribution(unittest.TestCase):
    def test_both_paths_and_nonzero_interaction(self):
        r = parts(".30", ".05", ".15", ".10")
        self.assertEqual([r[k] for k in ("KK","KB","BK","BB")], list(map(D, ("8.30","8.05","8.15","8.10"))))
        self.assertEqual((r["execution_K"], r["nominations_B"]), (D(".25"), D("-.05")))
        self.assertEqual((r["nominations_K"], r["execution_B"]), (D(".15"), D(".05")))
        self.assertEqual((r["gap"], r["execution"], r["nominations"], r["interaction"]),
                         (D(".20"), D(".15"), D(".05"), D(".20")))

    def test_execution_only(self):
        r = parts("-.03", ".04", "-.03", ".04")
        self.assertEqual((r["execution"], r["nominations"], r["interaction"]), (D("-.07"), 0, 0))

    def test_nominations_only(self):
        r = parts(".02", ".02", "-.02", "-.02")
        self.assertEqual((r["execution"], r["nominations"], r["interaction"]), (0, D(".04"), 0))

    def test_diagonal_tie_can_hide_opposite_contributions(self):
        r = parts("0", "-.10", ".20", "0")
        self.assertEqual((r["gap"], r["execution"], r["nominations"]), (0, D(".15"), D("-.15")))

    def test_half_of_smallest_reported_unit(self):
        r = analyze(panel(("0.000000000001", "0", "0", "0")))["full|0"]
        self.assertEqual(r["execution"], "0.0000000000005")
        self.assertEqual(r["nominations"], r["execution"])

    def test_four_separate_panels(self):
        cases = {}
        for i, (w, m) in enumerate(product(("full", "restart"), ("0", "200")), 1):
            cases.update(panel((str(D(i)/100), "0", "0", "0"), w, m))
        out = json.loads(json.dumps(analyze(dict(reversed(list(cases.items()))))))
        self.assertEqual(len(out), 4)
        self.assertEqual(out["restart|200"]["gap"], "0.04")
        self.assertEqual(out["full|0"]["gap"], "0.01")

    def test_no_sales_means_unchanged_cash(self):
        cases = {k: account() for k in panel(("0",)*4)}
        r = analyze(cases)["full|0"]
        self.assertEqual((r["KK"], r["gap"]), ("8", "0"))

    def test_missing_cross_withheld(self):
        cases = panel(("0",)*4)
        del cases["full", "kucoin", "binance", "0"]
        with self.assertRaises(ValueError):
            analyze(cases)

    def test_bad_intermediate_settlement_with_correct_end(self):
        cases = panel(("0",)*4)
        ledger = account(".03", "-.03")
        ledger["sales"][0]["settled"] = "8.04"
        cases["full", "binance", "kucoin", "0"] = ledger
        with self.assertRaises(ValueError):
            analyze(cases)

    def test_bad_cash_or_net(self):
        for field in ("cash", "net"):
            cases = panel(("0",)*4)
            case = next(iter(cases.values()))
            (case if field == "cash" else case["sales"][0])[field] = ".99"
            with self.assertRaises(ValueError):
                analyze(cases)


if __name__ == "__main__":
    unittest.main()
