"""Synthetic tests for the joint setting counts. No historical files opened."""
from decimal import Decimal as D
from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


MONTH = {"A": "2025-08", "B": "2025-12", "C": "2026-04", "D": "2026-08"}


def sale(b, amount, day=1, coin="ETH"):
    t = MONTH[b] + f"-{day:02d}"
    return dict(decision=t+"T00:00Z", entry=t+"T01:00Z",
                exit=MONTH[b]+f"-{day+1:02d}T01:00Z", symbol=coin,
                credit=str(D(".50")+D(amount)), debit=".50", net=amount, settled="999")


def matrix(rows, retained=None, rules=("daily",)):
    cases = {k: list(rows) for k in product(rules, ("kucoin", "binance"), ("0", "200"))}
    paths = {k: dict(control=list(rows), skip=list(rows if retained is None else retained),
                     blocked={b: "" for b in "BCD"}) for k in cases}
    return cases, paths


def measure(rows, retained=None):
    return analyze(*matrix(rows, retained))["daily"]


class JointGrowth(unittest.TestCase):
    def test_one_best_per_block_vs_one_best_overall(self):
        v = measure([sale(b, ".01") for b in "BCD"])["control"]
        self.assertEqual((v["all_three"], v["all_three_less"]), (4, 0))
        self.assertEqual((v["total_less_up"], v["eligible_total_less_up"]), (4, 4))
        self.assertEqual((v["raw_joint"], v["less_joint"]), (list("BCD"), []))

    def test_inherited_sale_and_recompute_best(self):
        carry = dict(sale("A", ".10"), decision="2025-11-30T00:00Z",
                     entry="2025-11-30T01:00Z", exit="2025-12-01T00:00Z")
        v = measure([carry, sale("B", ".05", 3), sale("C", "-.02")])["skip"]
        self.assertEqual((v["total_less_up"], v["eligible_total_less_up"]), (4, 0))
        self.assertEqual(v["less_joint"], ["B"])

    def test_preboundary_commitment(self):
        prior = dict(sale("B", ".03"), decision="2025-11-30T23:00Z", entry="2025-12-01T00:00Z")
        v = measure([prior])["control"]
        self.assertEqual((v["total_up"], v["eligible_total_up"]), (4, 0))

    def test_training_gain_can_mask_forward_loss(self):
        v = measure([sale("A", ".20"), sale("B", "-.10")])["control"]
        self.assertEqual((v["terminal_up"], v["total_up"], v["all_three"]), (4, 0, 0))

    def test_training_loss_can_mask_forward_gains(self):
        v = measure([sale("A", "-.20")] + [sale(b, ".02") for b in "BCD"])["skip"]
        self.assertEqual((v["terminal_up"], v["all_three"]), (0, 4))

    def test_improved_path_may_still_lose(self):
        a, b, c = sale("A", ".01"), sale("B", "-.10"), sale("C", "-.05")
        v = measure([a, b, c], [a, c])
        self.assertEqual((v["control"]["strictly_better"], v["skip"]["strictly_better"]), (0, 4))
        self.assertEqual(v["skip"]["total_up"], 0)

    def test_positive_in_each_block_is_strict(self):
        rows = [sale(b, ".03", 1) for b in "BCD"]
        cases, paths = matrix(rows)
        key = ("daily", "binance", "200")
        cases[key].append(sale("D", "-.03", 5))
        paths[key]["control"] = paths[key]["skip"] = list(cases[key])
        v = analyze(cases, paths)["daily"]["skip"]
        self.assertEqual(v["raw_by_block"], dict(B=4, C=4, D=3))
        self.assertEqual((v["raw_joint"], v["all_three"]), (["B", "C"], 3))

    def test_52_settings_empty_and_positive(self):
        rules = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43", "r47", "r49", "r51", "r55")
        rows = [sale(b, ".01", d) for b, d in product("BCD", (1, 5))]
        out = json.loads(json.dumps(analyze(*matrix(rows, [], rules))))
        self.assertEqual(sum(r["control"]["all_three_less"] for r in out.values()), 52)
        self.assertEqual(sum(r["skip"]["terminal_up"] for r in out.values()), 0)

    def test_missing_control_fails(self):
        cases, paths = matrix([])
        paths.popitem()
        with self.assertRaises(ValueError):
            analyze(cases, paths)

    def test_unverified_amount_or_date_fails(self):
        for fields in [dict(credit=".51"), dict(exit="2026-12-01T00:00Z")]:
            with self.assertRaises(ValueError):
                measure([dict(sale("C", ".03"), **fields)])


if __name__ == "__main__":
    unittest.main()
