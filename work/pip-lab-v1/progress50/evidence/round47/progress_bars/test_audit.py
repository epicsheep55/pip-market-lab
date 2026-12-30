"""Synthetic values only. Run with Python 3.12 -B -I -S test_audit.py."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
validate = run_path(str(HERE / "audit.py"))["validate"]
REASONS = ("synthetic_complete", "envelope", "selection", "identity", "clocks",
           "pricing", "costs", "independent")


def report(reason):
    return dict(mode="synthetic-only", complete_hypothesis=reason == "synthetic_complete",
                reason=reason, verified_trades=0, official_credit=0,
                live_authority=False, trusted=False)


class BoundaryTests(unittest.TestCase):
    def test_all_eight_forms_are_read_only(self):
        for reason in REASONS:
            payload = report(reason)
            snapshot = deepcopy(payload)
            with self.subTest(reason=reason), patch("builtins.open", side_effect=AssertionError), \
                    patch("pathlib.Path.open", side_effect=AssertionError):
                self.assertIs(validate(payload), True)
                self.assertEqual(payload, snapshot)

    def test_complete_if_and_only_if_success(self):
        for reason in REASONS:
            payload = report(reason)
            for changed in (not payload["complete_hypothesis"], 1, 0, None, "true"):
                with self.subTest(reason=reason, changed=changed), self.assertRaises(ValueError):
                    validate(payload | {"complete_hypothesis": changed})

    def test_never_award_credit_or_trust(self):
        for reason in REASONS:
            for key in ("verified_trades", "official_credit", "live_authority", "trusted"):
                impostor = False if key in ("verified_trades", "official_credit") else 0
                for value in (True, 1, -1, 0.0, impostor, "0", None):
                    with self.subTest(reason=reason, key=key, value=value), self.assertRaises(ValueError):
                        validate(report(reason) | {key: value})

    def test_missing_and_extra_keys(self):
        for reason in REASONS:
            payload = report(reason)
            for key in payload:
                with self.assertRaises(ValueError):
                    validate({k: v for k, v in payload.items() if k != key})
            for key in ("gone", "n", "approved", "accepted_pairs", "order", "progress"):
                with self.assertRaises(ValueError):
                    validate(payload | {key: 0})

    def test_unknown_modes_or_reasons(self):
        for key, value in (("mode", "retained"), ("mode", True), ("mode", "synthetic-only "),
                           ("reason", "complete"), ("reason", []), ("reason", "trusted"),
                           ("reason", None)):
            with self.assertRaises(ValueError):
                validate(report("selection") | {key: value})

    def test_reject_non_plain_types(self):
        class CustomDict(dict):
            pass
        class CustomString(str):
            pass
        payload = report("synthetic_complete")
        for bad in (None, [], 1, "yes", CustomDict(payload),
                    {CustomString(k): v for k, v in payload.items()},
                    payload | {"reason": CustomString("synthetic_complete")}):
            with self.assertRaises(ValueError):
                validate(bad)

    def test_four_frozen_requirements_are_described(self):
        needs = json.loads((HERE / "Needs.json").read_bytes())
        self.assertEqual([r["check"] for r in needs["requirements"]], [1, 2, 3, 4])
        for row in needs["requirements"]:
            self.assertTrue(row["fields"] and row["required"] and row["limit"])
        self.assertIn("zero", needs["boundary"])


if __name__ == "__main__":
    unittest.main()
