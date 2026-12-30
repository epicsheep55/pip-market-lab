"""Only synthetic counts, directions, times and dollar amounts. No data readers."""
from fractions import Fraction
from hashlib import sha256
from itertools import combinations_with_replacement, product
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
PIN = {"../ranker.py": "5213fa489b9504a1bb0503334b37849e6d1144424f7760ae7d40a6055ac1752d",
       "../moves.py": "89e0106be8f8727735a5c807b2f33ba5780620fd611182e4ad7f1c67061a86ce",
       "../../creative_pools/policy.py": "08f536382fa81dddcb581508c67295c7f5d1e19209c3b018ffef0b70b069b1f9"}
for name, pinned in PIN.items():
    if sha256((HERE / name).read_bytes()).hexdigest() != pinned:
        raise ValueError(f"Preserve this comparison before testing an update to {name}")
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / "creative_pools")]
import ranker
import moves
import policy


def synthesized(asset, minutes, *, extra=0):
    # Each character is one synthetic slot. X contributes both sides and D a dirty row.
    book = ranker.Book(asset)
    for j, directions in enumerate(minutes):
        for position, symbol in enumerate(directions + "D"*extra):
            slot = (j, position)
            for side in (("buy", "sell") if symbol == "X" else (("sell",) if symbol == "S" else ("buy",))):
                book.add(j, slot, side, True, dict(tag="bad" if symbol == "D" else "none"))
    return book


def priced(a, b):
    return "priced" if a["tag"] == b["tag"] == "none" else "invalid_pair"


