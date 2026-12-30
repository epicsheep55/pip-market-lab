"""Synthetic causality tests plus optional completed-ledger checks."""
import csv
import json
import unittest
from unittest.mock import patch

import adaptive as A
from adaptive import N


class SelectorTests(unittest.TestCase):
    def setUp(self):
        self.q = {}
        for k in range(0, 20 * N.D, N.S):
            p = 100 + k / N.D * 3
            self.q[k] = (p, p, p, p, 1000)
        self.hi = 20 * N.D

    def test_closed_only(self):
        view = A.Closed(self.q, N.S)
        self.assertEqual(view[0][3], 100)
        with self.assertRaisesRegex(ValueError, "future"):
            view[N.S]

    def test_early_exit_hidden_even_if_target_hit(self):
        sel = A.Selector()
        self.q[N.S] = (100, 120, 100, 119, 1000)
        with patch.object(N, "flags", return_value=(1, 3)):
            sel.step(self.q, 0, 0, self.hi)
            # No trade reads are allowed while the full window is pending.
            sel.step({}, N.CH, 0, self.hi)
            sel.step({}, A.LAG, 0, self.hi)
            self.assertEqual(sel.audit, [])
            sel.step(self.q, A.LAG + N.S, 0, self.hi)
            self.assertEqual(len(sel.audit), 1)
            self.assertEqual(sel.audit[0]["trade"]["reason"], "target")
            self.assertEqual(sel.audit[0]["trade"]["sell"], 2 * N.S)
            self.assertEqual(sel.samples[1], sel.samples[3])

    def test_prefix_and_changed_future_identical(self):
        cutoff = 26 * N.CH
        early = {k: v for k, v in self.q.items() if k < cutoff}
        changed = {k: v if k < cutoff else (1, 1000, .01, 1, 1000)
                   for k, v in self.q.items()}
        def run(tape):
            sel = A.Selector()
            with patch.object(N, "flags", return_value=(1, 3)):
                decisions = [sel.step(tape, t, 0, self.hi)
                             for t in range(0, cutoff + 1, N.CH)]
            return decisions, sel.audit
        base = run(self.q)
        self.assertEqual(base, run(early))
        self.assertEqual(base, run(changed))
        decisions, audit = base
        self.assertTrue(all(d["winner"] is None for d in decisions[:-1]))
        self.assertEqual(decisions[-1]["winner"], 1)
        self.assertEqual(len(audit), 2)
        self.assertGreater(audit[1]["signal"], audit[0]["maturity"])
        self.assertLess(decisions[-1]["prior"], 0)

    def test_expired_and_weak_observations_do_not_trade(self):
        sel = A.Selector()
        t = N.D
        sel.samples[2].extend([(t - A.WINDOW - 1, 100), (0, .001)])
        q = A.Closed(self.q, t)
        self.assertIsNone(sel.choose(q, t, (2,))["winner"])
        sel.samples[2].append((N.S, .001))
        result = sel.choose(q, t, (2,))
        self.assertLess(result["scores"][2], 0)
        self.assertIsNone(result["winner"])

    def test_boundary_embargo_and_gaps(self):
        sel = A.Selector()
        with patch.object(N, "flags", return_value=(1,)):
            self.assertIsNone(sel.step(self.q, N.CH, N.D, self.hi))
            self.assertIsNone(sel.pending)
            self.assertIsNone(sel.step(self.q, self.hi - N.T, N.D, self.hi))
            self.assertIsNone(sel.pending)
        with self.assertRaisesRegex(ValueError, "missing closed bar"):
            A.signal_log({}, 100 * N.D, 120 * N.D)

    @unittest.skipUnless((A.HERE / "summary.json").exists(), "run study first")
    def test_all_decisions_and_ledger(self):
        summary = json.loads((A.HERE / "summary.json").read_bytes())
        with (A.HERE / "trades.csv").open(newline="") as f:
            records = list(csv.DictReader(f))
        for key, stats in summary["periods"].items():
            self.assertIsNotNone(stats["n"], key)
            lo, hi = N.bounds(key)
            audit = json.loads((A.HERE / (key + "-audit.json")).read_bytes())
            previous = lo - A.WARM - 1
            known = {}
            for obs in audit["observations"]:
                self.assertGreater(obs["signal"], previous)
                self.assertLess(obs["maturity"], obs["observed"])
                self.assertEqual(obs["maturity"], obs["signal"] + A.LAG)
                self.assertTrue(obs["signal"] >= lo or obs["maturity"] <= lo)
                previous = obs["maturity"]
                if obs["trade"]:
                    self.assertLessEqual(obs["trade"]["sell"], obs["maturity"])
                    known[previous] = obs
            for row in audit["decisions"].values():
                t = row["signal"]
                self.assertGreaterEqual(t, lo)
                self.assertLessEqual(t + A.LAG, hi)
                for i, hist in row["histories"].items():
                    expected = [[m, o["trade"]["net"]] for m, o in known.items()
                                if t - A.WINDOW <= m < t and int(i) in o["tags"]][-6:]
                    self.assertEqual(hist, expected)
                    for m, value in hist:
                        self.assertLessEqual(known[m]["observed"], t)
            for case in N.CASES:
                trades = [r for r in records if r["period"] == key and r["case"] == case]
                end = lo - 1
                for trade in trades:
                    t = int(trade["signal"])
                    decision = audit["decisions"][str(t)]
                    self.assertEqual(N.RULES[decision["winner"]], trade["family"])
                    self.assertGreater(float(trade["score"]), 0)
                    self.assertGreater(t, end)
                    self.assertEqual(int(trade["buy"]), t + N.S)
                    end = int(trade["sell"])
                    self.assertLessEqual(end, hi)
                nets = [float(r["net"]) for r in trades]
                if case == "primary":
                    self.assertEqual(len(nets), stats["n"])
                    self.assertEqual(sum(x > 0 for x in nets), stats["wins"])
                    self.assertAlmostEqual(sum(nets), stats["net"])
                    self.assertAlmostEqual(sum(nets) - max(nets, default=0), stats["no_best"])
                elif case == "stress":
                    self.assertAlmostEqual(sum(nets), stats["stress"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
