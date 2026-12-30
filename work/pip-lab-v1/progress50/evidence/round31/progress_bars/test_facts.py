"""Run with Python 3.12 -B -I -S. Mutations use in-memory copies only."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest
from unittest.mock import patch


f = run_path(str(Path(__file__).with_name("facts.py")))
raw = {key: (f["_ROOT"] / key).read_bytes() for key in f["SOURCES"]}
docs = {k: v.decode("utf-8") if k == f["_EXAMPLE"] else json.loads(v) for k, v in raw.items()}


class FactsTests(unittest.TestCase):
    def test_retained_counts_only(self):
        r = f["proof"]()
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)
        self.assertEqual((r["gone"], r["n"], r["verified_trades"], r["fresh_target"]),
                         (1, 4, 0, 100))
        self.assertEqual((r["diagnostic_50c_checks"], r["distinct_pools"], r["usable_pairs"]),
                         (7, 1, 0))
        self.assertEqual((r["synthetic_checks"], r["unconfirmed_source_cases"],
                          r["synthetic_pairs_accepted"]), (47, 6, 0))
        self.assertIs(r["retained_discovery"], False)
        self.assertIs(r["live_authority"], False)

    def test_absent_or_changed_proof_withholds_summary(self):
        for key in raw:
            with self.subTest(key=key), self.assertRaises(ValueError):
                f["_review"]({k: v for k, v in raw.items() if k != key})
            with self.subTest(key=key), self.assertRaises(ValueError):
                f["_review"](raw | {key: raw[key] + b" "})
        with patch.object(Path, "read_bytes", side_effect=FileNotFoundError):
            with self.assertRaises(ValueError):
                f["proof"]()

    def reject(self, document, path, key, value):
        altered = deepcopy(docs)
        obj = altered[f[document]]
        for name in path:
            obj = obj[name]
        obj[key] = value
        with self.assertRaises(ValueError):
            f["_summarize"](altered)

    def test_self_report_reclassified_even_if_totals_agree(self):
        changed = deepcopy(docs)
        cases = changed[f["_CHECKS"]]["cases"]
        a, b = "invented lower network cost", "absent sale"
        cases[a], cases[b] = cases[b], cases[a]
        with self.assertRaisesRegex(ValueError, "invented lower network cost"):
            f["_summarize"](changed)
        self.reject("_CHECKS", (), "synthetic", False)
        self.reject("_CHECKS", (), "accepted_pairs", 1)

    def test_synthetic_success_cannot_supply_a_retained_positive(self):
        path = ("synthetic_examples", "sealed_synthetic")
        for key, value in (("synthetic", False), ("gone", 2), ("verified_trades", 1),
                           ("costs_verified", True), ("price_pair", True)):
            self.reject("_CONTROLS", path, key, value)
        self.reject("_CURRENT", (), "accepted_index", 0)
        self.reject("_CURRENT", (), "reviewed_ms", 201000)
        self.reject("_CURRENT", (), "gone", 2)

    def test_diagnostic_is_not_trade_or_authority(self):
        self.reject("_IMPACT", (), "verified_new_trades", 7)
        self.reject("_IMPACT", (), "execution_permitted", True)
        self.reject("_IMPACT", ("cohorts", "guard50"), "usable", 1)
        self.reject("_BASE", ("record",), "completed", 1)
        self.reject("_BASE", ("steps", 3), "gone", 1)

    def test_rejected_type_substitution_and_cross_reference(self):
        self.reject("_CURRENT", (), "verified_trades", False)
        self.reject("_CURRENT", (), "live_authority", 0)
        self.reject("_BASE", ("steps", 0), "gone", True)
        self.reject("_CHECKS", ("sources",), f["_BASE"], "0"*64)


if __name__ == "__main__":
    unittest.main()
