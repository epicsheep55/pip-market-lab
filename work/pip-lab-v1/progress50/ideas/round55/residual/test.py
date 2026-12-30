"""Exercise the prior synthetic suite and all nine tables on invented records."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute55 import fixed, prior, tables

assert sha256((prior / "test.py").read_bytes()).hexdigest() == (
    "3e50816b8cc8cb2a58f357907a94b026f47c21c38d49a35567286a5ceda7e69b")
Reconcile = run_path(str(prior / "test.py"))["Reconcile"]


def synthetic(symbol, gain, delay=1):
    times = [(datetime(2025,8,1,tzinfo=UTC)+timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
             for h in range(0,1948*6,6)]
    t = "2026-08-01T00:00Z"
    choices = {d: {"kucoin": symbol if d==t else "", "binance": symbol if d==t else ""} for d in times}
    accounts, books, reviews = {}, {}, {}
    for k in fixed.KEYS:
        scope = times if k[0] == "full" else times[-488:]
        reviews[k] = {d: {"symbol": choices[d][k[1]], "status": "bought" if d==t else "blank"}
                      for d in scope}
        amount = D(gain)
        books[k] = {t: dict(symbol=symbol, entry=f"2026-08-01T{delay:02d}:00Z",
                            exit=f"2026-08-02T{delay:02d}:00Z", reason="time", debit=".50",
                            credit=D(".50")+amount, net=amount, gross=amount+D(".002"),
                            units="1", buy=".499", sell=D(".501")+amount,
                            cap=".62", settled=D(8)+amount)}
        accounts[k] = {"": dict(missing="0", unresolved="0", sales="1", cash=D(8)+amount,
                                no_zec=D(8) if symbol=="ZEC" else D(8)+amount,
                                top=symbol if amount > 0 else "", no_best=D(8)+min(amount,0),
                                no_asset=D(8)+min(amount,0))}
    return accounts, books, reviews, choices


class Wrapping(unittest.TestCase):
    def test_both_comparisons_and_overlap(self):
        daily = synthetic("ETH", ".03")
        previous = synthetic("ZEC", ".02")
        current = synthetic("ZEC", ".02")
        result = tables(daily, previous, current)
        self.assertEqual(len(result["R47.csv"]), 9)
        self.assertEqual(len(result["Repeated.csv"]), 13)
        for row in result["Attribution.csv"][1:]:
            self.assertEqual([row[5], row[11]], [1, D("-.01")])
        for row in result["R47.csv"][1:]:
            self.assertEqual([row[3], row[11]], [1, 0])
        for row in result["Repeated.csv"][-4:]:
            self.assertEqual([row[0], row[6]], ["PIP-409", 1])

    def test_reject_delayed_fill(self):
        a = synthetic("ETH", ".03")
        with self.assertRaises(AssertionError):
            tables(a, a, synthetic("ETH", ".03", delay=2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
