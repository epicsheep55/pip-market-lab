"""Benign, generated decision histories for the independent account reconstruction."""
import unittest
from decimal import Decimal as D

from replay import Candidate, build, c, chronological, ordered, weekly


class Constructed(unittest.TestCase):
    def setUp(self):
        spec = dict(minimum=D(".01"), maximum=D(100), min_funds=D(".1"), quote_min=D(".1"),
                    quote_max=D(100), step=D(".01"), tick=D(".01"))
        self.rules = {k: spec for k in c.TICKERS}
        self.tapes = {s: [c.Bar(D(1), D(".95"), D(1))] * 200 for s in c.TICKERS}
        self.a = Candidate("BNB", D(1), True)
        self.b = Candidate("BTC", D(1), True)
        self.x = Candidate("ETH", D(1), True)
        self.bad = self.a._replace(close=D(80))

    def run_case(self, strategy, reviews, charge=".0002"):
        return chronological([(d, "up", lst) for d, lst in reviews], 200, strategy,
                             D(charge), self.rules, self.tapes)

    def test_breadth_before_any_exclusion(self):
        for n, direction in enumerate(("down", "down", "down", "flat", "flat", "up", "up", "up")):
            values = {s: (1.,) * 167 + ((1.2 if j < n else .5),) for j, s in enumerate(c.TICKERS)}
            actual, rank = ordered(values)
            self.assertEqual(direction, actual)
            self.assertEqual(rank, list(c.TICKERS[:n] if n >= 5 else c.TICKERS[n:] if n < 3 else ()))

    def test_ranked_candidates_must_pass_short_momentum(self):
        values = {s: (1.,) * 167 + (1.1,) for s in c.TICKERS}
        values["ZEC"] = (1.,) * 161 + (1.4,) * 7
        values["SOL"] = (1.,) * 167 + (1.3,)
        self.assertEqual(ordered(values)[1], ["SOL", "BNB", "BTC", "ETH", "TAO", "XRP"])

    def test_flat_history_and_weekly_tie(self):
        self.assertEqual(ordered({s: (1.,) * 168 for s in c.TICKERS}), ("down", []))
        self.assertFalse(weekly((1.,) * 167 + (2.,)))
        self.assertTrue(weekly((1.,) * 166 + (2., 4.)))

    def test_all_seven_histories_required(self):
        with self.assertRaises(ValueError):
            ordered({s: (1.,) * 168 for s in c.TICKERS[1:]})
        self.tapes["TAO"][10] = None
        with self.assertRaises(ValueError):
            build(self.tapes, 168, 198)

    def test_current_price_cannot_change_ranking(self):
        for s in c.TICKERS:
            self.tapes[s][166] = c.Bar(D(1), D(1), D("1.2"))
            self.tapes[s][167] = c.Bar(D(1), D(1), D("1.4"))
        before = build(self.tapes, 168, 198)[0]
        self.tapes["ETH"][168] = c.Bar(D("0.2"), D(".1"), D("100"))
        self.tapes["ETH"][169] = c.Bar(D(80), D(80), D(80))
        self.assertEqual(before, build(self.tapes, 168, 198)[0])

    def test_size_before_nomination(self):
        choices = [(1, (self.bad, self.b))]
        for key in ("size", "both"):
            sales, _, reasons = self.run_case(key, choices)
            self.assertEqual([s.symbol for s in sales], ["BTC"])
            self.assertEqual(reasons["size_skip", "BNB"], 1)
        for key in ("usual", "rotate"):
            sales, labels, _ = self.run_case(key, choices)
            self.assertEqual((sales, labels["close_fail"]), ([], 1))

    def test_no_weekly_replacement(self):
        options = [(1, (self.bad, self.b._replace(weekly_ok=False), self.x))]
        for key in ("size", "both"):
            sales, labels, _ = self.run_case(key, options)
            self.assertEqual((sales, labels["weekly_fail"]), ([], 1))

    def test_same_hour_stop_and_ban(self):
        self.tapes["BNB"][7] = c.Bar(D(1), D(".8585"), D(1))
        options = [(1, (self.a,)), (7, (self.b,)), (13, (self.a, self.b))]
        sales, labels, _ = self.run_case("rotate", options)
        self.assertEqual([(s.decision, s.symbol) for s in sales], [(1, "BNB"), (13, "BTC")])
        self.assertEqual((sales[0].exit, sales[0].reason, labels["busy"]), (7, "stop", 1))

    def test_rejected_open_never_changes_ban_or_replaces(self):
        self.tapes["BTC"][32] = c.Bar(*([D(80)] * 3))
        options = [(1, (self.a,)), (31, (self.b, self.x)), (37, (self.a, self.b)), (67, (self.a,))]
        for key in ("rotate", "both"):
            sales, labels, _ = self.run_case(key, options)
            self.assertEqual([(s.decision, s.symbol) for s in sales], [(1, "BNB"), (37, "BTC"), (67, "BNB")])
            self.assertEqual(labels["open_fail"], 1)

    def test_rejected_close_keeps_previous_ban(self):
        options = [(1, (self.a,)), (31, (self.b._replace(close=D(80)),)), (37, (self.a, self.x))]
        sales, labels, _ = self.run_case("rotate", options)
        self.assertEqual([(s.decision, s.symbol) for s in sales], [(1, "BNB"), (37, "ETH")])
        self.assertEqual(labels["close_fail"], 1)

    def test_both_skips_rotated_and_unaffordable(self):
        options = [(1, (self.a,)), (31, (self.a, self.b._replace(close=D(80)), self.x))]
        sales, _, reasons = self.run_case("both", options)
        self.assertEqual([s.symbol for s in sales], ["BNB", "ETH"])
        self.assertEqual((reasons["rotate_skip", "BNB"], reasons["size_skip", "BTC"]), (1, 1))

    def test_failure_to_sell_blocks_every_new_entry(self):
        self.tapes["BNB"][2] = None
        options = [(1, (self.a,)), (31, (self.b,))]
        sales, labels, _ = self.run_case("both", options)
        self.assertEqual(([s.symbol for s in sales], labels["missing"]), (["BTC"], 1))
        self.tapes["BNB"][2] = c.Bar(D(1), D(".95"), D(1))
        self.tapes["BNB"][5] = None
        sales, labels, _ = self.run_case("both", options)
        self.assertEqual((sales, labels["unresolved"], labels["outstanding_debit"]), ([], 1, D(".6169161")))

    def test_late_order_withheld(self):
        sales, labels, _ = self.run_case("usual", [(175, (self.a,))])
        self.assertEqual((sales, labels["late"]), ([], 1))

    def test_cap_includes_fixed_charge(self):
        self.assertEqual(c.size(self.rules["BNB"], D(".99"), D("4.2042"), D(0))[0], D(".42"))
        self.assertIsNone(c.size(self.rules["BNB"], D(".99"), D("4.2042"), D(".0002")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
