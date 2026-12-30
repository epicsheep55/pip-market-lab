"""Offline synthetic comparisons. No accounts are repriced."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze, _inside


def utc(hour):
    return (datetime(2026, 8, 1)+timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%MZ")


def sale(h, net, units="1", end=None):
    return dict(decision=utc(h-25), symbol="ETH", entry=utc(h-24), exit=utc(h if end is None else end),
                reason="time" if end is None else "stop", units=units, buy=".49", sell=".53",
                debit=".50", credit=str(D(".50")+D(net)), net=net)


def ledger(rows):
    return dict(sales=rows, cash=str(D(8)+sum(D(r["net"]) for r in rows)), account={})


def interval(h, net, count=1):
    return dict(start=utc(h), end=utc(h+168), net=net, count=count, ties=1)


def pair(a, b, first, second):
    base = "24", "restart", "kucoin", "0"
    high = (*base[:3], "200")
    return analyze({base: ledger(a), high: ledger(b)}, {base: first, high: second})["24|restart|kucoin"]


class Paired(unittest.TestCase):
    def test_stronger_window_moves(self):
        a = [sale(167, ".10"), sale(335, ".09")]
        b = [sale(167, ".08", ".9"), sale(335, ".0896")]
        r = pair(a, b, interval(0, ".10"), interval(168, ".0896"))
        self.assertTrue(r["window_moved"])
        self.assertEqual((r["shift_hours"], r["changed_lots"]), (168, 1))
        self.assertEqual(D(r["higher_on_base_net"]), D(".08"))
        self.assertEqual(D(r["reselection_delta"]), D(".0096"))
        self.assertEqual(D(r["higher_on_base_less_cash"]), D("8.0896"))
        self.assertEqual(D(r["higher_less_cash"]), D("8.08"))
        self.assertEqual(D(r["cash_delta"]), D("-.0204"))

    def test_earlier_tie_does_not_improve_net(self):
        a = [sale(167, ".09"), sale(335, ".10")]
        b = [sale(167, ".0896"), sale(335, ".0896", ".9")]
        r = pair(a, b, interval(168, ".10"), interval(0, ".0896"))
        self.assertTrue(r["base_start_still_best"])
        self.assertEqual(D(r["reselection_delta"]), 0)

    def test_later_tie_rejected(self):
        a = [sale(167, ".10"), sale(335, ".10")]
        with self.assertRaises(ValueError):
            pair(a, a, interval(0, ".10"), interval(168, ".10"))

    def test_transferred_losing_window_must_not_raise_balance(self):
        a = [sale(167, ".01"), sale(335, ".009")]
        b = [sale(167, "-.02", ".8"), sale(335, ".0086")]
        r = pair(a, b, interval(0, ".01"), interval(168, ".0086"))
        self.assertEqual(D(r["higher_on_base_less_cash"]), D("7.9886"))
        self.assertEqual(D(r["higher_less_cash"]), D("7.98"))

    def test_both_edges_and_changed_exit(self):
        a = [sale(168, ".10"), sale(335, ".02"), sale(336, "-.02")]
        self.assertEqual(_inside(dict(enumerate(a)), interval(168, ".12", 2)), {0, 1})
        a = [sale(168, ".10"), sale(335, ".02")]
        b = [sale(168, ".09", end=167), sale(335, ".0196")]
        r = pair(a, b, interval(168, ".12", 2), interval(0, ".09"))
        self.assertEqual((r["changed_exits"], r["changed_reasons"]), (1, 1))
        self.assertEqual(r["higher_on_base_count"], 1)

    def test_distinct_purchases_do_not_blend(self):
        r = pair([sale(167, ".03")], [sale(335, ".01")], interval(0, ".03"), interval(168, ".01"))
        self.assertEqual((r["common_entries"], r["base_only"], r["higher_only"]), (0, 1, 1))
        self.assertEqual(D(r["membership_delta"]), D("-.02"))

    def test_all_pairs_remain_separate(self):
        cases, best = {}, {}
        for k in product(("24","48","72"), ("full","restart"), ("kucoin","binance"), ("0","200")):
            n = ".10" if k[-1] == "0" else ".0996"
            cases[k] = ledger([sale(167, n)])
            best[k] = interval(0, n)
        r = json.loads(json.dumps(analyze(cases, best)))
        self.assertEqual(len(r), 12)
        self.assertTrue(all(D(v["unchanged_delta"]) == D("-.0004") for v in r.values()))

    def test_missing_fee_withheld(self):
        key = ("24","restart","kucoin","0")
        with self.assertRaises(ValueError):
            analyze({key: ledger([])}, {key: interval(0, "0", 0)})

    def test_incorrect_winner_amount(self):
        with self.assertRaises(ValueError):
            pair([], [], interval(0, ".01", 0), interval(0, "0", 0))

    def test_duplicate_purchase(self):
        with self.assertRaises(ValueError):
            pair([sale(167, ".02")]*2, [], interval(0, ".04", 2), interval(0, "0", 0))


if __name__ == "__main__":
    unittest.main()
