"""Synthetic boundary tests only. Does not access any price files."""
import unittest
from fractions import Fraction as Q

from verify_six import (ACTIVE, COLUMNS, COSTS, FIRST_MS, NAMES, SEED, STAKE, TIMES, Account,
                        Candle, affordable, best_case, decision, evaluate, parse_series, time_of)


def bar(o=100, c=None, high=None, low=None):
    c = o if c is None else c
    return Candle(Q(o), Q(max(o, c) if high is None else high), Q(min(o, c) if low is None else low), Q(c))


def panel():
    return {s: [bar()] * 141 for s in (*NAMES, "SOL")}


def example(rule, data, names=("ADA",), cost="standard", t=20):
    book = Account(COSTS[cost], rule)
    book.window(data, t, names)
    return book


def close_for_gain(micros):
    return Q((626200 + micros) * 100 * 1000000, 620000 * 998 * 998)


class Validation(unittest.TestCase):
    def setUp(self):
        self.rows = [[str(FIRST_MS + i * 60000), "1.2", "1.3", "1", "1.1", "2.5",
                      str(FIRST_MS + 60000 * i + 59999), "1"] for i in range(141)]

    def parse(self, rows):
        return parse_series(("\n".join(",".join(row) for row in [COLUMNS, *rows]) + "\n").encode())

    def test_valid_clock_and_exact_decimals(self):
        self.assertEqual(FIRST_MS, 1798488000000)
        self.assertEqual(time_of(140), "22:20")
        series = self.parse(self.rows)
        self.assertEqual(len(series), 141)
        self.assertEqual(series[139], Candle(Q(6,5), Q(13,10), Q(1), Q(11,10)))

    def test_missing_repeated_swapped_and_extra_minutes(self):
        r = self.rows
        for broken in (r[:-1], r[1:], r+[r[0]], [r[1], r[0], *r[2:]], [r[0], *r[:-1]]):
            with self.assertRaises(ValueError):
                self.parse(broken)

    def test_invalid_endpoints_range_volume_count_and_times(self):
        for k, bad in [(0, "0"), (1, "0.9"), (1, "NaN"), (2, "1.19"), (3, "1.15"), (4, "1.4"),
                       (4, "Infinity"), (5, "0.00"), (5, "-1"), (5, "2_1"), (6, str(FIRST_MS+60000)),
                       (7, "1.2"), (7, "0")]:
            rows = [row.copy() for row in self.rows]
            rows[0][k] = bad
            with self.subTest(column=k, value=bad), self.assertRaises(ValueError):
                self.parse(rows)

    def test_missing_primary_and_control(self):
        data = panel()
        del data["ADA"]
        report, sales, bounds = evaluate(data)
        self.assertEqual(bounds, [])
        self.assertIsNone(report["passes_two_cost_comparison"])
        self.assertIsNone(report["reports"]["standard"]["Fixed"]["ending_cash"])
        self.assertEqual({r["rule"] for r in sales}, {"SOL"})
        data = panel()
        del data["SOL"]
        report, sales, bounds = evaluate(data)
        self.assertEqual(len(bounds), 72)
        self.assertIsNone(report["reports"]["standard"]["SOL"]["ending_cash"])
        self.assertEqual(report["reports"]["standard"]["Fixed"]["ending_cash"], SEED)


