"""Synthetic paired controls. All prices, proceeds and decisions are invented."""
from datetime import datetime, timedelta
from decimal import Decimal as D
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(day, lag, net, coin="ETH"):
    decision = datetime(2026, 8, 1) + timedelta(days=day-1)
    def time(h):
        return (decision+timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
    return dict(decision=time(0), symbol=coin, lag=str(lag), entry=time(lag),
                exit=time(lag+24), reason="time", units="1", buy=".49", sell=".53",
                debit=".50", credit=str(D(".50")+D(net)), net=net)


def path(rows):
    return dict(sales=rows, reviews=[], cash=str(D(8)+sum(D(r["net"]) for r in rows)), halt="")


def example():
    cases, paths = {}, {}
    for w in ("full", "restart"):
        for m in ("0", "200"):
            for f in ("kucoin", "binance"):
                key = w, f, m
                if f == "kucoin":
                    a = [sale(1, 1, ".01"), sale(3, 1, "-.01", "BTC"), sale(5, 1, ".01")]
                    b = [sale(1, 2, ".03"), sale(3, 2, ".03", "BTC"), sale(7, 2, ".02")]
                else:
                    a = [sale(1, 1, ".04"), sale(3, 1, ".01", "ZEC")]
                    b = [sale(1, 2, ".02"), sale(3, 2, "-.02", "ZEC")]
                cases[key] = {1: dict(sales=a), 2: dict(sales=b)}
                for name, rows in (("one", a), ("two", b), ("odd", b), ("even", a)):
                    paths[(*key, name)] = path([r.copy() for r in rows])
    return cases, paths


class Gap(unittest.TestCase):
    def test_eight_panels(self):
        out = json.loads(json.dumps(analyze(*example())))
        self.assertEqual(len(out), 8)
        for name, v in out.items():
            self.assertTrue(v["supported"])
            self.assertEqual((v["joint_entries"], v["same_lag"], v["different_symbol_times"]),
                             (1, 1, 1))
            self.assertEqual(D(v["gap_delta"]), D(".12") if name.endswith("odd") else 0)

    def test_shared_separate_lost_added(self):
        v = analyze(*example())["full|0|odd"]
        self.assertEqual((D(v["kucoin_delta"]), D(v["binance_delta"])), (D(".07"), D("-.05")))
        self.assertEqual((D(v["shared_gap_delta"]), D(v["other_gap_delta"])), (D(".04"), D(".08")))
        self.assertEqual((v["kucoin_added"], v["kucoin_lost"]), (1, 1))
        self.assertEqual((v["kucoin_only"], v["binance_only"]), (2, 1))

    def test_lost_originally_joint_event(self):
        cases, paths = example()
        key = ("full", "kucoin", "0", "odd")
        paths[key] = path(paths[key]["sales"][1:])
        v = analyze(cases, paths)["full|0|odd"]
        self.assertEqual((v["common_both_controls"], v["stable_retained"]), (1, 0))
        self.assertEqual((D(v["shared_gap_delta"]), D(v["retained_gap_delta"])), (D(".01"), 0))

    def test_repeat_lot_ignores_balance(self):
        cases, paths = example()
        rows = paths["restart", "kucoin", "200", "even"]["sales"]
        rows[0]["settled"] = "8.01"
        rows[1]["units"] = ".99"
        v = analyze(cases, paths)["restart|200|even"]["kucoin_repeats"]
        self.assertEqual((v["n"], v["same_event"], v["same_lag"], v["exact"]), (3, 3, 3, 2))

    def test_halt_withholds_only_affected_mix(self):
        cases, paths = example()
        paths["full", "binance", "0", "odd"].update(halt="2026-08-01T00:00Z", cash=None)
        out = analyze(cases, paths)
        self.assertFalse(out["full|0|odd"]["supported"])
        self.assertIsNone(out["full|0|odd"]["gap_delta"])
        self.assertTrue(out["full|0|even"]["supported"])
        self.assertFalse(out["restart|0|odd"]["binance_repeats"]["supported"])

    def test_31st_and_first_both_odd(self):
        cases, paths = example()
        for f in ("kucoin", "binance"):
            paths["full", f, "0", "odd"] = path([sale(31, 2, ".01"), sale(32, 2, ".02")])
        self.assertEqual(analyze(cases, paths)["full|0|odd"]["same_lag"], 2)

    def test_wrong_lag(self):
        cases, paths = example()
        paths["full", "kucoin", "0", "odd"]["sales"][0]["lag"] = "1"
        with self.assertRaises(ValueError):
            analyze(cases, paths)

    def test_duplicate(self):
        cases, paths = example()
        rows = paths["full", "kucoin", "0", "odd"]["sales"]
        rows.append(rows[0])
        with self.assertRaises(ValueError):
            analyze(cases, paths)

    def test_wrong_control_terms(self):
        cases, paths = example()
        paths["full", "kucoin", "0", "one"]["sales"][0]["units"] = ".98"
        with self.assertRaises(ValueError):
            analyze(cases, paths)

    def test_wrong_cash_difference(self):
        cases, paths = example()
        paths["full", "kucoin", "0", "odd"]["cash"] = "8"
        with self.assertRaises(ValueError):
            analyze(cases, paths)


if __name__ == "__main__":
    unittest.main()
