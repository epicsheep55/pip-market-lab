"""Invented one-ticket settlements only."""
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from picked import COINS, Q, attribute, decision, display


def book(**outcomes):
    rows = {s: {"status": "close"} for s in COINS}
    for s, x in outcomes.items():
        if x in ("close", "open", "missing", "unresolved"):
            rows[s] = {"status": x}
        else:
            rows[s] = {"status": "ok", "net": x, "debit": ".50", "credit": D(".50")+D(x)}
    return rows


def sample():
    return [
        decision("ZEC", book(ZEC=".03", ETH=".01")),
        decision("ETH", book(ETH="-.01", ZEC=".03", BTC="-.02", BNB="0", SOL=".01")),
        decision("BTC", book(BTC="0", ZEC="-.01")),
        decision("BNB", book(BNB=".02", ZEC=".02")),
        decision("TAO", book(TAO=".09")),
        decision("SOL", book(XRP=".03")),
        decision("XRP", book(XRP="open", BTC=".01")),
    ]


class Picked(unittest.TestCase):
    def test_equal_dates(self):
        by, all_rows, no_zec = attribute(sample())
        self.assertEqual([all_rows[f] for f in ("picks", "eligible", "matched")], [7, 5, 4])
        self.assertEqual(all_rows["gap_sum"], Q(".015"))
        self.assertEqual(all_rows["gap_mean"], Q(".00375"))
        self.assertEqual(by["ZEC"]["contribution"], Q(".005"))
        self.assertEqual(by["ETH"]["peer_mean"], Q(".005"))
        self.assertEqual(no_zec["gap_mean"], Q(-1, 600))
        self.assertEqual(no_zec["matched"], 3)
        self.assertEqual(no_zec["peer_mean"], Q(".005"))

    def test_ties_are_not_wins(self):
        _, a, _ = attribute(sample())
        self.assertEqual([a[f] for f in ("peer_wins", "peer_ties", "cash_wins", "cash_ties")], [2, 1, 2, 1])

    def test_no_peer_or_refused(self):
        by, a, _ = attribute(sample()[4:])
        self.assertEqual([a[f] for f in ("no_peer", "open", "close", "matched")], [1, 1, 1, 0])
        self.assertEqual(display(a["gap_mean"]), "")
        self.assertIsNone(by["TAO"]["contribution"])

    def test_distinguish_none_fit(self):
        _, a, _ = attribute(sample() + [decision("ETH", book())])
        self.assertEqual([a[f] for f in ("no_peer", "none_fit", "refused_with_peers", "matched_peers")],
                         [1, 1, 2, 7])

    def test_missing_blocks_known_pair(self):
        rows = book(BTC=".02", ETH=".01", XRP="unresolved")
        del rows["BNB"]
        by, a, n = attribute(sample() + [decision("BTC", rows)])
        self.assertEqual([a[f] for f in ("blocked", "missing_terms", "unresolved_terms", "matched")], [1, 1, 1, 4])
        self.assertIsNone(a["gap_mean"])
        self.assertIsNone(n["gap_mean"])
        self.assertIsNone(by["ZEC"]["contribution"])

    def test_missing_nominee(self):
        _, a, _ = attribute([decision("BTC", book(BTC="missing", XRP=".05"))])
        self.assertEqual([a[f] for f in ("blocked", "eligible", "missing_pick")], [1, 0, 1])

    def test_exact_thirds(self):
        d = decision("BTC", book(BTC="0", ETH=".01", ZEC="0", BNB="0"))
        self.assertEqual(d.peer_mean, Q(1, 300))
        self.assertEqual(display(d.peer_mean), "0.003333333333333")

    def test_inconsistent_cashflow(self):
        x = book(ETH=".01", ZEC=".01")
        x["ETH"]["credit"] = ".52"
        with self.assertRaises(AssertionError):
            decision("ETH", x)


if __name__ == "__main__":
    unittest.main(verbosity=2)
