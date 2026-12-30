"""Synthetic checks and an independent audit of every generated trade."""
import json
from math import floor
import unittest

import volatility as v
from volatility import Bar, n


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.history = [Bar(101, 99, 100, 2)] * 14
        self.box = [Bar(102, 98, 101, 4)] * 4
        self.release = Bar(103, 101, 103, 2)
        self.window = self.history + self.box + [self.release]

    def test_thresholds_and_windows(self):
        event = v.signal(self.window, 500)
        self.assertEqual(event["atr"], 2)
        self.assertEqual(event["high"], 102)
        self.assertIsNone(v.signal(self.window, 499.99))
        self.assertIsNone(v.signal(self.window[:-1] + [Bar(110, 101, 102, 9)], 500))
        self.assertIsNone(v.signal(self.window[:-1] + [Bar(102.5, 101, 102.5, 1.5)], 500))
        wide = self.window.copy()
        wide[14] = Bar(102, 97.99, 101, 4.01)
        self.assertIsNone(v.signal(wide, 500))

    def test_true_range_includes_gap_and_excludes_future(self):
        q = {k: (100, 101, 99, 100, 500) for k in range(-n.CH, 0, n.S)}
        q[-n.CH - n.S] = (90, 90, 90, 90, 500)
        q[0] = (200, 300, 1, 250, 500)
        self.assertEqual(v.bar(q, 0), Bar(101, 99, 100, 11))
        q[-n.CH - n.S] = (110, 110, 110, 110, 500)
        self.assertEqual(v.bar(q, 0).tr, 11)

    def test_boundary_delay_and_missing_data(self):
        hi = n.T + n.CH
        q = {k: (100, 101, 99, 100, 500) for k in range(-19 * n.CH - n.S, hi, n.S)}
        for k in range(-5 * n.CH, -n.CH, n.S):
            q[k] = (100, 102, 98, 101, 500)
        for k in range(-n.CH, 0, n.S):
            q[k] = (101, 103, 101, 103, 500)
        q[0] = (104, 999, 1, 104, 0)
        events = v.candidates(q, 0, hi)
        self.assertEqual([t["signal"] for t in events], [0])
        self.assertEqual(events[0]["turnover"], 500)
        trade = n.path(q, [0], 0, hi, n.CASES["primary"])["trades"][0]
        self.assertEqual((trade["buy"], trade["sell"]), (n.S, n.S + n.T))
        self.assertEqual(trade["entry"], 100)
        del q[-19 * n.CH - n.S]
        with self.assertRaisesRegex(ValueError, "gap"):
            v.candidates(q, 0, hi)


class LedgerTests(unittest.TestCase):
    def test_reconcile(self):
        result = json.loads((v.HERE / "summary.json").read_bytes())
        ledger = json.loads((v.HERE / "ledger.json").read_bytes())
        self.assertEqual(v.hashes(), json.loads((v.HERE / "freeze.json").read_bytes())["files"])
        self.assertEqual(result["strategies_tested"], 1)
        self.assertEqual(tuple(result["periods"]), v.PERIODS)
        for p, detail in ledger.items():
            lo, hi = n.bounds(p)
            events = {e["signal"] for e in detail["candidates"]}
            self.assertEqual((detail["begin"], detail["end"]), (lo, hi))
            self.assertEqual(set(n.CASES), set(detail["cases"]))
            for key, case in detail["cases"].items():
                fr = n.CASES[key]
                prior, gas = lo - 1, 10_000_000
                amounts = []
                for i, t in enumerate(case["trades"]):
                    self.assertIn(t["signal"], events)
                    self.assertGreater(t["signal"], prior)
                    self.assertEqual(t["signal"] + 300, t["buy"])
                    self.assertLessEqual(t["buy"] + 72 * 3600, hi)
                    self.assertTrue(t["buy"] < t["sell"] <= t["buy"] + n.T)
                    prior = t["sell"]
                    x, y, principal = t["entry"], t["exit"], t["cash_in"]
                    cash = t["cash_left"] - t["cash_out"] + principal
                    if i:
                        self.assertEqual(cash, case["trades"][i-1]["cash_left"])
                    transient = 0 if fr.persist and i else 754475
                    self.assertGreaterEqual(principal, 420000)
                    self.assertLessEqual(principal, cash)
                    self.assertLessEqual(principal / 1e6 + (transient + 50000) / 1e9 * x,
                                         min(.82, .1 * (cash / 1e6 + gas / 1e9 * x)) + 1e-11)
                    self.assertGreaterEqual(gas - transient - 50000, 1150000)
                    locked = transient if fr.persist else 0
                    gas -= 100000 + locked
                    self.assertEqual(gas, t["gas_left"])
                    qty = floor((principal / 1e6) / x * (1 - fr.bps / 10000) * 1e9)
                    proceeds = floor(qty / 1e9 * y * (1 - fr.bps / 10000)
                                     * (1 - fr.extra / 10000) * 1e6)
                    self.assertEqual((qty, proceeds), (t["raw"], t["cash_out"]))
                    amount = (proceeds - principal) / 1e6 - (x+y) * .00005 - locked / 1e9 * x
                    self.assertAlmostEqual(t["net"], amount, places=12)
                    amounts.append(amount)
                self.assertEqual(len(amounts) + sum(case["skipped"].values()), len(events))
                self.assertAlmostEqual(sum(amounts), case["net"], places=11)
                self.assertAlmostEqual(sum(amounts) - max(amounts, default=0), case["no_best"], places=11)
                self.assertEqual((len(amounts), sum(a > 0 for a in amounts)), (case["n"], case["win"]))
            base = detail["cases"]["primary"]
            self.assertEqual(result["periods"][p],
                             dict(n=base["n"], wins=base["win"], net=base["net"],
                                  stress=detail["cases"]["stress"]["net"], no_best=base["no_best"]))


if __name__ == "__main__":
    unittest.main()
