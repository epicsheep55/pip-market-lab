"""Small synthetic tests of the ledger bridge, without a funded-file reader."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute35 import compare


def stamp(hour):
    return (datetime(2001, 1, 1, tzinfo=UTC) + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%MZ")


def example():
    picks = {stamp(t): s for t, s in ((0, "ZEC"), (12, "BTC"), (30, "ZEC"), (48, "ETH"), (78, "ZEC"))}

    def ledger(sales):
        data = {}
        for hour, why, amount in sales:
            t = stamp(hour)
            credit = D(".50") + D(amount)
            data[t] = dict(symbol=picks[t], entry=stamp(hour+1),
                           exit=stamp(hour+(8 if why == "early" else 25)), reason=why,
                           units="1", buy=".499", debit=".50", cap=".62", net=amount,
                           sell=credit+D(".001"), credit=credit, gross=D(amount)+D(".002"))
        flags = {t: dict(symbol=s, status="bought" if t in data else "busy") for t, s in picks.items()}
        return data, flags

    a, before = ledger([(0, "time", ".04"), (30, "time", "-.03"), (78, "time", ".04")])
    b, after = ledger([(0, "early", "-.01"), (12, "time", ".02"),
                       (48, "time", ".07"), (78, "time", ".04")])
    return a, b, before, after, picks


class Attribution(unittest.TestCase):
    def test_chain(self):
        summary, groups, a, b = compare(*example())
        self.assertEqual(summary, [2, 1, D("-.05"), 1, D(".03"), 2, D(".09"),
                                   D(".07"), D("-.02"), D(".09")])
        self.assertEqual(groups["other"][-2:], [1, 1])
        self.assertEqual([a[5], b[5]], [D("8.05"), D("8.12")])

    def test_busy_through_sale_hour(self):
        books = example()
        old = books[0][stamp(0)]
        old.update(exit=stamp(12), reason="stop")
        compare(*books)
        old.update(exit=stamp(11))
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_opening_before_same_hour_stop(self):
        books = example()
        books[0][stamp(0)].update(exit=stamp(8), reason="stop")
        for book in books[:4]:
            for h in (12, 30, 48):
                book.pop(stamp(h), None)
        result = compare(*books)[0]
        self.assertEqual(result[:3], [2, 1, D("-.05")])

    def test_fail_if_earlier_stop(self):
        books = example()
        books[0][stamp(0)].update(exit=stamp(7), reason="stop")
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_unchanged_entry_required(self):
        books = example()
        books[1][stamp(0)]["units"] = ".99"
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_busy_required(self):
        books = example()
        books[2][stamp(12)]["status"] = "close"
        with self.assertRaises(AssertionError):
            compare(*books)


if __name__ == "__main__":
    unittest.main(verbosity=2)
