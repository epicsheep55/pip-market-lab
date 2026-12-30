"""Run against this archive alone. All examples are fictional and remain in memory."""
from dataclasses import replace
from decimal import Decimal as D
from fractions import Fraction
import unittest

if not __package__:
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from research import cost_floor, day_bridge as db, ledger, policy, render, report, units
from research.launch_allocation import Candidate, Event, Origin, measure, screen
from research.pool_stability import PoolStability
from research.schema import AGENTS, DepthPoint, Market

TIME = 120_000
M = Market("ALPHA", "PAIR_A", "TEST", "UNIT")
YES = tuple(x for x in AGENTS if x not in policy.REPLACEMENTS)


def five_minutes(hours=0):
    first = TIME - 1200 - 3600 * hours
    rows = [(t, 100, 101, 99, 100, 1) for t in range(first, TIME, 300)]
    rows[-1] = (TIME - 300, 100, 103, 99, 102, 1.5)
    return tuple(rows)


def observation():
    return report.Observation(M, 1, TIME, YES, 100, TIME, 0.995, 0.001)


def launch():
    proof = Origin(M, TIME - 30, TIME - 10, True, True)
    events = (Event("initialize"), Event("issue", 1000), Event("revoke"), Event("direct", 10))
    c = Candidate(M, TIME, False, True, True, "pending")
    return c, proof, events


class TestReplay(unittest.TestCase):
    def test_breakout_and_time_pool(self):
        bars = db.validate_bars(five_minutes(20), 300)
        out = db.replay(bars, TIME, paths=8, draw_index=lambda _: 0)
        self.assertTrue(out["setup"]["trigger"])
        self.assertEqual(out["hours"], 20)
        self.assertEqual(out["draw"]["p_neither"], 1)
        self.assertEqual(out["historical"]["n"], 0)
        self.assertEqual(out["rsi"], 100)
        changed = {**bars, **db.validate_bars([(TIME, 100, 999, 1, 2, 1)], 300)}
        self.assertEqual(db.market_read(changed, TIME), db.market_read(bars, TIME))
        del bars[TIME - 300]
        self.assertIsNone(db.replay(bars, TIME, paths=1)["draw"])

    def test_window_and_bar_validation(self):
        rows = five_minutes()
        with self.assertRaises(ValueError):
            db.validate_bars(rows + rows, 300)
        with self.assertRaises(ValueError):
            db.validate_bars([(TIME, 1, 2, 1, 1, False)], 60)
        self.assertIsNone(db.replay(db.validate_bars(rows, 300), TIME)["draw"])
        self.assertIsNone(units.entry_test([]))

    def test_sampling(self):
        out = db.simulate([(0.7, 1.3, 1)], stop=85, target=120, paths=2)
        self.assertEqual(out["p_stop"], 1)
        with self.assertRaises(ValueError):
            db.simulate([(1, 1, 1)], stop=85, target=120, paths=1, draw_index=lambda n: n)
        args = dict(stop=85, target=120, paths=16)
        ratios = [(0.99, 1.15, 1.1), (0.88, 1.01, 0.9)]
        self.assertEqual(db.simulate(ratios, **args), db.simulate(ratios, **args))

    def test_historical_stop_first_and_one_event(self):
        hour = list(five_minutes())
        for step in range(8):
            hour.append((TIME + step * 300, 100, 130, 70, 100, 2))
        outcome = db.prior_events([list(db.validate_bars(hour, 300).values())], 85, 120)
        self.assertEqual((outcome["n"], outcome["stop"]), (1, 1))


