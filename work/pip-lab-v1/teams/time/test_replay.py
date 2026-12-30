"""Offline checks for PIP-15. Run after generating or checking the supplied snapshot."""

import csv
import json
import random
import unittest
from datetime import timedelta
from decimal import Decimal

import replay as r


def bar(o=100.0, h=100.0, low=100.0, c=100.0, v=1.0):
    return dict(o=o, h=h, l=low, c=c, v=v)


def sample():
    bars = [bar() for _ in range(78)]
    bars[10] = bar(h=101, c=101)
    return bars


class TestWindows(unittest.TestCase):
    def test_timestamp_units_and_bar_closure(self):
        stamp = 1735689600
        for scale in (1000, 1_000_000):
            row = [stamp * scale, 1, 2, 1, 2, 10, (stamp + 300) * scale - 1, 0, 0, 0, 0, 0]
            self.assertEqual(r.parse_bar(row)[0], stamp)
            row[6] -= 1
            with self.assertRaises(ValueError):
                r.parse_bar(row)

    def test_signal_and_lag(self):
        bars = sample()
        self.assertTrue(r.signal(bars[:11]))
        bars[11] = bar(h=200, low=10, c=40)
        self.assertTrue(r.signal(bars))
        self.assertEqual(r.original_path(bars, 2).gross, 0.0)
        bars[10] = bar()
        self.assertFalse(r.signal(bars))

    def test_missing_and_zero_volume(self):
        bars = sample()
        self.assertTrue(r.valid_session(bars))
        self.assertFalse(r.valid_session(bars[:-1]))
        bars[18] = None
        self.assertFalse(r.valid_session(bars))
        bars[18] = bar(v=0)
        self.assertFalse(r.valid_session(bars))

    def test_calibration_bounds_entry_and_hash(self):
        tm = r.load_tm()
        self.assertEqual(r.sha(r.PROGRAM.read_bytes()), r.DESIGN["time_machine_sha256"])
        calibration = [(r.CALIB + timedelta(days=i), sample()) for i in range(20)]
        calibration[0][1][11] = bar(h=200, c=200)
        pool = r.pool_for_signals(tm, calibration)
        self.assertEqual(pool[r.ENTRY][0], (1, 1, 1, 1))
        self.assertEqual(calibration[0][1][11]["c"], 200)
        for bad in (calibration[:19], calibration + calibration[:1], calibration + [(r.TEST, sample())],
                    calibration + [(r.CALIB - timedelta(days=1), sample())]):
            with self.assertRaises(ValueError):
                r.pool_for_signals(tm, bad)

    def test_both_levels_stop_first(self):
        bars = sample()
        bars[r.ENTRY] = bar(h=102, low=99)
        result = r.original_path(bars, 2)
        self.assertEqual((result.outcome, result.gross, result.both), ("stop", -0.01, True))
        bars[r.ENTRY] = bar(h=102)
        self.assertEqual(r.original_path(bars, 2).gross, 0.02)

    def test_gap_through_stop_and_favorable_cap(self):
        bars = sample()
        bars[13] = bar(o=97, low=96, c=98)
        result = r.original_path(bars, 2)
        self.assertEqual((result.gross, result.gap), (-0.03, True))
        bars[13] = bar(o=104, h=105, c=103)
        self.assertEqual(r.original_path(bars, 2).gross, 0.02)

    def test_exit_and_underlying_close_are_distinct(self):
        bars = sample()
        bars[77] = bar(c=100.5, h=100.5)
        self.assertEqual(r.original_path(bars, 2).gross, 0.005)
        bars[20] = bar(low=99)
        result = r.original_path(bars, 2)
        self.assertEqual((result.gross, result.close_index), (-0.01, 100.5))

    def test_time_machine_capped_gap_difference(self):
        tm = r.load_tm()
        bars = sample()
        bars[13] = bar(o=97, low=96, c=98)
        calibration = [(r.CALIB + timedelta(days=i), bars) for i in range(20)]
        pool = r.pool_for_signals(tm, calibration)
        observed = next(r.shadow(pool, 2))
        native = tm.simulate(pool, 100, 99, 102, 11, 77, replays=8, seed=19, window=0)
        self.assertEqual(native["avg_R"], -1)
        self.assertEqual(observed.gross, -0.03)
        self.assertTrue(observed.gap)

    def test_ticket_fee_counterexample_and_break_even(self):
        base, stress = r.FEES["base"], r.FEES["stress"]
        self.assertAlmostEqual(r.net(0, base), -0.00868)
        self.assertAlmostEqual(r.net(0.01, base), -0.0024924)
        self.assertAlmostEqual(r.net(0.02, base), 0.0036952)
        self.assertAlmostEqual(r.net(0.02, stress), -0.006262)
        for fees in (base, stress):
            self.assertAlmostEqual(r.net(r.break_even(fees), fees), 0)

    def test_contiguous_blocks_and_drawdown(self):
        indexes = r.draw_indices(random.Random(19), 183, 7)
        self.assertEqual(len(indexes), 183)
        for i in range(0, len(indexes), 7):
            block = indexes[i:i+7]
            self.assertLess(max(block), 183)
            self.assertEqual(block, list(range(block[0], block[0] + len(block))))
        self.assertEqual(r.path_metrics([-2, 3, -5, 2]), (-2, 5))