class Signals(unittest.TestCase):
    def test_strict_breadth_ties_and_timing(self):
        data = panel()
        for s in NAMES[:5]:
            data[s][19] = bar(c=101)
        data["SOL"][19] = bar(c=10000)
        data["XRP"][20] = bar(c=500)
        data["XLM"][21] = bar(1000)
        self.assertEqual(decision(data, 20)["selected"], [])
        data["XRP"][0] = bar(o=50, c=100)
        first = decision(data, 20)
        self.assertEqual(first["rising"], 6)
        self.assertEqual(first["selected"], ["XRP", "ADA", "ATOM"])
        self.assertEqual(decision(data, 40)["rising"], 0)

    def test_early_profit_reversal_and_delay(self):
        data = panel()
        data["ADA"][20] = bar(800)
        data["ADA"][21] = bar(c=110)
        data["ADA"][22] = bar(120)
        data["ADA"][23] = bar(93, low=30)
        row = example("Separate", data).sales[0]
        self.assertEqual((row["entry"],row["signal"],row["exit"]), (21,21,23))
        self.assertEqual(row["reason"], "profit")
        self.assertEqual(row["exit_price"], "93")
        self.assertLess(row["net"], 0)
        self.assertEqual(example("Fixed", data).sales[0]["reason"], "low_stop")

    def test_threshold_exact_and_one_micro_below(self):
        data = panel()
        data["ADA"][21] = bar(c=close_for_gain(6199))
        data["ADA"][22] = bar(c=close_for_gain(6200))
        for rule in ("Separate", "Joint"):
            row = example(rule, data).sales[0]
            self.assertEqual((row["signal"], row["signal_net"], row["exit"]), (22, 6200, 24))

    def test_signal_last_permitted_minute(self):
        data = panel()
        data["ADA"][37] = bar(c=110)
        data["ATOM"][38] = bar(c=110)
        rows = example("Separate", data, ("ADA", "ATOM")).sales
        self.assertEqual([(r["signal"], r["exit"]) for r in rows], [(37, 39), (None, 40)])

    def test_joint_uses_stopped_lot_and_original_count(self):
        data = panel()
        data["ADA"][21] = bar(low=85)
        for i, target in ((21,59952), (22,59953)):
            for s in ("BTC", "ETH"):
                data[s][i] = bar(c=close_for_gain(target))
        rows = example("Joint", data, ("ADA","BTC","ETH")).sales
        self.assertEqual(rows[0]["net"], -101306)
        self.assertEqual([(s["signal_combined"], s["signal"], s["exit"]) for s in rows[1:]],
                         [(18600,22,24), (18600,22,24)])

    def test_joint_and_separate_are_distinct(self):
        data = panel()
        data["BTC"][21] = bar(c=110)
        names = ("BTC", "ADA", "ATOM")
        separate = example("Separate", data, names)
        joint = example("Joint", data, names)
        self.assertEqual([r["exit"] for r in separate.sales], [23,40,40])
        self.assertEqual([r["exit"] for r in joint.sales], [23,23,23])

    def test_entry_minute_low_precedes_trigger(self):
        data = panel()
        data["ADA"][21] = bar(c=200, low=85)
        s = example("Separate", data).sales[0]
        self.assertEqual((s["entry"], s["exit"], s["signal"], s["reason"]), (21,21,None,"low_stop"))

    def test_worse_open_preempts_profit_and_expiry(self):
        data = panel()
        data["ADA"][21] = bar(c=200)
        data["ADA"][23] = bar(75, low=15)
        s = example("Separate", data).sales[0]
        self.assertEqual((s["reason"], s["signal"], s["exit_price"]), ("opening_stop",21,"75"))
        data["ATOM"][40] = bar(85, low=25)
        s = example("Fixed", data, ("ATOM",)).sales[0]
        self.assertEqual((s["reason"], s["exit_price"]), ("opening_stop", "85"))

    def test_intervening_bar_can_stop_prior_request(self):
        data = panel()
        data["ADA"][21] = bar(c=200)
        data["ADA"][22] = bar(low=84)
        s = example("Separate", data).sales[0]
        self.assertEqual((s["reason"], s["signal"], s["exit"]), ("low_stop",21,22))

    def test_scheduled_sale_excludes_low(self):
        data = panel()
        data["ADA"][40] = bar(110, low=1)
        row = example("Fixed", data).sales[0]
        self.assertEqual((row["reason"], row["exit_price"]), ("time", "110"))


