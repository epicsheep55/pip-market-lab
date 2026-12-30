"""Synthetic calendar, cash-threshold, leader, and fee checks only."""
from decimal import Decimal as D
from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


DATES = dict(A="2025-08-01", B="2025-12-01", C="2026-04-01", D="2026-08-01")


def sale(block, value, coin="ETH", hour="00"):
    return dict(window="full", symbol=coin, exit=DATES[block]+f"T{hour}:00Z",
                net=value, credit=str(D(".50")+D(value)), debit=".50")


def matrix(rows, rules=("daily",)):
    return {key: list(rows) for key in product(rules, ("kucoin", "binance"), ("0", "200"))}


def summary(rows):
    return analyze(matrix(rows))["daily"]


class Joint(unittest.TestCase):
    def test_positive_endpoint_hides_two_consecutive_losses(self):
        rows = [sale("A", ".20"), sale("A", ".10", "SOL", "01"), sale("B", "-.02"),
                sale("C", "-.03"), sale("D", ".01")]
        d = summary(rows)
        self.assertEqual((d["raw_endpoint"], d["raw_all"], d["raw_joint"]), (4, 0, ["A", "D"]))
        self.assertEqual((d["residual_endpoint"], d["residual_all"], d["residual_joint"]), (4, 0, ["A"]))
        s = d["settings"]["kucoin|0"]
        self.assertEqual((s["residual_signs"], s["residual_loss_streak"]), ("+--0", 2))

    def test_block_leader_reselected_each_time(self):
        d = summary([sale(b, ".02", coin) for b, coin in zip("ABCD", ("SOL", "ETH", "ZEC", "XRP"))])
        self.assertEqual((d["raw_all"], d["residual_all"], d["residual_endpoint"]), (4, 0, 0))
        self.assertEqual(d["settings"]["binance|200"]["best"], ["SOL", "ETH", "ZEC", "XRP"])

    def test_same_coin_losses_offset_before_selection(self):
        d = summary([sale("A", ".21"), sale("A", "-.20", "ETH", "01"), sale("A", ".03", "SOL", "02")])
        self.assertEqual(d["settings"]["kucoin|200"]["best"][0], "SOL")
        self.assertEqual(d["residual_joint"], ["A"])

    def test_tie_and_no_positive_coin(self):
        d = summary([sale("A", ".04", "ZEC"), sale("A", ".04", "ETH", "01"),
                     sale("B", "0"), sale("C", "-.01")])
        details = d["settings"]["kucoin|0"]
        self.assertEqual(details["best"], ["ETH", "", "", ""])
        self.assertEqual(details["empty"], ["D"])
        self.assertEqual(details["residual_signs"], "+0-0")

    def test_losing_streak_interrupted_by_flat_or_empty(self):
        d = summary([sale("A", "-.01"), sale("B", "0"), sale("C", "-.01")])
        self.assertEqual(d["settings"]["kucoin|0"]["raw_loss_streak"], 1)
        self.assertEqual(d["settings"]["kucoin|0"]["empty"], ["D"])

    def test_fee_signs_and_joint_differ_from_per_account(self):
        cases = matrix([sale(b, ".02", c, h) for b in "ABCD" for c, h in (("BTC", "00"), ("ETH", "01"))])
        cases["daily", "kucoin", "200"].append(sale("C", "-.03", "ETH", "02"))
        cases["daily", "binance", "200"].append(sale("D", "-.02", "ETH", "02"))
        d = analyze(cases)["daily"]
        self.assertEqual((d["fee_flips"], d["strict_fee_reversals"], d["fee_zero_transitions"]), (2, 1, 1))
        self.assertEqual((d["raw_all"], d["residual_all"], d["residual_joint"]), (4, 2, ["A", "B"]))

    def test_exact_boundary_and_zero_total(self):
        rows = [dict(sale("B", ".010000000001"), entry="2025-11-30T00:00Z"), sale("C", "-.010000000001")]
        d = summary(rows)
        self.assertEqual(d["raw_joint"], ["B"])
        self.assertEqual(d["raw_endpoint"], 0)

    def test_52_settings_and_serialization(self):
        rules = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43", "r47", "r49", "r51", "r55")
        rows = [sale(b, ".03", c, h) for b in "ABCD" for c, h in (("ETH","00"), ("SOL","01"))]
        d = json.loads(json.dumps(analyze(matrix(rows, rules))))
        self.assertEqual(sum(v["residual_all"] for v in d.values()), 52)
        self.assertTrue(all(v["residual_joint"] == list("ABCD") for v in d.values()))

    def test_unverified_inputs(self):
        for fault in [dict(window="restart"), dict(exit="2026-12-01T00:00Z"), dict(net="-.02")]:
            with self.assertRaises(ValueError):
                summary([dict(sale("D", ".02"), **fault)])

    def test_missing_panel(self):
        cases = matrix([])
        cases.popitem()
        with self.assertRaises(ValueError):
            analyze(cases)


if __name__ == "__main__":
    unittest.main()