class TestSnapshot(unittest.TestCase):
    def test_csv_matches_json_and_decimal_costs(self):
        results = json.loads((r.HERE / "results.json").read_bytes())
        with (r.HERE / "chronology.csv").open(newline="", encoding="ascii") as stream:
            rows = list(csv.DictReader(stream))
        for scenario in results["scenarios"]:
            group = [x for x in rows if int(x["target_pct"]) == scenario["target_pct"]]
            self.assertEqual(len(group), (r.END - r.FIRST).days)
            self.assertEqual([x["utc_date"] for x in group],
                             [(r.FIRST + timedelta(days=i)).isoformat() for i in range(len(group))])
            scored = [x for x in group if x["segment"] == "holdout" and x["gross_usdc"]]
            ref = scenario["chronological"]["holdout"]
            self.assertEqual(len(scored), ref["n"])
            for key, bps, fixed in [("base", "0.002", "0.0031"), ("stress", "0.005", "0.0062")]:
                total = Decimal(0)
                for row in scored:
                    gross = Decimal(row["gross_usdc"])
                    fees = (Decimal("1.24") + gross) * Decimal(bps) + 2 * Decimal(fixed)
                    expected = gross - fees
                    self.assertLess(abs(Decimal(row[f"{key}_net_usdc"]) - expected), Decimal("0.00000000011"))
                    total += expected
                self.assertAlmostEqual(float(total), ref[key]["sum_net_usdc"], places=8)
            self.assertTrue(scenario["calibration_simulation"]["time_machine_native"]["shadow_aggregates_verified"])

    def test_pinned_inputs_and_control(self):
        results = json.loads((r.HERE / "results.json").read_bytes())
        self.assertEqual((results["n_archives"], results["n_verified_bars"]), (26, 791 * 288))
        self.assertEqual(results["excluded_sessions"], {})
        main, control = results["scenarios"]
        for scenario in (main, control):
            self.assertEqual(scenario["chronological"]["calibration"]["n"], 33)
            self.assertEqual(scenario["chronological"]["holdout"]["n"], 91)
            self.assertEqual(scenario["chronological"]["holdout"]["stress"]["positive_count"], 0)
            self.assertEqual(scenario["calibration_simulation"]["time_machine_native"]["replays"], 10_000)
        self.assertGreater(control["chronological"]["holdout"]["target"], 0)
        self.assertEqual(control["chronological"]["holdout"]["base"]["positive_count"], 0)


if __name__ == "__main__":
    unittest.main()
