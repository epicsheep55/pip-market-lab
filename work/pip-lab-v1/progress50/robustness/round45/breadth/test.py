"""Synthetic sales for participant and winner intersections."""
from decimal import Decimal
from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
PANELS = tuple(product(("kucoin", "binance"), ("0", "200")))


def accounts():
    return {(r, "full", f, m): [] for r in RULES for f, m in PANELS}


def sale(net="0.02", day=1, hour=1, end=8, symbol="ZEC"):
    date = f"2026-08-{day:02d}T"
    return dict(symbol=symbol, entry=date+f"{hour:02d}:00Z", exit=date+f"{end:02d}:00Z",
                debit="0.50", credit=str(Decimal("0.50")+Decimal(net)), net=net)


class Breadth(unittest.TestCase):
    def test_empty_panels(self):
        data = json.loads(json.dumps(analyze(accounts())))
        self.assertEqual(len(data), 5)
        for panel in data.values():
            self.assertEqual(set(panel), {"entries", "endpoints", "days"})
            for v in panel.values():
                self.assertEqual((v["union"], v["max_won"], v["broadest_won"]), (0, 0, []))

    def test_all_nine_tied_dates(self):
        cases = accounts()
        for rows in cases.values():
            rows.extend([sale(day=2), sale(day=1)])
        for v in analyze(cases)["global"].values():
            self.assertEqual((v["traded_all"], v["won_all"]), (2, 2))
            self.assertEqual((v["max_traded"], v["max_won"]), (9, 9))
            self.assertEqual(len(v["broadest_won"]), 2)
            self.assertEqual(v["broadest_won"], sorted(v["broadest_won"]))
            for counts in v["histogram"].values():
                self.assertEqual(sum(counts.values()), 2)
                self.assertEqual(counts["9"], 2)

    def test_same_day_net_zero(self):
        cases = accounts()
        for f, m in PANELS:
            cases["daily", "full", f, m] = [sale(), sale("-0.02", hour=13, end=19)]
        result = analyze(cases)["global"]
        self.assertEqual(result["days"]["max_traded"], 1)
        self.assertEqual(result["days"]["max_won"], 0)
        self.assertEqual(result["days"]["histogram"]["won"]["0"], 1)
        self.assertEqual(result["entries"]["histogram"]["won"]["1"], 1)

    def test_same_entry_different_exit(self):
        cases = accounts()
        for f, m in PANELS:
            cases["daily", "full", f, m] = [sale(end=7 if f == "kucoin" else 9)]
        global_ = analyze(cases)["global"]
        self.assertEqual(global_["endpoints"]["union"], 2)
        self.assertEqual(global_["endpoints"]["max_traded"], 0)
        self.assertEqual(global_["entries"]["max_won"], 1)

    def test_same_day_different_entries(self):
        cases = accounts()
        for f, m in PANELS:
            cases["daily", "full", f, m] = [sale(hour=1 if m == "0" else 7)]
        result = analyze(cases)["global"]
        self.assertEqual(result["entries"]["max_won"], 0)
        self.assertEqual(result["days"]["max_won"], 1)

    def test_disjoint_rules_on_the_same_identity(self):
        cases = accounts()
        for r, (f, m) in zip(RULES, PANELS):
            cases[r, "full", f, m].append(sale())
        data = analyze(cases)["global"]["entries"]
        self.assertEqual((data["union"], data["common_identities"], data["with_common_rule"]), (1, 1, 0))
        self.assertEqual(data["histogram"]["traded"]["0"], 1)

    def test_common_rule_can_lose_in_one_panel(self):
        cases = accounts()
        for f, m in PANELS:
            cases["daily", "full", f, m].append(sale("-0.001" if (f,m) == PANELS[0] else "0.02"))
            cases["r25", "full", f, m].append(sale())
        data = analyze(cases)["global"]["days"]
        self.assertEqual((data["max_traded"], data["max_won"]), (2, 1))

    def test_restart_and_other_symbols_excluded(self):
        cases = accounts()
        cases["daily", "restart", "kucoin", "0"] = [sale()]
        cases["daily", "full", "kucoin", "0"] = [sale(symbol="ETH")]
        self.assertEqual(analyze(cases)["global"]["days"]["union"], 0)

    def test_missing_account(self):
        cases = accounts()
        cases.popitem()
        with self.assertRaises(ValueError):
            analyze(cases)

    def test_inconsistent_settlement(self):
        cases = accounts()
        cases["daily", "full", "kucoin", "0"] = [dict(sale(), net="-0.5")]
        with self.assertRaises(ValueError):
            analyze(cases)


if __name__ == "__main__":
    unittest.main()
