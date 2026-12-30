"""Offline checks for fee-aware scanner diagnostics and their public projection."""
from dataclasses import replace
from decimal import localcontext
from fractions import Fraction
from math import ceil
import json
import unittest

from agents.proof import route_risk
from core.models import Candidate, Plan
from data.cost_preview import cost_preview, project_cost


NOW = 1_800_000_000
PLAN = Plan(.42, .1, .0031)
TOKEN = Candidate(
    "token", "EX", .001, NOW, pair="pool", quote_at=NOW-2, exit_quote_at=NOW-1,
    quote_full=True, quote_status="verified", quote_pool="pool", quote_mint_in_scope="token",
    entry_quote_raw=420_000, tokens_quote_raw=999_999, return_quote_raw=405_200, impact_pct=.7,
)


def row(c=TOKEN, p=PLAN):
    return {"source": c.source, "reference_only": False, "quote_coverage": True,
            "amount": p.amount, **cost_preview(c, p, NOW)}


class CostPreviewTests(unittest.TestCase):
    def test_two_fees_once_and_no_second_swap_haircut(self):
        self.assertEqual(route_risk(TOKEN, PLAN, NOW), "")
        d = project_cost(row())["cost_preview"]
        self.assertEqual(d, {
            "loss_pct": 5., "recovery_pct": 100 * 21_000 / 405_200,
            "fees_usd": .0062, "net_usd": .399, "rent_included": False, "usdc_price": None,
        })
        self.assertEqual(project_cost(row(p=replace(PLAN, fee_pct=.8, slippage_pct=.9))),
                         {"cost_preview": d})
        failed = replace(TOKEN, return_quote_raw=405_199)
        self.assertIn("5%", route_risk(failed, PLAN, NOW))
        self.assertGreater(project_cost(row(failed))["cost_preview"]["loss_pct"], 5)

    def test_exact_whole_unit_recovery_for_both_rate_directions(self):
        for raw in (420_000, 620_000, 820_000):
            for fee in (0, 3008, 3100):
                for rate in (None, .995, .9998, 1., 1.0000000000000002, 1.005):
                    fx = Fraction(str(1 if rate is None else rate))
                    debit = raw * max(1, fx)
                    target = ceil((debit + 2 * fee) / min(1, fx))
                    plan = Plan(raw / 1_000_000, .1, fee / 1_000_000)
                    for returned in (target-1, target, target+1):
                        with self.subTest(raw=raw, fee=fee, rate=rate, returned=returned):
                            c = replace(TOKEN, entry_quote_raw=raw, return_quote_raw=returned,
                                        quote_usdc_price=rate)
                            with localcontext(prec=6):
                                saved = json.loads(json.dumps(row(c, plan), allow_nan=False))
                                d = project_cost(saved)["cost_preview"]
                            net = returned * min(1, fx) - 2 * fee
                            self.assertAlmostEqual(d["net_usd"], float(net / 1_000_000), places=14)
                            self.assertAlmostEqual(d["loss_pct"], float(100 * (debit-net) / debit))
                            self.assertEqual(d["recovery_pct"], 100 * max(0, target-returned) / returned)
                            self.assertEqual(d["usdc_price"], rate)

    def test_negative_net_and_surplus(self):
        d = project_cost(row(replace(TOKEN, return_quote_raw=1)))["cost_preview"]
        self.assertLess(d["net_usd"], 0)
        self.assertGreater(d["loss_pct"], 100)
        self.assertEqual(d["recovery_pct"], 100 * (426_200 - 1))
        d = project_cost(row(replace(TOKEN, return_quote_raw=430_000)))["cost_preview"]
        self.assertLess(d["loss_pct"], 0)
        self.assertEqual(d["recovery_pct"], 0)

    def test_missing_stale_partial_and_invalid_inputs_do_not_generate_preview(self):
        for change in (dict(source="mock"), dict(quote_at=NOW-61), dict(exit_quote_at=NOW+1),
                       dict(quote_full=False), dict(quote_status="pending"), dict(quote_pool="else"),
                       dict(quote_mint_in_scope="other"), dict(entry_quote_raw=420_001),
                       dict(tokens_quote_raw=0), dict(return_quote_raw=True),
                       dict(quote_usdc_price=.994999), dict(quote_usdc_price=1.005001),
                       dict(quote_usdc_price=float("nan")), dict(impact_pct=None)):
            with self.subTest(change=change):
                self.assertEqual(cost_preview(replace(TOKEN, **change), PLAN, NOW), {})
        for fee in (True, None, -.001, .1001, float("nan"), float("inf"), ".0031"):
            self.assertEqual(cost_preview(TOKEN, replace(PLAN, gas_usd=fee), NOW), {})
        self.assertEqual(cost_preview(TOKEN, PLAN, None), {})

    def test_project_rejects_wrong_scope_and_malformed_or_inconsistent_fields(self):
        original = row()
        saved = original["cost_preview"]
        for change in (dict(source="mock"), dict(reference_only=True), dict(reference_only=0),
                       dict(quote_coverage=1), dict(amount=.41), dict(amount=True),
                       dict(cost_preview=None), dict(cost_preview=[saved])):
            self.assertEqual(project_cost({**original, **change}), {})
        for k in saved:
            with self.subTest(key=k):
                self.assertEqual(project_cost({**original, "cost_preview":
                    {key: value for key, value in saved.items() if key != k}}), {})
                for value in ({"nested": 1}, [], "bad", float("nan"), True):
                    self.assertEqual(project_cost({**original, "cost_preview": {**saved, k: value}}), {})
        for change in (dict(unexpected=1), dict(entry_raw=420_001), dict(return_raw=405_201),
                       dict(gas_usd=.0032), dict(usdc_price=.995), dict(rent_included=0),
                       dict(net_usd=.42), dict(loss_pct=0), dict(recovery_pct=1), dict(fees_usd=0)):
            self.assertEqual(project_cost({**original, "cost_preview": {**saved, **change}}), {})
