from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)
A = "daily", "full", "kucoin", "0"
B = "daily", "full", "kucoin", "200"
C = "daily", "full", "binance", "0"
D = "r25", "full", "kucoin", "0"
R = "daily", "restart", "kucoin", "0"


def fixture():
    return {k: [] for k in product(audit.RULES, audit.WINDOWS, audit.FEEDS, audit.FEES)}


def sale(net="0.02", coin="ZEC", entry="2026-08-01T01:00Z", end="2026-08-02T01:00Z"):
    return dict(symbol=coin, entry=entry, exit=end, net=net, debit="0.50",
                credit=str(Decimal("0.50") + Decimal(net)))


class Census(unittest.TestCase):
    def test_all_labels_collapsed(self):
        c = {k: [sale()] for k in fixture()}
        result = json.loads(json.dumps(audit.analyze(c)))
        self.assertEqual(set(result), {"full", "restart", "combined"})
        for w, n in (("full", 36), ("restart", 36), ("combined", 72)):
            for name in ("all", "wins", "zec", "zec_wins"):
                g = result[w][name]
                self.assertEqual((g["n"], g["endpoints"], g["entries"], g["simultaneous"],
                                  g["both_feeds"], g["days"], g["coin_days"]), (n, 2, 2, 1, 1, 1, 1))

    def test_strict_wins_and_mixed_signs(self):
        c = fixture()
        c[A], c[B], c[D] = [sale("0.000000000001")], [sale("-0.01")], [sale("0")]
        r = audit.analyze(c)["full"]
        self.assertEqual((r["all"]["mixed_sign_endpoints"], r["wins"]["n"],
                          r["wins"]["also_lost_endpoints"]), (1, 1, 1))

    def test_flat_is_not_loss(self):
        c = fixture()
        c[A], c[B] = [sale()], [sale("0")]
        r = audit.analyze(c)["full"]["zec"]
        self.assertEqual((r["mixed_sign_endpoints"], r["mixed_win_endpoints"]), (0, 1))

    def test_different_exits(self):
        c = fixture()
        c[A], c[B] = [sale()], [sale("-0.1", end="2026-08-01T03:00Z")]
        r = audit.analyze(c)["full"]["all"]
        self.assertEqual((r["endpoints"], r["entries"], r["mixed_sign_endpoints"]), (2, 1, 0))

    def test_day_can_merge_hours_and_coins(self):
        c = fixture()
        c[A], c[B], c[C] = [sale()], [sale(coin="ETH")], [sale(entry="2026-08-01T07:00Z")]
        r = audit.analyze(c)["full"]
        self.assertEqual((r["all"]["days"], r["all"]["coin_days"], r["all"]["simultaneous"],
                          r["zec_wins"]["n"]), (1, 2, 3, 2))

    def test_mixture_only_across_starts(self):
        c = fixture()
        c[A], c[R] = [sale()], [sale("-0.01")]
        result = audit.analyze(c)
        self.assertEqual([result[w]["all"]["mixed_sign_endpoints"] for w in
                          ("full", "restart", "combined")], [0, 0, 1])

    def test_missing_case(self):
        c = fixture()
        self.assertEqual(audit.analyze(c)["combined"]["wins"]["n"], 0)
        del c[A]
        with self.assertRaises(ValueError):
            audit.analyze(c)

    def test_bad_net(self):
        c = fixture()
        c[A] = [dict(sale(), net="0")]
        with self.assertRaises(ValueError):
            audit.analyze(c)

    def test_duplicate(self):
        c = fixture()
        c[A] = [sale(), sale()]
        with self.assertRaises(ValueError):
            audit.analyze(c)


if __name__ == "__main__":
    unittest.main()
