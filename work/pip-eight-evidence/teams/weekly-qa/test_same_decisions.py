"""Offline synthetic checks. Run with python -B test_same_decisions.py -v."""
import sys
sys.dont_write_bytecode = True
import unittest
from unittest.mock import patch

import same_decisions as qa
from same_decisions import n, w, S, T


def bar(p):
    return p, p, p, p, 800


class SameDecisionTests(unittest.TestCase):
    def setUp(self):
        self.lo = n.stamp("2026-01-05")
        self.hi = self.lo + 28 * n.D
        self.times = [self.lo + i * 7 * n.D for i in range(4)]
        self.q = {t: bar(61.) for t in range(self.lo - S, self.hi, S)}
        self.forecasts = [dict(t=t, why="ok", mc=.028, history=.028, price=61.)
                          for t in self.times]
        # The original confidence interval is independent of the accounting check.
        ci = patch.object(n, "ci", return_value=None)
        ci.start()
        self.addCleanup(ci.stop)

    def row(self, choice=0):
        scenarios = {key: w.wallet(self.q, self.forecasts, self.lo, self.hi, choice, fr)
                     for key, fr in w.FILL.items()}
        return dict(name=w.WEEKS[choice], **scenarios)

    def compare(self, row):
        prices = qa.observations(self.q, self.lo, self.hi, row["cap"]["selected"])
        return qa.compare(row, prices)

    def test_reprices_selected_without_changing_the_gate(self):
        row = self.row()
        self.assertEqual(row["worse"]["selected"], [])
        self.assertEqual(row["cap"]["selected"], self.times)
        result = self.compare(row)
        self.assertEqual(result["original_selection"]["worse"]["cap_only"], 4)
        self.assertEqual(result["same_decisions"]["worse"]["selected"], self.times)
        self.assertTrue(result["cap_reconciled"])
        self.assertLess(result["same_decisions"]["worse"]["net"], row["cap"]["net"])

    def test_fee_repricing_and_reserve_restriction(self):
        self.q = {t: bar(100.) for t in self.q}
        row = self.row(3)
        out = self.compare(row)
        arms = out["same_decisions"]
        self.assertEqual(arms["cap"]["closed"][0]["principal"], 710_000)
        self.assertEqual(arms["lower"]["closed"][0]["principal"], 720_000)
        self.assertEqual(arms["full"]["counts"], {"full reserve": 4})
        self.assertEqual(arms["full"]["net"], 0)
        self.assertIsNone(out["same_principal"]["full"]["net"])
        self.assertAlmostEqual(out["same_principal"]["lower"]["net"],
                               row["cap"]["net"] + (50_000 - 21_000) * 200 * 4 / 1e9)
        for variant in w.FILL:
            self.assertEqual(arms[variant]["closed"], row[variant]["closed"])

    def test_fixed_size_can_become_unaffordable(self):
        row = self.row()
        out = self.compare(row)
        cap = out["same_decisions"]["cap"]
        stress = out["same_decisions"]["sale_stress"]
        self.assertEqual(cap["closed"][1]["principal"], 750_000)
        self.assertEqual(stress["closed"][1]["principal"], 740_000)
        self.assertEqual(stress["closed"][0]["returned"], cap["closed"][0]["returned"] * 99 // 100)
        frozen = out["same_principal"]["sale_stress"]
        self.assertFalse(frozen["complete"])
        self.assertIsNone(frozen["net"])
        self.assertEqual(frozen["skipped"][0]["reason"], "fixed principal above cap")

    def test_unobserved_open_skips_and_unobserved_exit_stops(self):
        del self.q[self.times[0] + S]
        del self.q[self.times[2] + 4 * S]
        row = self.row()
        out = self.compare(row)
        self.assertEqual(out["cap_selected"], self.times[:3])
        for case in out["same_decisions"].values():
            self.assertEqual(case["n"], 1)
            self.assertEqual(case["counts"], {"entry missing": 1})
            self.assertEqual(case["pending"]["at"], self.times[2] + S)
            for key in ("net", "stress", "no_best", "against_idle"):
                self.assertIsNone(case[key])
        self.assertFalse(out["same_principal"]["lower"]["complete"])

    def test_source_truncation_also_invalidates_skipping_variant(self):
        self.q = {t: bar(100.) for t in self.q}
        del self.q[self.lo + 2 * S]
        full = self.compare(self.row(3))["same_decisions"]["full"]
        self.assertIsNone(full["pending"])
        self.assertIsNotNone(full["source_pending"])
        self.assertIsNone(full["net"])

    def test_changed_affordability_can_create_overlap(self):
        t1 = self.lo
        t2 = t1 + n.CH
        self.forecasts = [dict(t=t, why="ok", mc=.1, history=.1) for t in (t1, t2)]
        self.q.update({k: bar(498.) for k in range(t1 + S, t2 - S, S)})
        self.q.update({k: bar(452.) for k in range(t2 - S, t2 + S + T, S)})
        row = self.row(3)
        self.assertEqual(row["cap"]["selected"], [t1, t2])
        self.assertEqual(row["cap"]["counts"], {"changed ticket": 1})
        out = self.compare(row)
        lower = out["same_decisions"]["lower"]
        self.assertEqual(lower["counts"], {"overlap": 1})
        self.assertEqual(lower["closed"][0]["signal"], t1)
        self.assertEqual(lower["closed"], row["lower"]["closed"])

    def test_stop_before_target_and_gap_after_stop(self):
        self.q[self.lo + S] = (61., 78., 42., 63., 800)
        del self.q[self.lo + 2 * S]
        trade = self.compare(self.row())["same_decisions"]["lower"]["closed"][0]
        self.assertEqual((trade["exit"], trade["reason"], trade["sell"]),
                         (42., "stop", self.lo + 2 * S))

    def test_gas_and_one_account(self):
        ticks = [self.lo + j * 7 * n.D for j in range(90)]
        prices = (61., 61., {t: qa.Observation(61., 61., (t + T + S, 61., "time"))
                             for t in ticks})
        cap = qa.replay(prices, ticks, qa.CASES["cap"])
        self.assertEqual((cap["n"], cap["gas"], cap["counts"]), (81, 1_900_000, {"gas": 9}))
        lower = qa.replay(prices, cap["selected"], qa.CASES["lower"])
        self.assertEqual(lower["n"], 81)
        self.assertGreater(lower["gas"], cap["gas"])

    def test_invalid_inputs_do_not_silently_change_results(self):
        row = self.row()
        row["cap"]["closed"][0]["qty"] += 1
        with self.assertRaisesRegex(ValueError, "mismatch in closed"):
            self.compare(row)
        with self.assertRaisesRegex(ValueError, "unique and ordered"):
            qa.replay((61., 61., {}), [self.lo, self.lo], qa.CASES["cap"])
        del self.q[self.lo - S]
        with self.assertRaisesRegex(ValueError, "missing decision mark"):
            qa.observations(self.q, self.lo, self.hi, self.times)

    def test_all_seven_arms_and_zero_trades(self):
        lo, hi = w.calendar("2026")
        self.q[lo], self.q[hi - S] = bar(61.), bar(63.)
        slots = w.schedule(lo, hi)
        forecasts = [dict(t=t, why="ok", price=61., mc=-.1, history=.04)
                     if t in self.times else dict(t=t, why="missing mark") for t in slots]
        rows = []
        for i, name in enumerate(qa.NAMES):
            choice = i if i < 4 else None
            ticks = forecasts if choice is not None else self.forecasts
            items = {k: w.wallet(self.q, ticks, lo, hi, choice, f) for k, f in w.FILL.items()}
            rows.append(dict(name=name, **items))
        packet = dict(period="2026", start=lo, end=hi, slots=slots, forecasts=forecasts, rows=rows)
        out = qa.audit(packet, self.q)
        self.assertEqual(len(out["rows"]), 7)
        self.assertEqual(out["unique_decisions"], 4)
        self.assertEqual(out["rows"][0]["same_decisions"]["lower"]["n"], 0)
        self.assertTrue(all(v["cap_reconciled"] for v in out["rows"]))
        self.assertEqual(n.dump(out), n.dump(qa.audit(packet, self.q)))
        packet["forecasts"][0]["price"] = 83.
        with self.assertRaisesRegex(ValueError, "mark mismatch"):
            qa.audit(packet, self.q)

    def test_two_month_cache_and_offline_only(self):
        starts = [n.stamp(f"2022-0{i}-01") for i in (1, 2, 3)]
        known = {n.iso(t)[:7]: {"check": i} for i, t in enumerate(starts)}

        def fake(m, client):
            self.assertIsNone(client)
            return {n.stamp(m + "-01"): bar(60.)}, known[m].copy()

        with patch.object(n, "read", return_value=known), patch.object(w.o, "one", side_effect=fake):
            tape = qa.MonthlyTape(True)
            self.assertTrue(all(t in tape for t in starts))
            self.assertEqual(tape.month.cache_info().currsize, 2)
            self.assertEqual(tape[starts[-1]], bar(60.))
            self.assertEqual(tape.month.cache_info().hits, 1)


if __name__ == "__main__":
    unittest.main()
