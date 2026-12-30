"""Run directly with Python -B. Synthetic checks do not read the candle cache."""
import json
import math
import unittest
from trailing import HERE, FIELDS, m, walk, trailing_exit

S, T = m.S, m.T
FLAT = (100, 100, 100, 100, 1000)


class ExitTests(unittest.TestCase):
    def test_hard_stop_has_priority_over_same_bar_high(self):
        self.assertEqual(trailing_exit({0: (100, 140, 88, 100, 1000)}, 0),
                         (S, 88, "hard"))

    def test_gap_sells_at_low(self):
        self.assertEqual(trailing_exit({0: FLAT, S: (80, 85, 75, 85, 1000)}, 0),
                         (2*S, 75, "hard"))

    def test_activation_at_exact_threshold_only_affects_next_bar(self):
        q = {0: (100, 112, 91, 110, 1000), S: (110, 111, 103.04, 104, 1000)}
        self.assertEqual(trailing_exit(q, 0), (2*S, 103.04, "trail"))

    def test_prior_high_cannot_be_lowered(self):
        q = {0: (100, 125, 100, 120, 1000), S: (120, 121, 116, 120, 1000),
             2*S: (120, 121, 114, 120, 1000)}
        self.assertEqual(trailing_exit(q, 0), (3*S, 114, "trail"))

    def test_new_high_is_effective_only_after_close(self):
        q = {0: (100, 120, 100, 120, 1000), S: (120, 130, 115, 125, 1000),
             2*S: (105, 119, 102, 116, 1000)}
        self.assertEqual(trailing_exit(q, 0), (3*S, 102, "trail"))

    def test_no_target_sell_before_time(self):
        q = {0: (100, 130, 100, 130, 1000)}
        q.update({t: (130, 130, 130, 130, 1000) for t in range(S, T, S)})
        q[T-S] = (130, 135, 130, 134, 1000)
        self.assertEqual(trailing_exit(q, 0), (T, 134, "time"))

    def test_missing_bar_fails_closed(self):
        with self.assertRaises(KeyError):
            trailing_exit({0: FLAT, 2*S: FLAT}, 0)

    def test_one_sale_one_fee_pair_and_native_restore(self):
        q = {t: FLAT for t in range(0, 2*T + 10*S, S)}
        q[0] = (100, 150, 1, 102, 1000)
        q[2*S] = (100, 108, 80, 101, 1000)
        previous = m.exit_at
        result = walk(q, [0, S, 3*S], 0, 2*T)
        self.assertIs(previous, m.exit_at)
        self.assertEqual(result["n"], 1)
        self.assertEqual(result["skipped"]["overlap"], 2)
        tr = result["trades"][0]
        self.assertEqual((tr["buy"], tr["sell"], tr["exit"]), (S, 3*S, 80))
        self.assertEqual(tr["cash_in"], 710000)
        self.assertLessEqual(tr["cash_in"]/m.U + (m.TEMP+50000)*100/m.L, 0.8)
        self.assertEqual(tr["gas_left"], 9900000)
        self.assertAlmostEqual(tr["fee"], .009)
        stress = walk(q, [0], 0, 2*T, "stress")["trades"][0]
        self.assertEqual(stress["cash_out"], math.floor(tr["raw"]/m.L*80*.999*.99*m.U))
        self.assertLess(stress["net"], tr["net"])


@unittest.skipUnless((HERE / "Summary.json").is_file(), "run trailing.py for ledger checks")
class LedgerTests(unittest.TestCase):
    def test_all_periods_all_cost_cases_balance(self):
        ledger = json.loads((HERE / "ledger.json").read_bytes())
        summary = json.loads((HERE / "Summary.json").read_bytes())
        self.assertEqual(summary["strategies_tested"], 1)
        self.assertEqual(set(summary["periods"]), set(m.PERIODS))
        for period, result in summary["periods"].items():
            detail = ledger["periods"][period]
            self.assertNotIn("incomplete", detail)
            cases = detail["cases"]
            main = cases["primary"]
            self.assertEqual(set(cases), set(m.CASES))
            self.assertEqual(set(result), set(FIELDS))
            self.assertEqual(result["n"], len(main["trades"]))
            self.assertEqual(result["wins"], sum(t["net"] > 0 for t in main["trades"]))
            self.assertAlmostEqual(result["net"], main["net"])
            self.assertAlmostEqual(result["stress"], cases["stress"]["net"])
            self.assertAlmostEqual(result["no_best"], main["net"] -
                                   max((t["net"] for t in main["trades"]), default=0))
            lo, hi = m.bounds(period)
            for key, row in cases.items():
                last = lo - 1
                self.assertEqual(row["gas"], 10000000 - 100000*row["n"]
                                 - (m.TEMP if key == "locked" and row["n"] else 0))
                self.assertAlmostEqual(row["net"], row["pre_network"] - row["fees"] - row["locked"])
                self.assertAlmostEqual(row["vs_idle"], row["ending_dollars"] - row["passive_dollars"])
                for tr in row["trades"]:
                    self.assertGreater(tr["signal"], last)
                    self.assertEqual(tr["buy"], tr["signal"] + S)
                    self.assertLessEqual(tr["buy"] + T, hi)
                    self.assertLessEqual(tr["sell"], tr["buy"] + T)
                    self.assertAlmostEqual(tr["fee"], .00005*(tr["entry"]+tr["exit"]))
                    last = tr["sell"]


if __name__ == "__main__":
    unittest.main(verbosity=2)
