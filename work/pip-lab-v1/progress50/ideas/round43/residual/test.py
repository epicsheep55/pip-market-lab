"""Invented records only. History and accounts are never loaded."""
from datetime import datetime, UTC
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute43 import compare, D, H, stamp


def instant(h):
    return stamp(datetime(2001, 1, 1, tzinfo=UTC) + h*H)


def records(a, b, coins):
    picks = {instant(h): coins.get(h, "") for h in range(0, 150, 6)}

    def ledger(lines):
        book, reviews, renewals = {}, {}, {}
        cash = D(8)
        for h, exit_hour, gain, extra, units in lines:
            t = instant(h)
            cash += D(gain)
            debit = D(units) * D(".5")
            book[t] = dict(symbol=picks[t], entry=instant(h+1), exit=instant(exit_hour),
                           reason="time" if exit_hour-h == (49 if extra else 25) else "stop",
                           units=units, buy=".499", sell=(debit+D(gain))/D(units)+D(".001"),
                           debit=debit, credit=debit+D(gain), net=gain, gross=D(gain)+D(".002"),
                           cap=".62" if units == "1" else ".46", settled=cash)
            status = "extended" if extra else ("stopped" if exit_hour < h+24 else "different")
            renewals[t] = dict(symbol=picks[t], review=instant(h+24), fresh=picks[instant(h+18)],
                               status=status)
        for t, coin in picks.items():
            occupied = any(x["entry"] <= t <= x["exit"] for x in book.values())
            status = "blank" if not coin else "busy" if occupied else "bought" if t in book else "close"
            reviews[t] = dict(symbol=coin, status=status)
        return book, reviews, renewals

    old, before, _ = ledger(a)
    new, after, renewals = ledger(b)
    return old, new, before, after, picks, renewals


def chain():
    return records([(0, 25, ".02", False, "1"), (30, 55, ".04", False, "1"),
                    (60, 85, "-.03", False, "1"), (96, 121, ".01", False, "1")],
                   [(0, 49, ".05", True, "1"), (54, 79, "-.01", False, "1"),
                    (96, 121, ".01", False, "1")],
                   {0: "ZEC", 18: "ZEC", 30: "ETH", 54: "SOL", 60: "BTC", 96: "BTC"})


class Attribution(unittest.TestCase):
    def test_delay_then_displacement(self):
        result, groups, old, new = compare(*chain())
        self.assertEqual(result[:10], [2, 1, D(".03"), 2, D("-.01"), 1, D("-.01"),
                                      D(".01"), D(".03"), D("-.02")])
        self.assertEqual(result[10:], [1, 0, 0, 1, 1, 1, 0, 0, 0, 0])
        self.assertEqual(groups["other"][7], D("-.02"))
        self.assertEqual([old["cash"], new["cash"]], [D("8.04"), D("8.05")])
        self.assertEqual([new["no_best"], new["no_asset"], new["no_zec"]], [8, 8, 8])

    def test_committed_but_stopped_same_hour(self):
        a = [(0, 24, "-.08", False, "1")]
        b = [(0, 24, "-.08", True, "1")]
        result = compare(*records(a, b, {0: "ETH", 18: "ETH"}))[0]
        self.assertEqual(result[1], 0)
        self.assertEqual(result[10:], [1, 0, 0, 0, 0, 1, 1, 0, 0, 0])

    def test_daily_expiry_now_stop(self):
        a = [(0, 25, ".01", False, "1")]
        b = [(0, 25, "-.08", True, "1")]
        result = compare(*records(a, b, {0: "ETH", 18: "ETH"}))[0]
        self.assertEqual(result[:3], [1, 1, D("-.09")])

    def test_resize_separate(self):
        a = [(0, 25, ".02", False, "1")]
        b = [(0, 49, ".03", True, ".9")]
        result = compare(*records(a, b, {0: "ETH", 18: "ETH"}))[0]
        self.assertEqual(result[1:3], [0, 0])
        self.assertEqual(result[11:13], [1, D(".01")])

    def test_blocker_and_exit_hour(self):
        books = chain()
        books[1][instant(0)].update(exit=instant(30), reason="stop")
        compare(*books)
        books[1][instant(0)]["exit"] = instant(29)
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_wrong_nominee(self):
        books = chain()
        books[5][instant(0)]["fresh"] = "BTC"
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_beyond_extension(self):
        books = chain()
        books[1][instant(0)]["exit"] = instant(50)
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_late_extension_committed(self):
        a = [(102, 127, ".02", False, "1")]
        b = [(102, 151, ".04", True, "1")]
        with self.assertRaises(AssertionError):
            compare(*records(a, b, {102: "BTC", 120: "BTC"}))

    def test_sizing_refusal_separate(self):
        a = [(0, 25, ".01", False, "1")]
        b = [(30, 55, ".02", False, "1")]
        result = compare(*records(a, b, {0: "BTC", 30: "ETH"}))[0]
        self.assertEqual(result[-2:], [1, 1])
        self.assertEqual(result[13:15], [0, 0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
