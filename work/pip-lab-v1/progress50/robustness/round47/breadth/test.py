"""Synthetic boundary and sale-identity tests. No archived data loaded."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def lot(h, net=".01", duration=24, symbol="ETH"):
    def iso(hour):
        return (datetime(2026, 8, 1) + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%MZ")
    return dict(decision=iso(h-1), symbol=symbol, entry=iso(h), exit=iso(h+duration),
                reason="time" if duration == 24 else "stop", units="1", buy=".49",
                sell=".52", debit=".50", credit=str(D(".50")+D(net)), net=net,
                gross=".03", settled="8.01", cap=".62")


def accounts():
    return {k: [] for k in product(
        ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43"),
        ("full", "restart"), ("kucoin", "binance"), ("0", "200"))}


def compare(full, reset):
    cases = accounts()
    cases["daily", "full", "kucoin", "0"] = full
    cases["daily", "restart", "kucoin", "0"] = reset
    return analyze(cases)["daily|kucoin|0"]


class SettlementIdentity(unittest.TestCase):
    def test_36_independent_comparisons(self):
        cases = accounts()
        for i, case in enumerate(cases, 1):
            cases[case] = [lot(1, str(D(i)/1000))]
        result = json.loads(json.dumps(analyze(cases)))
        self.assertEqual(len(result), 36)
        for key, stats in result.items():
            rule, feed, micro = key.split("|")
            expected = [D(cases[rule, w, feed, micro][0]["net"]) for w in ("full", "restart")]
            self.assertEqual(D(stats["delta"]), expected[0]-expected[1])

    def test_all_five_categories(self):
        d = [lot(-47, ".19"), lot(-5, ".04", 5), lot(31), lot(61, ".02"), lot(91, "-.03")]
        r = [lot(31), lot(61, "-.01"), lot(121, "-.02")]
        out = compare(d, r)
        for key in ("carry", "exact", "changed", "full_only", "reset_only"):
            self.assertEqual(out[key+"_n"], 1)
        self.assertEqual(D(out["exact_net"]), D(".01"))
        self.assertEqual(D(out["changed_delta"]), D(".03"))
        self.assertEqual(D(out["reset_only_net"]), D("-.02"))
        self.assertEqual(D(out["delta"]), D(".06"))

    def test_entry_at_boundary_is_new(self):
        out = compare([lot(0)], [])
        self.assertEqual((out["carry_n"], out["full_only_n"]), (0, 1))

    def test_original_balance_and_format_do_not_change_terms(self):
        d = dict(lot(1), settled="8.91", window="full")
        r = dict(lot(1), units="1.000", settled="8.01", window="restart")
        out = compare([d], [r])
        self.assertEqual((out["exact_n"], out["changed_n"]), (1, 0))
        self.assertEqual(D(out["delta"]), 0)

    def test_different_exit_or_lot_can_leave_net_unchanged(self):
        d = [lot(1), lot(31), lot(61)]
        r = [lot(1, duration=4), dict(lot(31), units="1.1"), dict(lot(61), cap=".61")]
        out = compare(d, r)
        self.assertEqual(out["changed_n"], 3)
        self.assertEqual(D(out["changed_delta"]), 0)

    def test_different_coin_or_entry_is_unpaired(self):
        d = [lot(1), lot(31)]
        r = [lot(1, symbol="XRP"), dict(lot(32), decision=lot(31)["decision"])]
        out = compare(d, r)
        self.assertEqual((out["full_only_n"], out["reset_only_n"], out["changed_n"]), (2, 2, 0))

    def test_duplicate_identity(self):
        with self.assertRaises(ValueError):
            compare([lot(1), lot(1)], [])

    def test_malformed_boundary_or_restart(self):
        with self.assertRaises(ValueError):
            compare([], [lot(-5)])
        with self.assertRaises(ValueError):
            compare([dict(lot(1), exit="2026-12-01T00:00Z")], [])

    def test_invalid_proceeds(self):
        with self.assertRaises(ValueError):
            compare([dict(lot(1), net=".02")], [])

    def test_missing_ledger(self):
        cases = accounts()
        cases.popitem()
        with self.assertRaises(ValueError):
            analyze(cases)


if __name__ == "__main__":
    unittest.main()
