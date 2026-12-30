"""Offline challenges to PIP-243. Use public metadata only and invented lot fixtures."""
import copy
import json
import unittest
from unittest.mock import Mock

import audit as a


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = a.load_snapshot()
        cls.report = a.analyze(cls.data)
        cls.replica = json.loads((a.HERE / "independent" / "Review.json").read_text())

    def test_new_source_requires_new_run(self):
        with self.assertRaises(ValueError):
            a.load_snapshot(Mock(read_bytes=lambda: a.SOURCE.read_bytes() + b" "))

    def test_invalid_source_scope(self):
        for change in ({"approved": 1}, {"eligible_to_trade": True}, {"private": False},
                       {"reported_time_unknown": 2}, {"rows": 1999}, {"complete_ms": 1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                a.validate(dict(self.data, **change))

    def test_bad_row_or_duplicate(self):
        for val in ({"tvl": "NaN"}, {"tvl": "-1"}, {"volume_24h": "0"}, {"observation_ms": 0},
                    {"mint": self.data["shortlist"][1]["mint"]}, {"pool": self.data["shortlist"][1]["pool"]}):
            data = copy.deepcopy(self.data)
            data["shortlist"][0].update(val)
            with self.assertRaises(ValueError):
                a.validate(data)

    def test_label_folding_is_not_identifier_folding(self):
        self.assertEqual(a.normalized(" MonoRE "), "monore")
        with self.assertRaises(ValueError):
            a.normalized("Мonero")  # Cyrillic first character
        with self.assertRaises(ValueError):
            a.normalized("  ")
        row = self.data["shortlist"][0]
        self.assertNotEqual(a.route_key(a.MAINNET, "SPL", row),
                            a.route_key(a.MAINNET, "SPL", {**row, "mint": row["mint"].lower()}))

    def test_issuer_reference_limits(self):
        mint = a.REFERENCES[a.MAINNET, "SPL", "USDT"]
        self.assertEqual(a.reference_check(a.MAINNET, "SPL", "USDT", mint), "matches_document")
        self.assertEqual(a.reference_check("different-network", "SPL", "USDT", mint), "unresolved")
        self.assertEqual(a.reference_check(a.MAINNET, "other", "USDT", mint), "unresolved")
        self.assertEqual(a.reference_check(a.MAINNET, "SPL", "USDT", None), "unresolved")
        self.assertEqual(a.reference_check(a.MAINNET, "SPL", "USDC", mint), "different_from_document")
        self.assertEqual(self.report["review"][11]["if_canonical_solana_usdt"], "different_from_document")
        self.assertTrue(all(r["quote_reference"] == "matches_document" for r in self.report["review"]))

    def test_no_proceeds_or_permissions(self):
        for item in self.report["review"]:
            self.assertTrue(item["review_only"])
            self.assertFalse(item["eligible_to_trade"])
            self.assertEqual(item["independent_observation_time"], "missing")
            self.assertIsNone(item["realized_cash"])
        self.assertIsNone(self.report["shortlist"]["after_cost_result"])

    def test_no_identifiers_in_output(self):
        result = json.dumps(self.report)
        for row in self.data["shortlist"]:
            for field in ("pool", "mint", "quote_mint"):
                self.assertNotIn(row[field], result)

    def test_marginal_maxima_can_have_different_members(self):
        rows = [dict(tvl=x, volume_24h=y) for x, y in ((1, 5), (1, 6), (2, 6))]
        self.assertEqual(a.sizes(rows, "0"), {"tvl": 2, "volume": 2, "both": 1})

    def test_no_chaining_and_inclusive_endpoint(self):
        rows = [dict(tvl=x) for x in ("10000", "10001", "10002")]
        self.assertEqual(a.largest(rows, ("tvl",), "1"), rows[:2])
        self.assertEqual(a.largest(rows, ("tvl",), "0.99999"), rows[1:])
        self.assertEqual(a.largest(rows[:2], ("tvl",), "0.99999"), rows[:1])
        self.assertEqual(a.largest(rows, ("tvl",), "0.9998"), rows[:1])

    def test_self_join_only(self):
        j = self.report["join_diagnostic"]
        self.assertEqual((j["same_label"], j["same_label_different_mint"], j["same_exact_route"],
                          j["matched_later_prices"]), (30, 10, 20, 0))

    def test_independent_identity(self):
        s, t = self.report["shortlist"], self.replica
        self.assertEqual(self.report["source_sha256"], t["input_sha256"])
        self.assertEqual(s["mints"], t["distinct_base_mints"])
        self.assertEqual(s["pools"], t["distinct_pools"])
        self.assertEqual(s["repeated_exact"], t["exact"]["repeated"])
        self.assertEqual(s["normalized_distinct"], t["normalized"]["distinct"])
        self.assertEqual(s["rows_with_repeated_labels"], t["exact"]["members"])
        self.assertEqual(s["same_label_pairs"], t["normalized"]["pairs"])
        self.assertEqual(s["extra_slots"], t["normalized"]["excess"])
        self.assertEqual(s["wider_shared"], len(t["ambiguous_shortlist_rows"]))
        self.assertEqual(s["quotes"], {k: v["count"] for k, v in t["quotes"].items()})
        self.assertEqual(s["rows"] - s["observations_timed"], t["missing_observation_time"])
        for key, val in self.report["numeric_column_checksums_only"].items():
            self.assertEqual(val, t["all"][key])

    def test_independent_groups(self):
        t, g = self.replica, self.report["one_bp"]
        for own, other in (("tvl", "tvl"), ("volume", "volume_24h"), ("both", "joint")):
            for b, groups in self.report["max_size_by_bps"].items():
                self.assertEqual(groups[own], t["windows_bps"][b][other]["size"])
            self.assertEqual(g["ranks"][own], t["windows_bps"]["1"][other]["rows"][0])
            vals = [int(n) for n in t["leave_one_out_1bp_size_frequencies"][other]]
            self.assertEqual(g["drop_each_range"][own], [min(vals), max(vals)])
            self.assertEqual(g["variants"]["first_per_label"][own],
                             t["retain_first_1bp"]["windows"][other]["size"])
            self.assertEqual(g["variants"]["exclude_all_wider_shared"][own],
                             t["subsets_1bp"]["remove_every_ambiguous_flag"]["windows"][other]["size"])

    def test_independent_overlap(self):
        own = self.report["one_bp"]["conditional_overlap"]
        other = self.replica["conditional_usdc_overlap_1bp"]
        self.assertEqual(own["assignments"], other["assignments"])
        self.assertEqual(own["by_overlap"], other["counts"])
        self.assertEqual(own["shared"], other["observed_overlap"])
        self.assertEqual(own["lower_inclusive"], other["tail_counts"]["at_most_observed"])
        self.assertEqual(own["upper_inclusive"], other["tail_counts"]["at_least_observed"])
        self.assertEqual(own["two_sided"], other["tail_counts"]["no_more_probable"])

    def test_exact_saved_record(self):
        self.assertEqual(self.report, json.loads((a.HERE / "Audit.json").read_text()))


class LotFixture(unittest.TestCase):
    def setUp(self):
        self.entry = dict(network="fiction", token_program="P", quote_program="Q", mint="Base",
                          quote_mint="Quote", pool="Pool", side="buy", observation_ms=100,
                          time_verified=True, decision_ms=102, base_units=10)
        self.sale = dict(self.entry, side="sell", observation_ms=200, decision_ms=202)

    def test_fixture_is_never_approved(self):
        result = a.compare_lot(self.entry, self.sale, 2)
        self.assertTrue(result["same_route_time_and_quantity"])
        self.assertFalse(result["eligible_to_trade"])
        self.assertIsNone(result["after_cost_result"])

    def test_route_fields_and_missing_keys(self):
        for key in ("network", "token_program", "quote_program", "mint", "quote_mint", "pool"):
            for val in (None, "", "OTHER", " "):
                bad = {**self.sale, key: val}
                self.assertFalse(a.compare_lot(self.entry, bad, 2)["same_route_time_and_quantity"])
        self.assertIn("incomplete_route", a.compare_lot({}, {}, 2)["issues"])

    def test_strict_time_direction_and_size(self):
        for change in ({"time_verified": False}, {"time_verified": 1}, {"observation_ms": None},
                       {"observation_ms": 203}, {"observation_ms": 199}, {"base_units": 11},
                       {"observation_ms": 102, "decision_ms": 103}, {"base_units": 10.0},
                       {"base_units": 0}, {"base_units": True}, {"side": "buy"}):
            with self.subTest(change=change):
                result = a.compare_lot(self.entry, {**self.sale, **change}, 2)
                self.assertFalse(result["same_route_time_and_quantity"])
                self.assertFalse(result["eligible_to_trade"])


if __name__ == "__main__":
    unittest.main()
