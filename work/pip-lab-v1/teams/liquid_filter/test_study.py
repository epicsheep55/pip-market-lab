"""Hand-verifiable controls. No historical input or mutable files."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
import study as s


BAR = (10., 10., 10., 10., 100., 4., 30.)
EMPTY = (0.,) * 7


class Example:
    names = tuple("ABCDEFG")
    sol = 2

    def __init__(self):
        self.override = {}
        self.read = []

    def bar(self, asset, hour):
        self.read.append((asset, hour))
        return self.override.get((asset, hour), BAR)

    def stamp(self, i):
        return i * 3600


def row(i, amount=50, keep=True):
    return dict(attempt=i, every_third=i % 3 == 0, keep=keep, stake=620000, why="time",
                symbol="ABC", gross=amount + 8700, standard=amount, stress=amount - 9912,
                regime="flat", exposure_hours=12)


class FilterTests(unittest.TestCase):
    def test_completed_calendar(self):
        p = Example()
        t = 24 * 30
        p.override[2, t - 361] = p.override[2, t] = EMPTY
        for decision in (t, t + 6, t + 12, t + 18):
            p.read.clear()
            days = s.prior_days(p, 2, decision, 15)
            self.assertEqual(days, [(10., 2400.)] * 15)
            self.assertEqual(p.read, [(2, i) for i in range(t - 360, t)])
        self.assertIsNone(s.prior_days(p, 2, t + 24, 15))

    def test_weighting(self):
        self.assertEqual(s.measure([(10, 100)] * 13 + [(12, 500), (9, 25)]),
                         ((12 / 10 - 1) / 500 + .25 / 25) / 14)

    def test_eligibility_and_ties(self):
        p = Example()
        for n in range(4, 8):
            r = s.classify(p, 1, 360, tuple(range(n)))
            self.assertEqual((r["cap"], r["rank"], r["keep"]), (2 if n == 7 else 1, 2, n == 7))
            self.assertFalse(s.classify(p, 2, 360, tuple(range(n)))["keep"])
        self.assertIsNone(s.classify(p, 1, 359, range(7))["keep"])

    def test_illiquid_leader_unreplaced(self):
        p = Example()
        p.override[0, 359] = (10., 20., 10., 20., 2., 1., 1.)
        rank = s.classify(p, 0, 366, range(7))
        self.assertEqual((rank["rank"], rank["keep"]), (7, False))

    def test_missing_in_another_eligible_name(self):
        p = Example()
        p.override[6, 0] = EMPTY
        r = s.classify(p, 0, 360, range(7))
        self.assertEqual((r["rank"], r["keep"], r["missing"]), (None, None, ["G"]))
        self.assertTrue(s.classify(p, 0, 360, range(6))["keep"])

    def test_invalid_inputs(self):
        for idx, value in ((0, 0.), (3, 11.), (4, float("inf")), (4, 0.),
                           (5, 0.), (5, 1.5), (6, 101.), (6, float("nan"))):
            self.assertFalse(s.valid((*BAR[:idx], value, *BAR[idx + 1:])))

    def test_strict_thresholds(self):
        f = lambda r, x: [0, r, 0, 0, 0, 0, x]
        a = [f(.005, 5), f(.1, 10), f(.02, 2), f(.03, 2)]
        self.assertEqual(s.rule_pick(a), (2, (0, 1, 2, 3)))
        self.assertIsNone(s.rule_pick(a[:3])[0])

    def test_stop_delay_and_gap(self):
        p = Example()
        p.override[0, 12] = EMPTY
        self.assertEqual(s.settle(p, 0, 12), ("time", 25, 1.))
        p.override[0, 14] = (10., 10., 8.5, 9., 50., 2., 2.)
        self.assertEqual(s.settle(p, 0, 12), ("stop", 14, .85))
        p.override[0, 14] = (7., 12., 6., 10., 100., 2., 2.)
        self.assertEqual(s.settle(p, 0, 12), ("stop", 14, .70))
        p.override[0, 14] = EMPTY
        self.assertEqual(s.settle(p, 0, 12), ("unpriced", 14, None))
        p.override[0, 13] = EMPTY
        self.assertEqual(s.settle(p, 0, 12), ("no_entry", 13, None))

    def test_synthetic_stress_mismatch(self):
        src = {"key": [123, "AAA", 2, 3, "time", 620000, 1.1], "pnl": 1000}
        for k, val in enumerate((125, "BBB", 10, 4, "stop", 610000, 1.101)):
            key = src["key"].copy()
            key[k] = val
            matches, missing = s.pair_ledgers([src], [{"key": key, "pnl": 901}])
            self.assertEqual(matches, [None])
            self.assertTrue(missing)

    def test_missing_is_not_zero(self):
        a = s.path_summary([row(1), row(2, keep=None)], "filtered", "standard", [])
        self.assertEqual((a["closed_net"], a["net"], a["voluntary_skips"]), (50, None, 0))
        b = s.path_summary([dict(row(1), why="unpriced")], "filtered", "standard", [])
        self.assertEqual((b["closed"], b["net"]), (0, None))
        c = s.path_summary([row(1)], "filtered", "stress", ["mismatch"])
        self.assertIsNone(c["net"])

    def test_missing_entry_still_counts_as_attempt(self):
        items = [dict(row(1), why="no_entry"), row(2), row(3, 4), row(4, 600)]
        a = s.path_summary(items, "third", "standard", [])
        self.assertEqual((a["closed"], a["net"], a["voluntary_skips"]), (1, 4, 3))
        b = s.path_summary(items, "original", "standard", [])
        self.assertEqual((b["closed"], b["no_entry"], b["net"]), (3, 1, 654))

    def test_hold_hole(self):
        p = Example()
        p.override[2, 2] = EMPTY
        ref = {"hold_sol": s.cost(620000, 1., "standard")}
        r = s.sol_hold(p, 0, 24, "standard", ref)
        self.assertIsNone(r["net"])
        self.assertEqual(r["invalid_hours"], ["1970-01-01T02:00Z"])

    def test_budget_and_precision(self):
        self.assertTrue(s.fits(620000, 6262000, "standard"))
        self.assertFalse(s.fits(620000, 6261999, "standard"))
        self.assertFalse(s.fits(620000, 6262000, "stress"))
        self.assertFalse(s.fits(610001, 8000000, "standard"))
        self.assertEqual(s.position(4261999, "standard"), 0)
        self.assertEqual((s.cost(620000, 1., "standard"), s.cost(620000, 1., "stress")), (-8678, -18585))

    def test_gates(self):
        path = {"net": 300, "closed": 100, "without_best": 1}
        case = {"original": {"net": 10}, "third": {"net": 140}, "sol": {"net": 299}, "filtered": path}
        data = {"rank_unknown": [], "mismatches": [], "standard": case, "stress": case}
        self.assertTrue(all(s.gates(data).values()))
        path["closed"] = 99
        self.assertFalse(s.gates(data)["at_least_100"])
        path["without_best"] = 0
        self.assertFalse(s.gates(data)["without_best_positive"])
        path["net"] = 299
        self.assertFalse(s.gates(data)["beats_sol"])

    def test_unknown_and_flat_regime(self):
        p = Example()
        self.assertEqual(s.state(p, 720), "unknown")
        self.assertEqual(s.state(p, 744), "flat")
        p.override[2, 743] = (10., 10., 5., 6., 3., 4., 2.)
        self.assertEqual(s.state(p, 750), "falling")


if __name__ == "__main__":
    unittest.main()
