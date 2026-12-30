"""Constructed cases only. No proposed nomination or implementation is accessed."""
import unittest
from collections import Counter
from decimal import Decimal as D
from itertools import chain

from calculate import Bar, Sale, SPAN, END, INITIAL, read_nominations, reasons, settle, size, stamp, summarize


class EdgeChecks(unittest.TestCase):
    def setUp(self):
        self.spec = dict(minimum=D(".01"), maximum=D(100), min_funds=D(".1"),
                         quote_min=D(".1"), quote_max=D(100), step=D(".01"), tick=D(".01"))
        self.tape = [Bar(D(1), D(".97"), D(1))] * 60

    def replay(self, picks=("SOL",), end=60, passive=False):
        return settle(picks, 1, end, {"SOL": self.spec}, {"SOL": self.tape}, D(".0002"), passive)

    def test_exact_charges_and_both_ticks(self):
        records, _ = self.replay()
        self.assertEqual(records, [Sale(1, "SOL", 2, 26, "time", D(".61"), D("1.01"), D(".99"),
                                        D(".6169161"), D(".6030961"), D("-.01382"), D("7.98618"))])

    def test_cap_includes_fee_and_fixed_charge(self):
        self.assertEqual(size(self.spec, D(".99"), D("4.2042"), D(0)),
                         (D(".42"), D("1"), D(".42042")))
        self.assertIsNone(size(self.spec, D(".99"), D("4.2042"), D(".0002")))

    def test_stressed_minimum_and_lot_floor(self):
        self.spec["min_funds"] = D(".52")
        self.assertEqual(self.replay()[1]["failed_close"], 1)
        self.spec["min_funds"] = D(".1")
        self.spec["minimum"] = D(".62")
        self.assertEqual(self.replay()[1]["failed_close"], 1)

    def test_independent_entry_gate(self):
        self.tape[2] = Bar(D("80"), D("80"), D("80"))
        self.assertEqual(self.replay()[1], {"failed_open": 1})
        self.tape[2] = None
        self.assertEqual(self.replay()[1], {"missing_entry": 1})

    def test_skip_intervening_hour_and_block_late_review(self):
        self.tape[1] = None
        self.assertEqual(len(self.replay(end=27)[0]), 1)
        self.assertEqual(self.replay(end=26)[1], {"late": 1})

    def test_stop_at_threshold_and_sale_hour_overlap(self):
        self.tape[7] = Bar(D(1), D(".8585"), D(".99"))
        records, counts = self.replay(["SOL"] * 3)
        self.assertEqual((records[0].exit, records[0].reason, records[0].sale), (7, "stop", D(".85")))
        self.assertEqual((counts["busy"], records[1].decision), (1, 13))

    def test_gap_stop_and_no_passive_stop(self):
        self.tape[3] = Bar(D(".80"), D(".79"), D(".79"))
        self.assertEqual(self.replay()[0][0].sale, D(".79"))
        self.assertEqual(self.replay(passive=True)[0][0].exit, 59)

    def test_deadline_open_ignores_final_low(self):
        self.tape[26] = Bar(D(1), D(".10"), D(".10"))
        self.assertEqual(self.replay()[0][0].reason, "time")

    def test_missing_or_ineligible_sale_freezes_account(self):
        for hour, bar in ((4, None), (26, None), (26, Bar(*([D(".05")] * 3)))):
            with self.subTest(hour=hour, bar=bar):
                old = self.tape[hour]
                self.tape[hour] = bar
                records, skips = self.replay(["SOL"] * 6)
                self.assertEqual(records, [])
                self.assertEqual(skips, {"unresolved": 1, "outstanding_debit": D(".6169161")})
                row, _ = summarize("fake", "all", 200, records, skips, INITIAL)
                self.assertIsNone(row["cash"])
                self.assertEqual(reasons(row), ["incomplete"])
                self.tape[hour] = old

    def test_positive_only_removals_and_closed_drawdown(self):
        for amounts, expected in [
                (("-.1", "-.5", "-.2"), ("7.2", "7.2", ".8", "")),
                (("-.1", ".5", "-.2"), ("7.7", "7.7", ".2", "BTC")),
                ((".4", ".3", "-.1"), ("8.2", "8.3", ".1", "BTC"))]:
            net, fake = INITIAL, []
            for i, (symbol, amount) in enumerate(zip(("SOL", "BTC", "SOL"), amounts)):
                h = 168 + 30 * i
                net += D(amount)
                fake.append(Sale(h, symbol, h + 1, h + 25, "time", None, None, None, D(".60"),
                                 D(".60") + D(amount), D(amount), net))
            row, months = summarize("fake", "all", 0, fake, Counter(abstain=2053), INITIAL)
            self.assertEqual([row["no_best"], row["no_asset"], row["drawdown"]], list(map(D, expected[:3])))
            self.assertEqual((row["best_asset"], row["repeats"], row["repeated_assets"]), (expected[3], 1, 1))
            self.assertEqual((len(months), months[-1]["days"], months[-1]["cash"]), (17, 27, net))

    def test_open_purchase_is_unavailable_at_month_end(self):
        h = 168 + 30 * 24 + 6
        fake = Sale(h, "SOL", h + 1, h + 25, "time", None, None, None, D(".61"),
                    D(".57"), D("-.04"), D("7.96"))
        _, months = summarize("fake", "all", 0, [fake], Counter(abstain=2055), INITIAL)
        self.assertEqual((months[0]["start_plus_closed_net"], months[0]["open_debit"], months[0]["cash"]),
                         (INITIAL, D(".61"), D("7.39")))
        self.assertEqual((months[1]["open_debit"], months[1]["cash"]), (0, D("7.96")))

    def test_requirements(self):
        good = dict(span="all", unresolved=0, sales=100, cash=D(9), passive=D(8),
                    no_best=D("8.01"), no_asset=D("8.01"))
        self.assertFalse(reasons(good))
        for key, value in (("sales", 99), ("passive", 9), ("no_best", 8), ("no_asset", 8)):
            self.assertEqual(reasons({**good, key: value}), [key])
        self.assertEqual(reasons({**good, "cash": 8}), ["cash", "passive"])
        self.assertFalse(reasons({**good, "span": "recent", "sales": 1, "no_best": 7, "no_asset": 7}))

    def test_synthetic_interface_only(self):
        names = ["original"] + [f"{team}/fake{i}" for team in ("costs", "ideas", "robustness") for i in range(8)]
        header = ["rule", "decision_utc", "symbol"]
        utc = [stamp(h) for h in range(SPAN["all"], END, 6)]
        blank = [""] * len(utc)
        source = chain([header], ((name, t, "") for name in names for t in utc))
        self.assertEqual(len(read_nominations(source, blank)), 25)
        for bad in ([["original", utc[1], ""]], [["original", utc[0], "SOL"]],
                    [["ideas/fake", utc[0], "ABC"]], [["costs/fake", utc[0], "BNB"]],
                    [["original", utc[0], ""]] * 2, [["original", utc[0], ""]]):
            with self.assertRaises(ValueError):
                read_nominations(iter([header, *bad]), blank)


if __name__ == "__main__":
    unittest.main(verbosity=2)
