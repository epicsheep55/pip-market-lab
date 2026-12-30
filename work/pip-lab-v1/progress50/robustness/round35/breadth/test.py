"""Synthetic validation. No sale prices or new trading paths are calculated."""
from decimal import Decimal as D
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(feed, day=1, coin="ETH", debit="0.5", units="1", nets=("0", ".02", "-.03", ".01")):
    base = f"2026-08-{day:02d}T"
    return dict(window="full", signal=feed, execution=feed, mode="daily", micro="0",
                decision=base+"00:00Z", symbol=coin, entry=base+"01:00Z", units=units,
                debit=debit, net=nets[-1], marks={
                    h: dict(net=n, credit=str(D(debit)+D(n)))
                    for h, n in zip((1, 4, 12, 24), nets)})


def compare(k, b):
    cases = {("full", "kucoin", "0"): k, ("full", "binance", "0"): b}
    return json.loads(json.dumps(analyze(cases)))["full|0"]


class Intersections(unittest.TestCase):
    def test_keys_and_exclusions(self):
        k = [sale("kucoin"), sale("kucoin", 2, "ZEC"), sale("kucoin", 3)]
        b = [sale("binance", 3), sale("binance", 2, "ETH"), sale("binance", 4)]
        b[-1]["entry"] = k[0]["entry"]
        out = compare(k, b)
        self.assertEqual(out["n"], 1)
        self.assertEqual(out["excluded"]["kucoin"], {"all": 2, "zec": 1, "other": 1})
        self.assertEqual(out["excluded"]["binance"], {"all": 2, "zec": 0, "other": 2})
        for m in out["marks"].values():
            self.assertEqual((m["all"]["n"], m["zec"]["n"], m["other"]["n"]), (1, 0, 1))

    def test_entry_required_and_empty_mean(self):
        b = sale("binance")
        b["entry"] = "2026-08-01T02:00Z"
        out = compare([sale("kucoin")], [b])
        self.assertEqual(out["n"], 0)
        self.assertIsNone(out["marks"]["1"]["all"]["kucoin_mean_return"])

    def test_means_use_recorded_debits(self):
        k = [sale("kucoin"), sale("kucoin", 2, "ZEC", ".6", nets=(".06",)*4)]
        b = [sale("binance", 2, "ZEC", units="2"), sale("binance")]
        out = compare(k, b)
        self.assertEqual(out["different_units"], 1)
        final = out["marks"]["24"]["all"]
        self.assertEqual(D(final["kucoin_net"]), D(".07"))
        self.assertEqual(D(final["kucoin_mean_net"]), D(".035"))
        self.assertEqual(D(final["kucoin_mean_return"]), D(".06"))
        self.assertEqual(D(final["binance_net"]), D(".02"))

    def test_zeros_and_opposites(self):
        v = compare([sale("kucoin")], [sale("binance", nets=(".02", "-.01", "-.02", ".01"))])
        self.assertEqual([(m["all"]["sign_disagreements"], m["all"]["opposite_signs"])
                          for m in v["marks"].values()], [(1, 0), (1, 1), (0, 0), (0, 0)])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            compare([sale("kucoin")] * 2, [sale("binance")])

    def test_missing_mark_even_when_excluded(self):
        k = sale("kucoin")
        del k["marks"][12]
        with self.assertRaises(ValueError):
            compare([k], [sale("binance", 2)])

    def test_conflicting_endpoint(self):
        with self.assertRaises(ValueError):
            compare([dict(sale("kucoin"), net="0")], [sale("binance")])

    def test_wrong_proceeds(self):
        k = sale("kucoin")
        k["marks"][4]["credit"] = ".555"
        with self.assertRaises(ValueError):
            compare([k], [sale("binance")])

    def test_crossed_feed(self):
        with self.assertRaises(ValueError):
            compare([dict(sale("kucoin"), signal="binance")], [sale("binance")])

    def test_absent_feed(self):
        with self.assertRaises(ValueError):
            analyze({("full", "kucoin", "0"): []})


if __name__ == "__main__":
    unittest.main()
