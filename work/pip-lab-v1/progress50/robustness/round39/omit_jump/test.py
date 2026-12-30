import json
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def stamp(day):
    return f"2026-08-{day:02d}T00:00Z"


def sale(day, feed, value, root=None, micro="0", symbol="ETH"):
    amount = D(value)
    return dict(window="restart", mode="daily", decision=stamp(day), signal=feed, execution=feed,
                symbol=symbol, micro=micro, pair="shared" if root is None else "unshared",
                root="" if root is None else stamp(root), units="2", c1="1", o1=str(1 + amount),
                net=value, marks={h: dict(net=value, gross=str(3 * amount)) for h in (1, 4, 12, 24)})


def ledger():
    return [sale(1, "kucoin", ".01"), sale(1, "binance", ".02"),
            sale(3, "kucoin", ".04", 3), sale(3, "binance", ".10", 3, symbol="SOL"),
            sale(5, "binance", ".01", 3, symbol="ZEC"), sale(7, "kucoin", ".03", 7)]


class Chains(unittest.TestCase):
    def test_complete_two_feed_chain_reversal(self):
        x = json.loads(json.dumps(analyze(ledger()), allow_nan=False))["0"]
        self.assertEqual((x["n_roots"], x["largest"], x["largest_roots"]), (2, 3, [stamp(3)]))
        omitted = x["removed"][stamp(3)]
        self.assertEqual(omitted["removed_by_feed"], {"binance": 2, "kucoin": 1})
        self.assertEqual(D(x["baseline"]["all"]["net24"]), D(".05"))
        for group, expected in (("all", D("-.02")), ("unmatched", D("-.03"))):
            for k, multiple in (("wait", 2), ("first", 3), ("net24", 1)):
                self.assertEqual(D(omitted[group][k]), multiple * expected)
                self.assertTrue(omitted["sign_changes"][group][k] and omitted["reversals"][group][k])
        self.assertFalse(x["removed"][stamp(7)]["reversals"]["all"]["net24"])

    def test_zero_is_not_a_reversal(self):
        x = analyze(ledger()[:-1])["0"]["removed"][stamp(3)]
        self.assertEqual(x["unmatched"]["first"], "0")
        self.assertTrue(x["sign_changes"]["unmatched"]["first"])
        self.assertFalse(x["reversals"]["unmatched"]["first"])
        self.assertFalse(x["sign_changes"]["all"]["first"])

    def test_fees_separate_and_order_irrelevant(self):
        cells = ledger() + [sale(1, "kucoin", "-.1", micro="200"), sale(1, "binance", "-.2", micro="200")]
        actual = analyze(cells)
        self.assertEqual(actual, analyze(cells[::-1]))
        self.assertEqual(actual["0"], analyze(ledger())["0"])
        self.assertEqual(actual["200"]["n_roots"], 0)
        self.assertEqual(actual["200"]["largest_roots"], [])
        self.assertEqual(D(actual["200"]["baseline"]["all"]["net24"]), D("-.1"))

    def test_largest_ties_preserved(self):
        x = analyze([sale(1, "binance", ".1", 1), sale(5, "kucoin", ".2", 5)])["0"]
        self.assertEqual(x["largest_roots"], [stamp(1), stamp(5)])

    def test_shared_gap_can_mask_unmatched_reversal(self):
        rows = ledger()
        rows[1] = sale(1, "binance", ".2")
        x = analyze(rows)["0"]["removed"][stamp(3)]["reversals"]
        self.assertTrue(x["unmatched"]["net24"])
        self.assertFalse(x["all"]["net24"])

    def test_malformed_records(self):
        for key, bad in (("root", stamp(8)), ("root", ""), ("pair", "shared"),
                         ("execution", "binance"), ("units", "0"), ("c1", "NaN"), ("net", "4")):
            rows = ledger()
            rows[-1][key] = bad
            with self.subTest(field=key), self.assertRaises(ValueError):
                analyze(rows)
        rows = ledger()
        del rows[0]["marks"][4]
        with self.assertRaises(ValueError):
            analyze(rows)
        with self.assertRaises(ValueError):
            analyze(ledger() + ledger()[:1])
        with self.assertRaises(ValueError):
            analyze(ledger()[:1])


if __name__ == "__main__":
    unittest.main()