class TestEvidence(unittest.TestCase):
    def test_conservation_and_timing(self):
        c, proof, events = launch()
        def calc(sequence, p=proof, left=990):
            return measure(sequence, p, expected_issue=1000, remaining_curve=left)
        result = calc(events)
        self.assertEqual(result.outside_curve, Fraction(1, 100))
        self.assertEqual(screen(c, result, TIME), "SCREEN_CLEAR")
        self.assertEqual(screen(c, result, TIME, cap_bps=99), "REVIEW")
        self.assertEqual(screen(c, result, TIME + 121), "UNKNOWN")
        self.assertEqual(screen(replace(c, adverse=True), result, TIME), "BLOCKED")
        self.assertIsNone(calc(events, left=991))
        self.assertIsNone(calc(events[:2] + events[3:]))
        self.assertIsNone(calc(events, replace(proof, finalized=False)))
        self.assertIsNone(calc(events, replace(proof, detected_at=TIME + 500)))

    def test_replacements_and_missing_issuer(self):
        c, proof, events = launch()
        result = measure(events, proof, expected_issue=1000, remaining_curve=990)
        features = db.market_read(db.validate_bars(five_minutes(), 300), TIME)
        sample = policy.BuyerSample(M, TIME, TIME - 20, 20, 12, 6, 12, 4, 8, 2, True, "medium")
        row = dict(yes=list(AGENTS), market=M, at=TIME, checks_complete=True, adverse=False)
        full = policy.compare(row, features, proof=(TIME, c, result), organic=sample, affordable=True)
        self.assertTrue(full["challenger"])
        self.assertEqual(full["count"], len(AGENTS))
        evidence = report.Evidence(True, False, True, sample, (TIME, c, result))
        series = report.Series(M, 300, TIME, five_minutes())
        with_evidence = report.run([observation()], [series], evidence={(M, 1): evidence})
        self.assertEqual(with_evidence["comparison"], 1)
        self.assertEqual(report.run([observation()], [series])["comparison"], 0)
        with self.assertRaises(ValueError):
            report.run([observation()], [series], evidence={(M, 2): evidence})
        self.assertFalse(policy.compare(row, features, organic=sample, affordable=True)["challenger"])
        self.assertEqual(policy.breadth(sample, M, TIME + 91).state, "unknown")
        with self.assertRaises(ValueError):
            policy.compare(dict(row, yes=YES + (YES[0],)), features)

    def test_depth_recovery_and_identity_reset(self):
        history = PoolStability()
        for i, depth in enumerate([100, 99, 99.4, 99.9, 100]):
            point = DepthPoint(M, TIME + 30 * i, 1, depth, True)
            history.update([point], point.observed_at)
        self.assertTrue(history.read(point, point.observed_at).passed)
        changed = replace(point, market=replace(M, pair="DIFFERENT"), observed_at=TIME + 150)
        history.update([changed], changed.observed_at)
        self.assertFalse(history.read(changed, changed.observed_at).ready)
        history.update([changed, replace(changed, price=2)], changed.observed_at)
        self.assertFalse(history.read(changed, changed.observed_at).ready)

    def test_intra_window_drop(self):
        history = PoolStability()
        for lag, depth in [(0, 100), (30, 99), (31, 80), (60, 99.5), (90, 99.7), (120, 100)]:
            point = DepthPoint(M, TIME + lag, 1, depth, True)
            history.update([point], TIME + lag)
        result = history.read(point, TIME + 120)
        self.assertTrue(result.ready)
        self.assertFalse(result.passed)
        self.assertEqual(result.raw_drawdown_pct, 20)


class TestCosts(unittest.TestCase):
    def test_rounding_and_capacity(self):
        schedule = cost_floor.Schedule(1, 2, 1, 4, 2)
        args = dict(schedule=schedule, cap=1, min_entry=".1", fee=1, quoted_in=100, quoted_out=99)
        c = cost_floor.model(1, ".01", **args)
        self.assertEqual((c.principal, c.basis, c.exit_minimum_raw), (D(".96"), D("1"), 94))
        self.assertFalse(c.same_notional)
        self.assertEqual(len(report.costs(1, ".01", **args)), 3)
        with self.assertRaises(ValueError):
            cost_floor.model(1, ".01", **dict(args, quoted_in=99))
        self.assertEqual(cost_floor.fresh_mint_capacity(available=20, schedule=schedule, fee=1, keep=1), (4, 3))
        self.assertEqual(units.budget_example(loss_fraction=".01", stop_fraction=".2", cap_fraction=".1")
                         ["share"], D(".05"))

    def test_missing_and_partial_prices(self):
        row = observation()
        self.assertIsNone(report.forward(row, {}, 15))
        last = db.validate_bars([(TIME + 840, 100, 102, 99, 101, 1)], 60)
        m = report.forward(row, last, 15)
        self.assertFalse(m["continuous"])
        self.assertAlmostEqual(m["net"], 0.295)
        incomplete = replace(row, quoted_at=None, reverse_ratio=None, fee_fraction=None)
        self.assertIsNone(report.forward(incomplete, last, 15)["net"])

    def test_cohort_and_overlapping_bars(self):
        row = observation()
        again = replace(row, cycle=2, at=TIME + 1)
        series = report.Series(M, 300, TIME, five_minutes())
        data = report.run([row, again], [series], expected=2)
        self.assertEqual(data["case_stats"]["nines_episodes"]["n"], 1)
        self.assertEqual(data["case_stats"]["all"]["fifteen"]["missing"], 2)
        self.assertNotIn(M.mint, render.render(data))
        summary = ledger.audit([row, again], {M: report.candles(series, M, 5)})
        self.assertEqual((summary["distinct"], summary["repeated"]), (1, 1))
        with self.assertRaises(ValueError):
            report.run([row, row], [series])
        with self.assertRaises(ValueError):
            report.run([row], [replace(series, through=TIME - 1)])

    def test_followup_coverage(self):
        row = observation()
        check = render.Followup(M, row.cycle, 300, TIME + 300, 0, 7, 1, .1)
        self.assertEqual(render.public_followups(row, 7, [check]), {300: 0, 900: None})
        for items in ([check, check], [replace(check, units=6)], [replace(check, cycle=3)],
                      [replace(check, at=TIME + 346, delay=46)]):
            with self.assertRaises(ValueError):
                render.public_followups(row, 7, items)


if __name__ == "__main__":
    unittest.main()
