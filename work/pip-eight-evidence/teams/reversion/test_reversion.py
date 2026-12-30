import json
from math import floor, sqrt
import unittest
import reversion as r
from reversion import CH, D, L, S, T, U, m


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.t = m.stamp("2025-02-01")
        self.a = self.t - CH - S
        self.b = self.t - S
        self.q = {self.a: (100, 100, 100, 100, 1000), self.b: (102, 102, 102, 102, 500)}
        self.sums = {self.t - (i + 2) * CH: [4, 430, 100**2 + 3*110**2] for i in range(28)}

    def test_actual_volume_weighting(self):
        mu, band = r.reference(self.sums, self.t)
        self.assertEqual(mu, 107.5)
        self.assertAlmostEqual(band, 107.5 - 1.5 * sqrt(18.75))

    def test_prior_band_stays_fixed(self):
        before = r.signal(self.q, self.sums, self.t)
        self.assertGreater(before["reference_stress_net"], 0)
        self.sums[self.t-CH] = [1000000, 1, 1]
        self.q[self.t] = self.q[self.t + S] = (50, 1000, 1, 1, 1)
        self.assertEqual(r.signal(self.q, self.sums, self.t), before)

    def test_recapture_and_liquidity(self):
        _, band = r.reference(self.sums, self.t)
        self.q[self.b] = (100, 102, 100, band, 500)
        self.assertIsNotNone(r.signal(self.q, self.sums, self.t))
        for previous, close, turnover in [(100, 101, 500), (band, 102, 500), (100, 102, 499),
                                          (100, 107.5, 500), (100, 107, 500)]:
            self.q[self.a] = (100, 102, 100, previous, 500)
            self.q[self.b] = (100, 110, 100, close, turnover)
            self.assertIsNone(r.signal(self.q, self.sums, self.t))

    def test_exact_margin_with_costs(self):
        # With SOL at $100, $0.71 principal + $0.0804475 wrap and entry fee fits.
        raw = floor(.71 / 100 * .999 * L)
        usd = floor(raw / L * 107.5 * .999 * .99 * U)
        self.assertAlmostEqual(r.margin(100, 107.5), (usd - 710000)/U - .00005*207.5)
        self.assertLess(r.margin(100, 102), 0.)

    def test_missing_candle_fails_closed(self):
        stop = self.t + 4 * D
        bars = {k: self.q[self.a] for k in range(self.t-CH-7*D, stop, S)}
        r.check_bars(bars, self.t, stop)
        del bars[self.t+2*S]
        with self.assertRaises(ValueError):
            r.check_bars(bars, self.t, stop)

    def test_delay_and_worst_stop(self):
        q = {self.t: self.q[self.a], self.t + S: (101, 125, 80, 101, 1000),
             self.t + 4*D - S: self.q[self.a]}
        trade = m.path(q, [self.t], self.t, self.t+4*D, m.CASES["primary"])["trades"][0]
        self.assertEqual((trade["entry"], trade["exit"], trade["reason"]), (101, 80, "stop"))


@unittest.skipUnless((r.HERE/"summary.json").is_file(), "run after the replay")
class LedgerTests(unittest.TestCase):
    def test_reconcile_ledger(self):
        summary = json.loads((r.HERE / "summary.json").read_bytes())
        raw = (r.HERE / "ledger.json").read_bytes()
        self.assertEqual(summary["ledger_sha256"], m.sha(raw))
        self.assertEqual(summary["freeze_sha256"], m.sha((r.HERE / "freeze.json").read_bytes()))
        self.assertEqual(r.fingerprints(), m.read(r.PREFIX + "freeze.json")["files"])
        ledger = json.loads(raw)
        self.assertEqual(set(ledger), set(r.PERIODS))
        for period, record in ledger.items():
            self.assertNotIn("unresolved", record)
            lo, hi = m.bounds(period)
            p = summary["periods"][period]
            primary = record["cases"]["primary"]
            self.assertEqual(p["wins"], sum(t["net"] > 0 for t in primary["trades"]))
            self.assertAlmostEqual(p["no_best"], p["net"] - max(
                [t["net"] for t in primary["trades"]], default=0))
            self.assertEqual(p["n"], len(primary["trades"]))
            for mode, details in record["cases"].items():
                net = sum(t["net"] for t in details["trades"])
                self.assertAlmostEqual(p["net" if mode == "primary" else mode], net)
                seen, gas = lo-1, 10_000_000
                fee = m.CASES[mode].fee
                for idx, t in enumerate(details["trades"]):
                    self.assertGreater(t["signal"], seen)
                    self.assertEqual(t["buy"], t["signal"]+S)
                    self.assertLessEqual(t["buy"]+T, hi)
                    self.assertLessEqual(t["sell"], t["buy"]+T)
                    self.assertGreater(t["sell"], t["buy"])
                    seen = t["sell"]
                    cash = (t["cash_left"] - t["cash_out"] + t["cash_in"]) / U
                    cap = min(.82, .1 * (cash + gas/L*t["entry"]))
                    wrap = 0 if mode=="locked" and idx else m.TEMP
                    self.assertLessEqual(t["cash_in"]/U + (fee + wrap)/L*t["entry"], cap+1e-12)
                    self.assertGreaterEqual(gas-fee-wrap, 1_150_000)
                    self.assertGreaterEqual(t["cash_in"], 420_000)
                    gas -= 2*fee + (wrap if mode=="locked" else 0)
                    self.assertEqual(gas, t["gas_left"])
                    self.assertAlmostEqual(t["net"], (t["cash_out"]-t["cash_in"])/U
                                           - (t["entry"]+t["exit"])*fee/L - t["deposit"])


if __name__ == "__main__":
    unittest.main()
