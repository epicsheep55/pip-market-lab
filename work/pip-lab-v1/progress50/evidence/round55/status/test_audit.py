"""Synthetic tests only. No observations or projections."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


classify = run_path(str(Path(__file__).resolve().with_name("audit.py")))["classify"]


def veto(**changes):
    item = dict(at=200, migration_at=170, dex=True, confirmed=True, source=True,
                same_mint=True, same_pool=True, covered=True, migration=True, rug=True,
                macro=False, veto=True, quote=False, route_also=False, exit_skipped=False,
                quote_reason="safety", macro_reason="route_safety", inferred="route_safety",
                base="SOL", impact_kind="none", band="unknown", side="unknown")
    return dict(item, **changes)


def quoted(**updates):
    row = veto(quote=True, quote_reason="verified", macro_reason="cost", inferred="cost")
    return dict(row, **updates)


def approved(**updates):
    row = quoted(macro=True, veto=False, macro_reason="approved", inferred="approved")
    return dict(row, **updates)


class StatusTests(unittest.TestCase):
    def test_first_is_first_even_when_unknown_or_switched(self):
        for switch in (True, False):
            for stamp in (None, 201, 109, 170):
                result = classify(None, veto(migration_at=stamp), [], switch)
                self.assertEqual(result, dict(kind="first", unknown=stamp != 170,
                                              usable=False, approved=False))

    def test_earlier_verified_veto_then_neutral_refresh(self):
        args = (veto(), veto(at=210, migration_at=190), ["migration_at"], False)
        original = deepcopy(args)
        self.assertEqual(classify(*args), dict(kind="refresh", unknown=False, usable=False, approved=False))
        self.assertEqual(args, original)

    def test_exact_freshness_boundary(self):
        current = veto(at=270, migration_at=180)
        self.assertEqual(classify(veto(), current, ["migration_at"], False)["kind"], "refresh")
        stale = dict(current, at=270.001)
        self.assertEqual(classify(veto(), stale, ["migration_at"], False)["kind"], "unverified")

    def test_unknown_beats_switch_and_change(self):
        for row in (veto(migration_at=None), veto(migration_at=201), veto(source=False),
                    veto(migration_at=100), veto(quote_reason="timeout")):
            for delta in ([], ["migration_at"], ["migration_at","source"]):
                for switch in (True, False):
                    self.assertEqual(classify(veto(), row, delta, switch)["kind"], "unverified")

    def test_unknown_or_stale_keeps_original_price_flag(self):
        row = quoted(migration_at=None)
        self.assertEqual(classify(veto(), row, ["quote"], False),
                         dict(kind="unverified", unknown=True, usable=True, approved=False))
        result = classify(veto(), approved(migration_at=109), ["freshness"], False)
        self.assertTrue(result["unknown"] and result["usable"])
        self.assertFalse(result["approved"])

    def test_uncertain_evidence_does_not_erase_prior_approval_flag(self):
        row = approved(inferred="bound_conversion")
        self.assertEqual(classify(veto(), row, ["macro","inferred"], True),
                         dict(kind="unverified", unknown=True, usable=True, approved=True))

    def test_bad_prior_never_neutral(self):
        for previous in (veto(migration_at=None), veto(migration_at=80),
                         veto(migration_at=205), veto(confirmed=False), veto(quote_reason="unavailable")):
            self.assertEqual(classify(previous, veto(at=240,migration_at=225),
                                      ["migration_at"], False)["kind"], "material")

    def test_usable_or_approved_cannot_refresh(self):
        for make in (quoted, approved):
            result = classify(make(), make(at=220,migration_at=210), ["migration_at"], False)
            self.assertEqual(result["kind"], "material")
            self.assertTrue(result["usable"])
            self.assertIs(result["approved"], make is approved)
            self.assertEqual(classify(make(), veto(at=220,migration_at=210),
                                      ["migration_at"], False)["kind"], "material")

    def test_strictly_later_only(self):
        for stamp in (160, 170, 170.0):
            self.assertEqual(classify(veto(), veto(at=210,migration_at=stamp),
                                      ["migration_at"], False)["kind"], "material")

    def test_unchanged_can_still_have_a_gap(self):
        self.assertEqual(classify(veto(cycle=1), veto(at=220, cycle=5), [], False)["kind"], "unchanged")
        self.assertEqual(classify(approved(), approved(at=201), [], False),
                         dict(kind="unchanged", unknown=False, usable=True, approved=True))

    def test_size_switch_is_material(self):
        for delta in ([], ["migration_at"]):
            self.assertEqual(classify(veto(), veto(migration_at=180), delta, True)["kind"], "material")

    def test_any_additional_change_is_material(self):
        for change in (["migration_at","fee"], ["fee","migration_at"], ["freshness"], ["veto"]):
            self.assertEqual(classify(veto(), veto(migration_at=180), change, False)["kind"], "material")

    def test_reject_malformed_fields(self):
        for row, delta, switch in ((veto(), [], 0), (veto(), "migration_at", False),
                                   (veto(migration_at=True), [], False), (veto(rug=1), [], False)):
            with self.assertRaises(ValueError):
                classify(veto(), row, delta, switch)


if __name__ == "__main__":
    unittest.main()
