"""Synthetic rate and fee checks on a single pair of public quote amounts."""
from dataclasses import replace
from decimal import Decimal, localcontext
from fractions import Fraction
from math import ceil
import unittest

from agents.proof import quote_problem, route_risk
from core.models import Plan
from core.voting_engine import VotingEngine
from data.mock import strong
from tests.test_balance_votes import _funded


NOW = 1_800_000_000
PLAN = Plan(.42, .1, .0031)
TOKEN = strong(NOW, source="live", ticket=.42, liquidity_usd=40_000, return_quote_raw=405_200)
EXPENSIVE = "Entry and immediate exit could cost over 5% before rent"


class QuoteUnits(unittest.IsolatedAsyncioTestCase):
    def test_unpriced_generic_and_par_keep_same_exact_boundary(self):
        for rate in (None, 1, 1.):
            c = replace(TOKEN, quote_usdc_price=rate)
            self.assertEqual(route_risk(c, PLAN, NOW), "")
            self.assertEqual(route_risk(replace(c, return_quote_raw=405_199), PLAN, NOW), EXPENSIVE)

    def test_reject_malformed_rate_instead_of_substituting_par(self):
        for rate in (False, True, 0, -1, .994999, 1.005001, float("nan"), float("inf"),
                     float("-inf"), "1", Decimal("1"), [], {}):
            with self.subTest(rate=rate):
                c = replace(TOKEN, quote_usdc_price=rate, return_quote_raw=420_000)
                self.assertIn("USDC", quote_problem(c, PLAN, NOW))
                self.assertIn("USDC", route_risk(c, PLAN, NOW))

    def test_conservative_conversion_to_one_micro_unit(self):
        # The independent integer calculation does not reuse the preview's decimals.
        for raw in (420_000, 620_000, 820_000):
            for gas in (0, 3008, 3100):
                p = Plan(raw / 1_000_000, .1, gas / 1_000_000)
                for rate in (.995, .9998, .9999999999999999, 1., 1.0000000000000002, 1.005):
                    with self.subTest(raw=raw, gas=gas, rate=rate):
                        c = replace(TOKEN, entry_quote_raw=raw, quote_usdc_price=rate)
                        fx = Fraction(str(rate))
                        owed = raw * Fraction(95, 100) * max(1, fx) + 2 * gas
                        required = ceil(owed / min(1, fx))
                        self.assertGreaterEqual(required, raw * 95 // 100 + 2 * gas)
                        with localcontext(prec=8):
                            self.assertEqual(route_risk(replace(c, return_quote_raw=required), p, NOW), "")
                            self.assertEqual(route_risk(replace(c, return_quote_raw=required-1), p, NOW),
                                             EXPENSIVE)

    def test_existing_failures_cannot_be_overridden(self):
        c = replace(TOKEN, quote_usdc_price=.9998, return_quote_raw=420_000)
        for change, reason in (({"quote_at": NOW-61}, "expired"),
                               ({"quote_pool": "different"}, "pool"),
                               ({"impact_pct": 1.0001}, "Impact"),
                               ({"entry_quote_raw": 420_001}, "size")):
            self.assertIn(reason, route_risk(replace(c, **change), PLAN, NOW))

    async def test_risk_gate_and_both_cost_voters_reject_underfunded_return(self):
        engine = VotingEngine()
        book = _funded("8.27", sol_price=61.29, usdc_price=.9998)
        # At par, 0.405200 less $0.006200 clears 95% of $0.42 exactly.
        # At 0.9998 the proceeds are worth only $0.39891896 after fees.
        for amount, accepted in ((405_200, False), (405_281, False), (405_282, True)):
            c = replace(TOKEN, quote_usdc_price=.9998, return_quote_raw=amount)
            decision, plan = await engine.evaluate(c, book, NOW)
            self.assertEqual((plan.amount, plan.gas_usd), (.42, .0031))
            self.assertFalse(decision.faults)
            self.assertEqual(decision.approved, accepted)
            self.assertEqual(decision.vetoes, () if accepted else ("MACRO_CHIEF",))
            if not accepted:
                self.assertEqual({v["agent"] for v in decision.votes if v["reason"] == EXPENSIVE},
                                 {"MACRO_CHIEF", "SNIPER_EXEC", "EXIT_MANAGER"})
