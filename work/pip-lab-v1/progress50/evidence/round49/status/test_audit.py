"""Anonymous synthetic flags only. No observation files or external readers."""
from copy import deepcopy
from itertools import product
from pathlib import Path
from runpy import run_path
import unittest


mod = run_path(str(Path(__file__).resolve().with_name("audit.py")))
validate, flags = mod["validate"], mod["flags"]


def safety(**changes):
    sample = dict(dex=True, confirmed=True, source=True, same_mint=True, same_pool=True,
                  covered=True, migration=True, rug=True, macro=False, veto=True, quote=False,
                  route_also=False, exit_skipped=False, quote_reason="safety", macro_reason="route_safety",
                  inferred="route_safety", base="SOL", impact_kind="none", band="unknown", side="unknown")
    return dict(sample, **changes)


def priced(**changes):
    return dict(safety(quote=True, quote_reason="verified", macro_reason="cost", inferred="cost"), **changes)


class StatusTests(unittest.TestCase):
    def test_known_safety_veto(self):
        row = safety()
        before = deepcopy(row)
        self.assertIsNone(validate(row))
        self.assertEqual(flags(row, "fresh"), dict(verified=True, approved=False, usable=False, unknown=False))
        self.assertEqual(before, row)

    def test_price_can_still_be_vetoed(self):
        for base in ("USDC", "SOL"):
            result = flags(priced(base=base), "fresh")
            self.assertEqual(result, dict(verified=True, approved=False, usable=True, unknown=False))
            self.assertTrue(all(type(v) is bool for v in result.values()))

    def test_known_later_rejection_keeps_unknown_side(self):
        row = safety(quote_reason="verified", macro_reason="route_impact", inferred="route_impact")
        self.assertFalse(flags(row, "fresh")["unknown"])
        self.assertFalse(flags(row, "fresh")["usable"])
        self.assertTrue(flags(dict(row, inferred="route_other"), "fresh")["unknown"])
        self.assertTrue(flags(safety(quote_reason="verified"), "fresh")["unknown"])

    def test_unknown_age_is_separate_from_stale(self):
        self.assertEqual(flags(safety(), "stale"), dict(verified=False, approved=False, usable=False, unknown=False))
        self.assertEqual(flags(safety(), "unknown"), dict(verified=False, approved=False, usable=False, unknown=True))
        for age in ("fresh ", "expired", True, None, []):
            with self.subTest(age=age), self.assertRaises(ValueError):
                flags(safety(), age)

    def test_market_proof_missing(self):
        for key in mod["MARKET"]:
            r = flags(safety(**{key:False}), "fresh")
            self.assertFalse(r["verified"])
            self.assertTrue(r["unknown"])
        self.assertTrue(flags(safety(base="other"), "fresh")["unknown"])

    def test_all_vote_and_veto_combinations(self):
        for migration, rug, macro, veto in product((False,True),repeat=4):
            reason = "approved" if macro else "cost"
            row = priced(migration=migration, rug=rug, macro=macro, veto=veto,
                         macro_reason=reason, inferred=reason)
            if veto == (rug and macro):
                with self.assertRaises(ValueError):
                    flags(row, "fresh")
            else:
                self.assertIs(flags(row,"fresh")["approved"], migration and rug and macro)
                self.assertFalse(flags(row,"stale")["approved"])

    def test_veto_reason_consistency(self):
        for row in (safety(macro_reason="approved"), priced(macro=True,veto=False)):
            with self.assertRaises(ValueError):
                validate(row)

    def test_missing_and_malformed_fields(self):
        for key in safety():
            row = safety()
            del row[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(row)
            for value in (0,1,None,[],{}, "unlisted"):
                with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                    flags(safety(**{key:value}), "fresh")

    def test_closed_reason_domains(self):
        for key, value in (("macro_reason","bound_conversion"), ("inferred","portfolio"),
                           ("quote_reason","route_impact"), ("base","sol"), ("side","sell")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(safety(**{key:value}))

    def test_impact_band_conditions(self):
        for kind, band in product(mod["LABELS"]["impact_kind"], mod["LABELS"]["band"]):
            row = safety(quote_reason="impact", macro_reason="route_impact", inferred="route_impact",
                         impact_kind=kind, band=band, side="buy")
            ok = ((kind=="above" and band in ("1to2","2to5","5to10","gt10"))
                  or (kind=="boundary" and band=="le1")
                  or (kind not in ("above","boundary") and band=="unknown"))
            if not ok:
                with self.assertRaises(ValueError):
                    validate(row)
            else:
                self.assertIs(flags(row,"fresh")["unknown"], kind not in ("above","boundary"))

    def test_explicit_impact_missing_side_isolated(self):
        row = safety(quote_reason="impact", macro_reason="route_impact", inferred="route_impact",
                     impact_kind="above", band="2to5")
        self.assertTrue(flags(row,"fresh")["unknown"])
        for side in ("buy","sale"):
            self.assertFalse(flags(dict(row, side=side),"fresh")["unknown"])

    def test_contradictory_price_flags(self):
        for change in (dict(dex=False),dict(base="other"),dict(quote_reason="no_quote"),
                       dict(impact_kind="missing"),dict(impact_kind="above",band="1to2"),
                       dict(side="buy"),dict(side="sale"),dict(route_also=True),dict(exit_skipped=True),
                       dict(inferred="route_impact"),dict(macro_reason="route_impact")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(priced(**change))

    def test_missing_or_unreconciled_reasons_isolated(self):
        for reason in mod["UNRESOLVED"]:
            self.assertTrue(flags(safety(quote_reason=reason),"fresh")["unknown"])
            self.assertTrue(flags(safety(macro_reason="route_"+reason, inferred="route_"+reason),
                                  "fresh")["unknown"])
        for change in (dict(inferred="bound_conversion"),dict(inferred="market"),
                       dict(macro_reason="no_fee",inferred="no_fee"),
                       dict(macro_reason="macro_missing",inferred="macro_missing")):
            self.assertTrue(flags(safety(**change),"fresh")["unknown"])

    def test_provider_failures_in_each_reason_field(self):
        for reason in ("timeout", "http", "expired", "deferred", "throttled", "cooldown",
                       "availability", "missing", "no_quote", "unavailable"):
            routed = "route_" + reason
            for change in (dict(quote_reason=reason), dict(macro_reason=routed),
                           dict(inferred=routed), dict(macro_reason=routed, inferred=routed)):
                with self.subTest(reason=reason, change=change):
                    self.assertEqual(flags(safety(**change), "fresh"), dict(
                        verified=True, approved=False, usable=False, unknown=True))

    def test_provider_failure_never_masks_known_market_or_safety(self):
        safety_row = safety()
        before = flags(safety_row, "fresh")
        failed = flags(dict(safety_row, quote_reason="timeout"), "fresh")
        self.assertEqual(failed, dict(before, unknown=True))
        self.assertFalse(before["unknown"])
        self.assertEqual(flags(safety_row, "fresh"), before)


if __name__ == "__main__":
    unittest.main()
