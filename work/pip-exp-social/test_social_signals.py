"""Offline examples exercising timing, validation and exact cutoffs."""
from copy import deepcopy
import unittest

from social_signals import evaluate, evaluate_history


X, TG = "DOWNSIDE_RECOVERY", "ACTIVITY_SPREAD"
END = 1_800_000_000


class Signals(unittest.TestCase):
    def setUp(self):
        self.row = dict(at=END + 30, mint="A"*44, pair="B"*44,
                        dex_id="pumpswap", quote_mint="C"*44)
        self.bars = [[t, 100, 100, 100, 100, 10] for t in range(END - 900, END, 60)]
        for bar in self.bars[-4:]:
            bar[3], bar[4] = 98, 99
        self.file = dict(fetched_at=END + 15, mint="A"*44, pair="B"*44,
                         venue="pumpswap", quote="C"*44, interval=1, bars=self.bars)

    def check(self, x="pass", tg="pass"):
        result = evaluate(self.row, self.file)
        self.assertEqual((result[X].state, result[TG].state), (x, tg))
        return result

    def test_separate_windows_and_inputs_unchanged(self):
        old = deepcopy((self.row, self.file))
        result = self.check()
        self.assertEqual(old, (self.row, self.file))
        self.assertEqual(result[X].metrics["drawdown_pct"], 2)
        self.assertEqual(result[X].metrics["recovered_pct"], 50)
        self.assertEqual(result[TG].metrics["largest_minute_pct"], 10)
        self.bars[-1][5] = 99999
        self.bars[2][3] = 1
        self.assertEqual(result, self.check())

    def test_drawdown_bounds(self):
        for low, decision in [(99, "pass"), (99.0000001, "fail"),
                              (95, "pass"), (94.9999999, "fail")]:
            with self.subTest(low=low):
                for b in self.bars[-4:]:
                    b[3] = low
                    b[4] = 100
                self.check(x=decision)

    def test_recovery_boundary(self):
        self.bars[-1][4] = 98.9999999
        self.check(x="fail")

    def test_close_before_low_and_no_same_bar_price_order(self):
        for b in self.bars[-5:]:
            b[2], b[3], b[4] = 103, 100, 100
        self.bars[-5][3] = 98
        data = self.check(x="fail")
        self.assertEqual(data[X].metrics["drawdown_pct"], 0)
        self.assertIsNone(data[X].metrics["recovered_pct"])

    def test_worst_drop_survives_later_smaller_one(self):
        self.bars[-4][3] = 93
        self.check(x="fail")

    def test_spread_share_boundary(self):
        for b, v in zip(self.bars[:10], [30, 14, 7, 7, 7, 7, 7, 7, 7, 7]):
            b[5] = v
        self.check()
        self.bars[0][5] = 30.00000001
        self.check(tg="fail")

    def test_known_no_trade_minutes_differ_from_absent_minutes(self):
        self.bars[0][5] = self.bars[1][5] = 0
        self.check()
        self.bars[2][5] = 0
        self.check(tg="fail")
        self.bars.pop(0)
        self.check(tg="unknown")

    def test_duplicate_rejected_in_affected_window(self):
        self.bars.append(self.bars[-1][:])
        self.check(x="unknown")

    def test_price_gap(self):
        self.bars.pop(-2)
        self.check(x="unknown")

    def test_late_file_is_never_contemporaneous(self):
        self.file["fetched_at"] = self.row["at"] + .0001
        result = self.check("unknown", "unknown")
        self.assertEqual((result[X].replay, result[TG].replay), ("pass", "pass"))

    def test_file_too_early_for_price(self):
        self.file["fetched_at"] = END - 1
        self.bars.pop()
        self.assertEqual(self.check(x="unknown")[X].replay, "unknown")

    def test_current_and_future_bars_excluded(self):
        self.file["fetched_at"] = END + 200
        result = self.check("unknown", "unknown")
        self.bars += [[END, 1, 200, 1, 2, 5000], [END + 60, 4, 4, 3, 3, 1]]
        self.assertEqual(result, self.check("unknown", "unknown"))

    def test_identity_and_time_integrity(self):
        for k, val in [("mint", "D"*44), ("pair", "D"*44), ("quote", "D"*44),
                       ("venue", "other"), ("interval", 5), ("interval", True),
                       ("fetched_at", float("nan")), ("fetched_at", None)]:
            with self.subTest(field=k):
                modified = self.file | {k: val}
                self.assertTrue(all(r.replay == "unknown"
                                    for r in evaluate(self.row, modified).values()))

    def test_bad_data_do_not_produce_evidence(self):
        for k, val in [(1, 0), (3, 101), (4, float("nan")), (2, float("inf")),
                       (5, -1), (5, True), (5, 0)]:
            with self.subTest(field=k, value=val):
                old = self.bars[-3][k]
                self.bars[-3][k] = val
                self.check(x="unknown")
                self.bars[-3][k] = old

    def test_empty_and_ambiguous(self):
        for row, a in [(self.row, None), (None, self.file), ({}, {}),
                       (self.row | {"at": True}, self.file),
                       (self.row, self.file | {"bars": [None]})]:
            self.assertTrue(all(r.replay == "unknown" for r in evaluate(row, a).values()))

    def test_each_window_can_have_its_own_receipt(self):
        earlier = self.file | {"fetched_at": END - 240, "bars": self.bars[:10]}
        later = deepcopy(self.file)
        later["fetched_at"] = END + 60
        later["bars"][0][5] = 9999
        result = evaluate_history(self.row, [later, earlier])
        self.assertEqual((result[X].state, result[X].replay), ("unknown", "pass"))
        self.assertEqual((result[TG].state, result[TG].replay), ("pass", "pass"))
        self.assertEqual(result, evaluate_history(self.row, [earlier, later]))

    def test_no_backfill_or_cherry_picking(self):
        old = self.file | {"fetched_at": END}
        bad = self.file | {"bars": self.bars[1:-1]}
        late = self.file | {"fetched_at": END + 90}
        result = evaluate_history(self.row, [old, bad, late])
        self.assertTrue(all(r.replay == "unknown" for r in result.values()))

    def test_ambiguous_receipts_excluded(self):
        result = evaluate_history(self.row, [self.file, self.file])
        self.assertTrue(all(r.state == r.replay == "unknown" for r in result.values()))

    def test_exact_receipt_time_is_allowed(self):
        self.file["fetched_at"] = self.row["at"]
        self.assertEqual(self.check(), evaluate_history(self.row, [self.file]))


if __name__ == "__main__":
    unittest.main()
