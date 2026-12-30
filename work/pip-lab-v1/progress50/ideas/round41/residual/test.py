"""Synthetic no-sale cases. No account reader runs on import."""
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute41 import attribute37


def ledger(coin="", gain=None):
    t = "2001-01-01T00:00Z"
    status = ("close" if coin else "blank") if gain is None else "bought"
    sales = {}
    if gain is not None:
        sales[t] = dict(symbol=coin, cap=".62", entry="2001-01-01T01:00Z",
                        exit="2001-01-02T01:00Z", reason="time", net=gain, units=1,
                        debit=".5", credit=D(".5")+gain, buy=".499", sell=D(".501")+gain,
                        settled=D(8)+gain, gross=D(".002")+gain)
    return sales, {t: dict(symbol=coin, status=status)}, {t: coin}


def compare(a, b):
    return attribute37.compare(a[0], b[0], a[1], b[1], a[2], b[2])


class EmptyAccounts(unittest.TestCase):
    def test_no_trade(self):
        summary, reasons, daily, revised = compare(ledger(), ledger("BTC"))
        self.assertTrue(all(v == 0 for v in summary))
        self.assertTrue(all(r[2] == 0 for r in reasons))
        for account in (daily, revised):
            self.assertEqual(account["sales"], 0)
            self.assertEqual(account["top"], "")
            self.assertEqual(account["best"], 0)
            self.assertEqual([account[x] for x in ("cash", "no_best", "no_asset", "no_zec")], [8]*4)

    def test_loss_removed(self):
        a, b = ledger("ZEC", D("-.02")), ledger()
        row, reasons, _, revised = compare(a, b)
        self.assertEqual(row[4:], [1, D(".02"), 0, 0, D(".02"), D(".02"), 0])
        self.assertIn(["removed", "blank", 1, 0, 0, D(".02")], reasons)
        self.assertEqual(revised["zec_count"], 0)

    def test_gain_added(self):
        row, reasons, _, revised = compare(ledger("BTC"), ledger("ETH", D(".03")))
        self.assertEqual(row[6:], [1, D(".03"), D(".03"), 0, D(".03")])
        self.assertIn(["added", "close", 1, 0, 1, D(".03")], reasons)
        self.assertEqual(revised["top"], "ETH")
        self.assertEqual(revised["no_zec"], D("8.03"))
        self.assertEqual(revised["no_asset"], D(8))

    def test_identical_and_switched(self):
        a = ledger("ZEC", D(".02"))
        self.assertEqual(compare(a, a)[0][:4], [1, 0, 0, 0])
        row = compare(a, ledger("XRP", D("-.01")))[0]
        self.assertEqual(row[:4], [0, 0, 1, D("-.03")])
        self.assertEqual(row[-3:], [D("-.03"), D("-.02"), D("-.01")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