class Pressure(unittest.TestCase):
    def test_sweep_59049_five_minute_books(self):
        choices = []
        for size in (1, 2):
            for sequence in combinations_with_replacement((1, 2, 3), size):
                masks = dict(enumerate(sequence))
                twelfths = (sequence.count(1) - sequence.count(2)) * (12 // (size + 2))
                choices.append((masks, twelfths))
        count = 0
        for group in product(choices, repeat=5):
            buckets, values = zip(*group)
            expected = sum(values) - max((n for n in values if n > 0), default=0)
            score = ranker.pressure(buckets)
            self.assertEqual(12 * score, expected)
            count += 1
        self.assertEqual(count, 59_049)

    def test_one_burst_vs_consistent_pressure(self):
        burst = synthesized(1, ("B"*100, "X", "X", "X", "X"))
        broad = synthesized(2, ("B", "B", "B", "BX", "BX"))
        self.assertEqual(burst.pressure(), 0)
        self.assertEqual(broad.pressure(), Fraction(7, 6))
        selected = ranker.choose({1: burst, 2: broad}, priced)
        self.assertEqual(selected["eligible"], [1, 2])
        self.assertEqual(selected["by_pressure"], [2, 1])

    def test_dirty_rows_change_activity_only(self):
        sparse = synthesized(1, ["X"]*5)
        active = synthesized(2, ["X"]*5, extra=7)
        # Ensure both last canonical rows are clean while pressure is unchanged.
        for side in ("buy", "sell"):
            active.add(4, (4, 0), side, True, {"tag": "none"})
        rank = ranker.choose({1: sparse, 2: active}, priced)
        self.assertEqual(rank["scores"], {1: 0, 2: 0})
        self.assertEqual(rank["by_pressure"], [2, 1])

    def test_repeat_slot_mixed_and_reversal_order(self):
        book = synthesized(1, ["B"]*5)
        for _ in range(55):
            book.add(4, (4, 0), "buy", True, {"tag": "none"})
        self.assertEqual(ranker.minute_pressure(book.clean[4]), Fraction(1,3))
        book.add(4, (4, 0), "sell", True, {"tag": "bad"})
        self.assertEqual(len(book.sell_slots()), 0)
        book.add(4, (4, 0), "sell", True, {"tag": "none"})
        self.assertEqual((len(book.sell_slots()), ranker.minute_pressure(book.clean[4])), (1, 0))
        book.add(4, (4, 1), "buy", False, {"tag": "none"})
        self.assertEqual(ranker.minute_pressure(book.clean[4]), Fraction(1,4))
        self.assertFalse(book.modern)
        self.assertEqual(ranker.choose({0: book}, priced)["screening"]["excluded"],
                         {"too_few_recent_sell_slots": 1})

    def test_two_recent_slots_are_distinct_across_minutes(self):
        book = synthesized(0, ["B", "B", "X", "B", "B"])
        for j in (3, 4):
            book.add(j, 7, "sell", True, {"tag": "none"})
        self.assertEqual(len(book.sell_slots()), 1)
        self.assertFalse(ranker.choose({0: book}, priced)["eligible"])
        book.add(4, 8, "sell", True, {"tag": "none"})
        self.assertEqual(ranker.choose({0: book}, priced)["eligible"], [0])

    def test_rejection_priority_and_final_pair(self):
        missing_activity = synthesized(0, ["", "B", "B", "B", "B"])
        dirty = synthesized(1, ["B", "D", "B", "B", "B"])
        few = synthesized(2, ["B"]*5)
        broken = synthesized(3, ["X"]*5)
        broken.add(4, 70, "sell", False, {"tag": "bad"})
        broken.add(4, 71, "buy", False, {"tag": "none"})
        ok = synthesized(4, ["X"]*5)
        called = []
        def inspect(a, b):
            called.append((a["tag"], b["tag"]))
            return priced(a,b)
        books = dict(enumerate((missing_activity, dirty, few, broken, ok)))
        result = ranker.choose(books, inspect)
        self.assertEqual(result["eligible"], [4])
        self.assertCountEqual(called, [("bad", "none"), ("none", "none")])
        self.assertEqual(result["screening"]["excluded"],
                         {"missing_clean_minute": 1, "too_few_recent_sell_slots": 1, "invalid_pair": 1})
        self.assertEqual(result["screening"]["active"], 4)
        refused = ranker.choose({4: ok}, lambda a, b: "reverse_absent")
        self.assertEqual(refused["screening"]["excluded"], {"reverse_absent": 1})
        # The precheck interface certifies priceability only. It supplies no passing floor.
        self.assertTrue(ranker.choose({4: ok}, lambda a, b: "priced")["eligible"])

    def test_dedup_after_screening_before_ranking(self):
        primary = synthesized(1, ["SS"]*5)
        rival = synthesized(1, ["B", "B", "B", "X", "X"])
        books = {8: rival, 6: primary, 7: synthesized(2, ["X"]*5)}
        result = ranker.choose(books, priced)
        self.assertEqual(result["eligible"], [6, 7])
        self.assertEqual(result["by_pressure"], [7, 6])
        self.assertEqual(result["screening"]["excluded"], {"repeated_asset": 1})
        self.assertGreater(rival.pressure(), primary.pressure())
        primary.add(4, 30, "sell", True, {"tag": "bad"})
        again = ranker.choose(books, priced)
        self.assertEqual(again["by_pressure"], [8, 7])
        self.assertEqual(again["entrants"]["archive"], [6, 7])

    def test_all_negative_and_canonical_ties(self):
        books = {i: synthesized(i, ["S"]*5) for i in (5, 2, 7, 1)}
        output = ranker.choose(books, priced)
        self.assertEqual(output["entrants"]["pressure"], [1, 2, 5])
        self.assertEqual(output["screening"]["negative"], 4)
        self.assertEqual(set(output["scores"].values()), {Fraction(-5, 3)})
        self.assertTrue(output["screening"]["tie_across_third"])
        books[7] = synthesized(7, ["SS"]*5)
        self.assertFalse(ranker.choose(books, priced)["screening"]["tie_across_third"])

    def test_close_exact_scores_beat_activity(self):
        a = synthesized(0, ["BB", "B"+"X"*1000, "X", "X", "X"])
        b = synthesized(1, ["BB", "B"+"X"*999, "X", "X", "X"])
        self.assertEqual(b.pressure() - a.pressure(), Fraction(1, 1003*1002))
        result = ranker.choose({0: a, 1: b}, priced)
        self.assertEqual(result["eligible"], [0, 1])
        self.assertEqual(result["by_pressure"], [1, 0])

    def test_future_minute_invalid(self):
        for j in (-1, 5, True, 3.1):
            with self.assertRaises(ValueError):
                ranker.Book(0).add(j, 1, "sell", True, {"tag": "none"})
        with self.assertRaises(ValueError):
            ranker.pressure([{}] * 5)
        with self.assertRaises(ValueError):
            ranker.pressure([{1: 1}] * 6)


class Prices:
    """Synthetic proceeds spy. Calls use the same opaque object for the entire position."""
    class Snapshot:
        def __init__(self, window, gross):
            self.window = window
            self.gross = gross

    def __init__(self, test, cut):
        self.test = test
        self.cut = cut
        self.position = object()
        self.visit = []

    def charge(self, mark, units):
        self.test.assertEqual(units, 50_000)
        return (mark + 19_999) // 20_000

    def entry(self, first, face, mark, cut):
        self.test.assertEqual((first.window, face, mark, cut), (0, 620_000, 100_000_001, self.cut))
        return "priced", self.position

    def liquidation(self, snapshot, lot, mark, cut):
        self.test.assertIs(lot, self.position)
        self.test.assertEqual((mark, cut), (100_020_001, self.cut))
        self.test.assertIn(snapshot.window, range(3, 16))
        self.visit.append(snapshot.window)
        if snapshot.gross is None:
            return "unpriced", 0
        return "priced", snapshot.gross - (1 if cut == 150 else 0)


def synthetic_series(gross):
    return [(j*60, Prices.Snapshot(j, amount)) for j, amount in enumerate(gross)]


class Hindsight(unittest.TestCase):
    def test_every_gap_mask_for_13_sale_windows(self):
        for state in range(1 << 13):
            gaps = [bool(state & (1 << k)) for k in range(13)]
            below = [None if missing else 61_999 for missing in gaps]
            row = moves.classify(below)
            self.assertEqual(row["large"], "unknown" if state else "below")
            self.assertEqual(row["double"], row["large"])
            self.assertEqual(row["prices"], 13 - state.bit_count())
            witnessed = moves.classify([None if missing else 62_000 for missing in gaps])
            self.assertEqual(witnessed["large"], "unknown" if all(gaps) else "witnessed")
            self.assertEqual(witnessed["double"], "unknown" if state else "below")

    def test_first_crossing_and_earliest_peak(self):
        known = [62_000, None, 619_999, 620_000, 620_000] + [0]*8
        row = moves.classify(known)
        self.assertEqual((row["first_large"], row["first_double"], row["peak_window"]), (3, 6, 6))
        self.assertEqual((row["large"], row["double"]), ("witnessed", "witnessed"))
        for threshold, field in ((62_000, "large"), (620_000, "double")):
            for offset in (-1, 0, 1):
                last = moves.classify([0]*12 + [threshold + offset])
                self.assertEqual(last[field], "witnessed" if offset >= 0 else "below")
                self.assertEqual(last["peak_window"], 15)

    def test_invalid_entry_and_incomplete_length(self):
        self.assertIsNone(moves.classify([None]*13, entry="absent")["peak_change"])
        for history in ([None]*12, [None]*14, [None]*12 + [True], [None]*12 + [0.0]):
            with self.assertRaises(ValueError):
                moves.classify(history)
        with self.assertRaises(ValueError):
            moves.classify([0]*13, entry="absent")

    def test_fee_rounding_windows_and_full_quantity(self):
        # Charges independently ceil to 5,001 and 5,002. Stress moves the test sale one unit.
        raw = [0, 2_000_000, 2_000_000, 692_003] + [630_003]*11 + [692_003]
        stamps = [100_000_001] + [100_020_001]*15
        series = synthetic_series(raw)
        for cut in (75, 150):
            math = Prices(self, cut)
            row = moves.reprice(series, stamps, math, cut)
            self.assertEqual(math.visit, list(range(3, 16)))
            self.assertEqual(row["peak_change"], 62_000 if cut == 75 else 61_999)
            self.assertEqual(row["peak_window"], 3)
            self.assertEqual(row["large"], "witnessed" if cut == 75 else "below")
        missing = list(series)
        missing[3] = (180, "absent")
        missing[15] = (900, Prices.Snapshot(15, None))
        row = moves.reprice(missing, stamps, Prices(self, 75), 75)
        self.assertEqual((row["prices"], row["large"], row["double"]), (11, "unknown", "unknown"))
        missing[0] = (0, "unpriced")
        row = moves.reprice(missing, stamps, Prices(self, 75), 75)
        self.assertEqual((row["prices"], row["large"], row["peak_change"]), (0, "unknown", None))

    def test_no_substitution_or_retroactive_screening(self):
        books = {i: synthesized(i, ["X"]*5) for i in range(5)}
        books[4] = synthesized(4, ["B"]*5)
        roster = ranker.choose(books, priced)
        before = {k: list(v) for k, v in roster["entrants"].items()}
        series = {i: synthetic_series([0]*3 + [630_003 + i]*13) for i in range(5)}
        series[0][0] = (0, "missing")
        series[3][3] = (180, Prices.Snapshot(3, 692_003))
        series[4][4] = (240, Prices.Snapshot(4, 1_250_003))
        report = moves.evaluate(roster, series, [100_000_001] + [100_020_001]*15, Prices(self, 75), 75)
        self.assertEqual(roster["entrants"], before)
        self.assertEqual(report["groups"]["pressure"]["entries"], 2)
        self.assertEqual(report["groups"]["pressure"]["large"]["unknown"], 1)
        self.assertEqual(report["groups"]["outside_both"]["large"]["witnessed"], 1)
        self.assertEqual(report["groups"]["excluded"]["double"]["witnessed"], 1)
        self.assertEqual(report["groups"]["eligible"]["double"]["witnessed"], 0)
        self.assertEqual(report["strongest_retained"][0]["activity_rank"], 4)
        self.assertEqual([r["activity_rank"] for r in report["witnessed"]], [4])
        self.assertEqual([r["pressure_rank"] for r in report["witnessed"]], [4])


class DelayAndCash(unittest.TestCase):
    BASIS = 625_000

    @staticmethod
    def tick(j, gross=630_000, fee=5_000, spot=620_000, offset=0):
        return policy.Exit(j*60 + offset, spot*10, 10, gross, fee)

    def schedule(self):
        return ["purchase"] + [self.tick(j) for j in range(1, 16)]

    def run_policy(self, ticks, cover="strict", rule="separate"):
        return policy.follow(self.BASIS, ticks, cover, rule)

    def test_stop_priority_and_strict_profit(self):
        for direction, action in ((-1, "stop"), (0, "stop"), (1, "profit")):
            ticks = self.schedule()
            ticks[1] = self.tick(1, gross=700_000, spot=531_250+direction)
            result = self.run_policy(ticks)
            self.assertEqual((result["reason"], result["due"]), (action, 3))
        ticks = self.schedule()
        self.assertEqual(self.run_policy(ticks)["reason"], "deadline")
        ticks[2] = self.tick(2, gross=630_001)
        self.assertEqual(self.run_policy(ticks)["reason"], "profit")
        self.assertEqual(self.run_policy(ticks, rule="clock")["reason"], "deadline")

    def test_profit_reversal_through_delayed_sale(self):
        for trigger in range(1, 14):
            for left, right, expected_delay in ((59, 0, 61), (0, 59, 179)):
                ticks = self.schedule()
                ticks[trigger] = self.tick(trigger, gross=692_000, offset=left)
                ticks[trigger+1] = "absent"
                ticks[trigger+2] = self.tick(trigger+2, gross=629_999, fee=5_001, offset=right)
                row = self.run_policy(ticks)
                self.assertEqual(ticks[row["due"]].second - ticks[trigger].second, expected_delay)
                self.assertEqual((row["signal_change"], row["change"]), (62_000, -2))
                self.assertEqual((row["due"], row["reason"], row["gaps"]), (trigger+2, "profit", {}))

    def test_a_decision_gap_is_not_a_scheduled_sale_gap(self):
        ticks = self.schedule()
        ticks[1] = "absent"
        ticks[2] = self.tick(2, gross=650_000)
        self.assertEqual(self.run_policy(ticks)["status"], "unresolved_check")
        self.assertEqual(self.run_policy(ticks, "observed")["due"], 4)
        ticks[1] = self.tick(1)
        ticks[4] = "absent"
        ticks[5] = self.tick(5, gross=2_000_000)
        for cover in ("strict", "observed"):
            row = self.run_policy(ticks, cover)
            self.assertEqual((row["status"], row["due"], row["change"]), ("unresolved_sale", 4, None))

    def test_deadline_and_irrevocable_negative_receipt(self):
        ticks = self.schedule()
        ticks[14] = self.tick(14, gross=2_000_000, spot=1)
        ticks[15] = self.tick(15, gross=2_835, fee=5_268)
        due = self.run_policy(ticks)
        self.assertEqual((due["reason"], due["due"], due["recovered"]), ("deadline", 15, -2_433))
        ticks[13] = self.tick(13, gross=632_000)
        due = self.run_policy(ticks)
        self.assertEqual((due["reason"], due["signal"], due["change"]), ("profit", 13, -627_433))

    def test_reject_impossible_timestamp_intervals(self):
        if not __debug__:
            self.fail("Run with normal assertion checks")
        for lag in (60, 180):
            ticks = self.schedule()
            ticks[1] = self.tick(1, gross=700_000)
            ticks[3] = self.tick(3, offset=lag-120)
            with self.assertRaises(AssertionError):
                self.run_policy(ticks)

    def test_no_entry_unsettled_and_negative_cash(self):
        first = policy.fill_cost(True, 104_310_000, True, "new")
        second = policy.fill_cost(True, 104_310_000, False, "new")
        self.assertEqual((first["paid"], first["reserved"], first["bridge"]), (783_959, 789_175, 78_700))
        self.assertEqual((second["paid"], second["reserved"], second["bridge"]), (705_259, 710_475, 0))
        refused = dict(status="no_entry")
        unpriced = dict(**first, status="unresolved_sale")
        priced = dict(**second, status="sold", recovered=-2_433, sale_fee=5_268, change=-707_692)
        row = policy.ledger([refused, unpriced, priced], 0)
        self.assertEqual((row["declined"], row["entries"], row["closed"]), (1, 2, 1))
        self.assertEqual((row["paid"], row["buy_fees"], row["sale_fees"]), (1_489_218, 10_432, 5_268))
        self.assertEqual((row["cash"], row["terminal"], row["open_debit"]), (6_508_349, None, 783_959))
        skip = policy.ledger([refused]*3, 0)
        self.assertEqual((skip["terminal"], skip["paid"], skip["locked"]), (8_000_000, 0, 0))
        self.assertFalse(skip["complete"])

    def test_no_double_settlement_or_free_bridge(self):
        rows = []
        for position in range(3):
            cost = policy.fill_cost(True, 104_310_000, position == 0, "new")
            row = dict(**cost, status="sold", recovered=700_000, sale_fee=5_228,
                       change=700_000 - cost["paid"])
            rows.append(row)
        ledger = policy.ledger(rows, 0)
        self.assertEqual((ledger["paid"], ledger["sale_fees"]), (2_194_477, 15_684))
        self.assertEqual((ledger["terminal"], ledger["change"]), (7_905_523, -94_477))
        self.assertEqual((ledger["before_deposits"], ledger["locked"]), (224_352, 318_829))
        with self.assertRaises(AssertionError):
            policy.ledger([rows[0], rows[0], rows[2]], 0)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--record"]):
        raise SystemExit("Run without arguments to verify")
    suite = unittest.TestSuite()
    names = []
    for case in (Pressure, Hindsight, DelayAndCash):
        cases = unittest.defaultTestLoader.loadTestsFromTestCase(case)
        names.extend(case.__name__ + "." + t._testMethodName for t in cases)
        suite.addTests(cases)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.skipped or result.testsRun != len(names):
        raise SystemExit("Keep current tests for diagnosis")
    summary = dict(scope="PIP-199 synthetic counterexamples only", tests_passed=result.testsRun, tests=names,
                   slot_books=59_049, missing_price_masks=8_192, source_hashes=PIN,
                   own_hashes={n: sha256((HERE / n).read_bytes()).hexdigest()
                               for n in ("challenge.py", "Initial.md", "Costs.json", "Pressure-plan.md")})
    binary = (json.dumps(summary, indent=2) + "\n").encode()
    receipt = HERE / "Synthetic.json"
    if sys.argv[1:]:
        with receipt.open("xb") as file:
            file.write(binary)
    if receipt.read_bytes() != binary:
        raise SystemExit("Preserve previous comparison and investigate")
    print("Synthetic checks reproduced.")