class Accounting(unittest.TestCase):
    def test_exact_fixed_and_proportional_deductions(self):
        for tier, fixed, q in (("standard",6200,998), ("stress",12400,995), ("low",620,999)):
            cost = COSTS[tier]
            self.assertEqual(cost.debit, STAKE + fixed)
            for p in (6200000, 6200009, 5371298):
                self.assertEqual(cost.credit(Q(p,6200000)), p*q*q // 10000000)
        self.assertEqual(COSTS["standard"].gain(Q(1)), -8678)

    def test_affordability_limits(self):
        for cost in COSTS.values():
            amt = cost.debit
            self.assertIsNone(affordable(amt, 10*amt-SEED, amt))
            self.assertEqual(affordable(amt, 10*amt-SEED-1, amt), "ten_percent")
            self.assertEqual(affordable(amt-1, 0, amt), "free_cash")
        self.assertEqual(affordable(SEED, SEED, 820001), "ticket_cap")

    def test_cash_running_denials_repeated_choices(self):
        data = panel()
        for i in TIMES:
            for s in NAMES:
                data[s][i-1] = bar(c=120)
        for s in NAMES[:3]:
            data[s][22] = bar(1)
        result, _, _ = evaluate(data)
        for tier in COSTS:
            for rule in ACTIVE:
                details = result["reports"][tier][rule]
                self.assertEqual((details["sales"], details["rejected"]), (3,15))
                self.assertEqual(details["ending_cash"], details["by_clock"][0]["cash"])

    def test_passive_controls_do_not_stop(self):
        data = panel()
        for s in ("BTC", "ETH", "BNB", "SOL"):
            data[s][21] = bar(o=50, low=1)
            data[s][90] = bar(20)
            data[s][140] = bar(90, c=78, low=1)
        r, sales, _ = evaluate(data)
        for tier in COSTS:
            for rule, size in (("Hold",3), ("SOL",1)):
                self.assertEqual(r["reports"][tier][rule]["net"], size*COSTS[tier].gain(Q(90,50)))
        self.assertTrue(all((s["entry"], s["exit"], s["reason"]) == (21,140,"hold") for s in sales))

    def test_repeated_selection_across_boundaries(self):
        data = panel()
        for t in TIMES:
            for s in NAMES:
                data[s][t-1] = bar(c=101)
        result, sales, _ = evaluate(data)
        self.assertEqual(result["eligible_windows"], 6)
        for tier, cost in COSTS.items():
            for rule in ACTIVE:
                path = result["reports"][tier][rule]
                self.assertEqual(path["sales"], 18)
                self.assertEqual(path["net"], cost.gain(Q(1)) * 18)
                starts = [s["entry"] for s in sales if s["name"] == "ADA" and
                          s["cost"] == tier and s["rule"] == rule]
                self.assertEqual(starts, [21,41,61,81,101,121])

    def test_distinguish_only_standard_from_both_costs(self):
        data = panel()
        for s in NAMES[:6]:
            data[s][19] = bar(c=101)
        data["ADA"][21] = bar(c=Q(1025,10))
        data["ADA"][23] = bar(115)
        result, _, _ = evaluate(data)
        self.assertTrue(result["comparisons"]["standard"]["separate_beats_active_and_cash"])
        self.assertFalse(result["comparisons"]["stress"]["separate_beats_active_and_cash"])
        self.assertFalse(result["passes_two_cost_comparison"])
        data["ADA"][21] = bar(c=105)
        self.assertTrue(evaluate(data)[0]["passes_two_cost_comparison"])


class Bounds(unittest.TestCase):
    def test_high_before_low_is_unavailable(self):
        bars = panel()["ADA"]
        bars[20] = bar(1, high=5000)
        bars[21] = bar(100, high=180)
        bars[25] = bar(100, low=50, high=101)
        bars[40] = bar(99, high=2000)
        result = best_case(bars, 20)
        self.assertEqual(result[:3], (Q(101,50),25,25))
        bars[40] = bar(102, high=2000)
        self.assertEqual(best_case(bars,20)[:3], (Q(102,50),25,40))

    def test_all_72_bounds_by_brute_force(self):
        data = panel()
        for n, s in enumerate(NAMES):
            data[s] = [bar(200, high=200+(i+7*n)%29, low=200-(i*(n+1))%27) for i in range(141)]
        report, _, bounds = evaluate(data)
        self.assertEqual(len(bounds), 72)
        for record in bounds:
            t = record["t"]
            candles = data[record["name"]]
            best = max(((candles[b].h if b != t+20 else candles[b].o) / candles[a].l, -a, -b)
                       for a in range(t+1,t+20) for b in range(a,t+21))
            self.assertEqual((-best[1], -best[2]), (record["entry"], record["exit"]))
            for tier, cost in COSTS.items():
                self.assertEqual(record[tier], cost.gain(best[0]))
        for tier in COSTS:
            self.assertEqual(report["comparisons"][tier]["positive_bounds"], 72)

    def test_all_cash_no_movement(self):
        report, _, bounds = evaluate(panel())
        self.assertFalse(report["passes_two_cost_comparison"])
        for tier in COSTS:
            comparison = report["comparisons"][tier]
            self.assertEqual((comparison["positive_windows"], comparison["positive_bounds"]), (0,0))
            self.assertTrue(comparison["identical_active_trades"])
            self.assertTrue(all(b[tier] < 0 for b in bounds))


if __name__ == "__main__":
    unittest.main(verbosity=2)
