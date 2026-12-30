"""Synthetic causal checks and optional audit of the completed ledger."""
import json
import unittest
import travel as m


def evaluate(closes, turnover):
    return m.turn([round(p*m.UNIT) for p in closes], [round(v*m.UNIT) for v in turnover],
                  0, len(closes))


class Turns(unittest.TestCase):
    p = [106.5, 103, 101, 100, 101, 103]
    v = [800, 50000, 1300, 1700, 900, 500]

    def test_same_band(self):
        status, event = evaluate(self.p, self.v)
        self.assertEqual(status, "signal")
        self.assertEqual(event, (0, 1, 3, 5, 3000*m.UNIT, 1400*m.UNIT))

    def test_turnover_ties_block(self):
        self.assertEqual(evaluate(self.p, self.v[:4]+[2500, 500])[0], "turnover")
        self.assertEqual(evaluate(self.p, self.v[:4]+[2500, 501])[0], "turnover")

    def test_recent_crossing_and_latest_extremes(self):
        p = [107, 107, 103, 102, 103, 100, 100, 103]
        _, event = evaluate(p, [1000]*7+[510])
        self.assertEqual(event[:4], (1, 4, 6, 7))

    def test_decline_boundary(self):
        self.assertEqual(evaluate([100, 94, 96.82], [1000, 900, 500])[0], "signal")
        self.assertEqual(evaluate([100, 94.01, 96.84], [1000, 900, 500])[0], "shallow")
        self.assertEqual(evaluate([100, 94, 96.81], [1000, 900, 500])[0], "no_fresh_recovery")

    def test_new_decline_cancels(self):
        self.assertEqual(evaluate(self.p+[99], self.v+[500])[0], "no_fresh_recovery")

    def test_freshness(self):
        self.assertEqual(evaluate(self.p+[103]*71, self.v+[500]*71)[0], "signal")
        self.assertEqual(evaluate(self.p+[103]*72, self.v+[500]*72)[0], "no_fresh_recovery")

    def test_liquidity(self):
        self.assertEqual(evaluate(self.p, self.v[:-1]+[499.99])[0], "liquidity")

    def fixture(self):
        lo, hi = 10*m.D, 15*m.D
        q = {k: (106.5, 106.5, 106.5, 106.5, 1000) for k in range(lo-m.HISTORY, hi, m.S)}
        for j, (p, v) in enumerate(zip(self.p, self.v)):
            q[lo-(6-j)*m.S] = (p, p, p, p, v)
        return q, lo, hi

    def test_no_future_or_repeat(self):
        q, lo, hi = self.fixture()
        events, counts = m.decisions(q, lo, hi)
        self.assertEqual([e["signal"] for e in events], [lo])
        self.assertEqual(events[0]["recovery"]["close_time"], lo)
        self.assertEqual(sum(counts.values()), 8)
        q[lo] = (50, 50, 50, 50, 500000)
        self.assertEqual(m.decisions(q, lo, hi)[0][0], events[0])
        trade = m.n.path(q, [lo], lo, hi, m.n.CASES["primary"])["trades"][0]
        self.assertEqual(trade["buy"], lo+m.S)
        self.assertEqual(trade["entry"], 106.5)

    def test_missing_or_inactive(self):
        q, lo, hi = self.fixture()
        q[hi-m.S] = (100, 100, 100, 100, 0)
        with self.assertRaises(ValueError):
            m.decisions(q, lo, hi)
        del q[lo-m.HISTORY]
        with self.assertRaises(ValueError):
            m.decisions(q, lo, hi)

    @unittest.skipUnless((m.HERE / "summary.json").is_file(), "run historical replay first")
    def test_ledger(self):
        summary = json.loads((m.HERE / "summary.json").read_bytes())
        raw = (m.HERE / "ledger.json").read_bytes()
        self.assertEqual(summary["ledger_sha256"], m.sha(raw))
        for key, row in json.loads(raw)["periods"].items():
            actual = summary["periods"][key]
            by_time = {e["signal"]: e for e in row["events"]}
            lo, hi = m.n.bounds(key)
            for signal, event in by_time.items():
                self.assertTrue(lo <= signal <= hi-m.S-m.T)
                self.assertTrue(signal-m.CH < event["recovery"]["close_time"] <= signal)
                self.assertLess(event["up_usdc"], event["down_usdc"])
            for label, path in row["cases"].items():
                last, net = lo-1, 0
                for tr in path["trades"]:
                    t = tr["signal"]
                    self.assertIn(t, by_time)
                    self.assertGreater(t, last)
                    self.assertEqual(tr["buy"], t+m.S)
                    self.assertTrue(tr["buy"] < tr["sell"] <= min(hi, tr["buy"]+m.T))
                    net += (tr["cash_out"]-tr["cash_in"])/1e6-tr["fee"]-tr["deposit"]
                    last = tr["sell"]
                self.assertAlmostEqual(path["net"], net)
                self.assertEqual(path["n"]+sum(path["skipped"].values()), len(by_time))
                if label == "primary":
                    self.assertEqual(actual["n"], path["n"])
                    self.assertEqual(actual["wins"], sum(r["net"] > 0 for r in path["trades"]))
                    self.assertAlmostEqual(actual["net"], net)
                    self.assertAlmostEqual(actual["no_best"], net-max((r["net"] for r in path["trades"]), default=0))
                if label == "stress":
                    self.assertAlmostEqual(actual["stress"], net)


if __name__ == "__main__":
    unittest.main()
