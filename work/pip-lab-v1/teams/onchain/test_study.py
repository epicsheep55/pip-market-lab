"""Offline controls for reference selection, treatment of missing prices and costs."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction as F
import json
import unittest

import export
import study as s


class Validation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = s.load()
        cls.records = cls.data["anchors"]
        cls.anchors = s.read_anchors(cls.records)
        cls.sets = s.selections(cls.anchors)
        cls.outcomes = s.endpoints(cls.anchors, cls.records)
        cls.report = s.evaluate(cls.data)

    def test_anonymous_input_and_reconciliation(self):
        self.assertEqual(json.loads((s.HERE / "report.json").read_bytes()), self.report)
        self.assertEqual(len(self.records), 506)
        self.assertEqual(len({(x.coin, x.cycle) for x in self.anchors}), 290)
        self.assertEqual(len({x.coin for x in self.anchors}), 79)
        self.assertTrue(all(type(r[2]) is type(r[3]) is int for r in self.records))

    def test_public_rows_only_and_identity_bound(self):
        row = dict(study="Later", reference_only="yes", group="all", mint="M", pair="P", dex="D",
                   quote="USD", original_size="", minutes="15", utc="2026-12-24T18:00:05+00:00",
                   price_utc="2026-12-24T18:00:00+00:00", state="not revisited", later_price_utc="",
                   follow="", elapsed="", close="", move="", cycle="1", open_price="1",
                   retained="1", route="no", both_risks="no", original_approval="no")
        rows = export.project([{"study": "Earlier"}, {"study": "Later", "reference_only": "no"}, row,
                               row | {"pair": "other"}, row | {"quote": "other"}, row | {"dex": "other"}])
        self.assertEqual([x[2] for x in rows], [1] * 4)
        self.assertEqual([x[3] for x in rows], [1, 2, 3, 4])
        with self.assertRaises(ValueError):
            export.project([row | {"mint": ""}])

    def test_no_outcome_or_future_filter(self):
        hidden = [r[:-1] + [None] for r in self.records]
        self.assertEqual(self.sets, s.selections(s.read_anchors(hidden)))
        for cutoff in (1, 87, 213, 359):
            prefix = s.selections(s.read_anchors(hidden[:cutoff]))
            self.assertTrue(all(v == self.sets[k][:len(v)] for k, v in prefix.items()))
        missing = s.endpoints(self.anchors, hidden)
        for group in self.sets.values():
            blank = s.screen(group, missing)
            self.assertEqual(blank["wallet"], s.screen(group, self.outcomes)["wallet"])
            self.assertEqual(blank["observed"], 0)
            self.assertIsNone(blank["isolated_mark_cases"]["reuse"]["mean_usd"])

    def test_chronology_and_repeats(self):
        r = self.records[0]
        with self.assertRaises(ValueError):
            s.read_anchors([r, r])
        for idx, value in [(4, r[4] - 100), (6, r[4] + 1), (6, r[4] - 91), (7, "0"), (10, True)]:
            bad = r.copy()
            bad[idx] = value
            with self.assertRaises(ValueError):
                s.read_anchors([bad])
        later = r.copy()
        later[5] += 1
        later[4] += 1019
        later[6] += 1019
        with self.assertRaises(ValueError):
            s.read_anchors([r, later])
        later[4] += 1
        self.assertEqual(len(s.read_anchors([r, later])), 2)
        with self.assertRaises(ValueError):
            s.read_anchors([later, r])

    def test_endpoint_validation(self):
        j = next(i for i, r in enumerate(self.records) if r[-1])
        x = self.anchors[j]
        for index, value in ((0, x.at + 899), (1, x.cycle), (2, "1021"), (3, "0"), (4, "1000")):
            corrupt = deepcopy(self.records[j])
            corrupt[-1][index] = value
            with self.assertRaises(ValueError):
                s.endpoints([x], [corrupt])
        missing = self.records[j][:-1] + [None]
        with self.assertRaises(ValueError):
            s.endpoints([x, x], [missing, self.records[j]])

    def test_censoring_is_outcome_blind(self):
        x = self.anchors[0]
        self.assertTrue(replace(x, at=s.STOP - 1020).mature)
        censored = replace(x, at=s.STOP - 1019)
        self.assertFalse(censored.mature)
        z = s.screen([censored], {x.key: F(2)})
        self.assertEqual((z["observed"], z["tail_seen"]), (0, 1))
        metrics = self.report["earlier"]["screens"]
        self.assertEqual(metrics["15m_safety"]["tail_seen"], 1)
        self.assertEqual(metrics["15m_all"]["tail_seen"], 0)
        for m in ("15m", "60m"):
            for k in ("starts", "eligible", "observed", "missing", "tail", "gross_positive"):
                self.assertEqual(metrics[m+"_all"][k], metrics[m+"_first"][k] + metrics[m+"_repeat"][k])
        for item in metrics.values():
            self.assertEqual(item["eligible"] + item["tail"], item["starts"])
            self.assertEqual(item["observed"] + item["missing"], item["eligible"])
            self.assertEqual(item["observed_before_cut"] + item["missing_before_cut"], item["starts"])

    def test_fees_flooring_and_storage_thresholds(self):
        self.assertEqual(2*s.FEE, 6129)
        self.assertEqual(s.DEPOSIT, F("93272.65425"))
        for _, d, stress in s.PROFILES:
            w = s.conditions(d, stress)
            target = w["positive_cash_minimum_resale_micro"]
            exact = target / (s.P * s.FACTOR * stress)
            self.assertGreater(s.net_cash_micro(exact, d, stress), 0)
            self.assertLessEqual(s.net_cash_micro(exact - F(1, 10**10), d, stress), 0)
            self.assertTrue(w["opening_cap"])
        self.assertFalse(s.conditions(s.DEPOSIT, 1)["downside_above_85pct"])
        self.assertTrue(s.conditions(0, 1)["downside_above_85pct"])
        self.assertFalse(s.conditions(0, F("0.99"))["immediate_net_at_least_95pct"])

    def test_missing_does_not_become_flat(self):
        self.assertIsNone(s.pct_bounds(0, 0, 0))
        self.assertEqual(s.pct_bounds(2, 3, 10), [20, 50])
        self.assertEqual(s.pct_bounds(0, 3, 3), [0, 100])
        case = s.cash_case([F(11,10), F(9,10)], 5, 0, 1)
        self.assertEqual(case["bounds_pct"], [20, 80])
        self.assertLess(case["mean_without_best_usd"], case["mean_usd"])

    def test_strict_cash_models(self):
        with self.assertRaises(ValueError):
            s.ledger(10, 1)
        wallets = [v["wallet"] for v in self.report["earlier"]["screens"].values()]
        for w in self.report["later"]:
            wallets.extend(w["post_guard_wallets"].values())
            wallets.extend(x["wallet"] for x in w["separately_spaced"]["signals"].values())
        for wallet in wallets:
            self.assertEqual(wallet["start_usd"], 8)
            self.assertEqual(wallet["end_usd"], 8)
            self.assertEqual(wallet["trades"], 0)
            self.assertIsNone(wallet["actual_net_usd"])

    def test_paired_population_stays_separate(self):
        a, b = self.report["later"]
        self.assertEqual(a["separately_spaced"]["reviews"] - a["reviews"], 1)
        self.assertEqual(b["separately_spaced"]["reviews"] - b["reviews"], 0)
        self.assertEqual([a["post_guard_counts"]["joint"], b["post_guard_counts"]["joint"]], [1, 10])
        for obj in (a, b):
            self.assertNotEqual(obj["separately_spaced"]["original_hurdle_pct"],
                                s.conditions(0, 1)["minimum_mark_rise_pct"])
        broken = deepcopy(self.data)
        broken["paired"][0]["followup"]["all"]["both"]["missing"] += 1
        with self.assertRaises(ValueError):
            s.ballot_study(broken)


if __name__ == "__main__":
    unittest.main()
