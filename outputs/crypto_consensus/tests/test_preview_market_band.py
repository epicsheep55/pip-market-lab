"""Verify anonymous public price checks against the wallet's independent bands."""
from dataclasses import replace
import time
import unittest
from unittest.mock import patch

from agents.proof import route_risk
from core.evidence_status import describe
from core.outcomes import _quote
from core.pipeline import Pipeline
from core.voting_engine import VotingEngine
from data import entry_quotes
from live.admission import Blocked, Intent, validate_route_price
from tests import test_route_preview as fixtures


def sale_amount(minimum):
    # The real 75-bp instruction uses an integer ceiling for the minimum.
    raw = minimum * 10_000 // 9925
    assert (raw * 9925 + 9999) // 10_000 == minimum
    return raw


class MarketBand(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.Preview.asyncSetUp
    reply = fixtures.Preview.reply
    quote = fixtures.Preview.quote
    refused = fixtures.Preview.refused

    async def test_one_unit_on_each_side_of_exit_price_floor(self):
        # Minimum buy output is 162.77 tokens. At $0.005 per token, 97%
        # of $0.81385 is 789434.5 millionths of a USDC at parity.
        self.out = sale_amount(789_435)
        good = await self.quote()
        self.assertTrue(good.quote_full, good.quote_status)
        self.assertFalse(route_risk(good, self.plan, time.time()))
        self.assertEqual(good.return_quote_raw, 789_435)
        self.out = sale_amount(789_434)
        bad = await self.quote(good)
        self.refused(bad)
        self.assertIn("exit preview outside the 3%", bad.quote_status)
        self.assertEqual(len(self.requests), 4)
        report = describe(bad, self.plan, time.time())
        self.assertEqual(_quote(report, {"quote_status": bad.quote_status}), "preview_exit_price")
        decision, _ = await VotingEngine().evaluate(bad, self.book, time.time())
        self.assertFalse(decision.approved)
        self.assertIn("MACRO_CHIEF", decision.vetoes)

    async def test_entry_minimum_and_quoted_upper_bound_each_stop_return_request(self):
        for price in (.0048, .00516):
            self.requests.clear()
            c = await self.quote(replace(self.market, price=price))
            self.refused(c)
            self.assertEqual(len(self.requests), 1)
            self.assertIn("entry preview outside the 3%", c.quote_status)
            self.assertEqual(_quote(describe(c, self.plan, time.time()),
                                    {"quote_status": c.quote_status}), "preview_entry_price")

    async def test_exit_upper_uses_quoted_not_just_minimum(self):
        # 1.03 * $0.81385 is 838265.5 millionths.
        self.out = 838_265
        self.assertTrue((await self.quote()).quote_full)
        self.out += 1
        c = await self.quote()
        self.refused(c)
        self.assertIn("exit preview outside the 3%", c.quote_status)
        self.assertEqual(len(self.requests), 4)

    async def test_private_rate_used_locally_and_never_added_to_query_or_header(self):
        self.out = sale_amount(789_434)
        for rate in (1., 1.005, .995):
            self.requests.clear()
            result = await Pipeline._routes(None, self.client, self.market,
                                             self.book | {"usdc_price": rate, "wallet": "private-fixture"})
            self.assertEqual(result.quote_full, rate == 1.005, result.quote_status)
            self.assertEqual(len(self.requests), 2)
            for r in self.requests:
                self.assertFalse(set(r.url.params) & {"price", "usdc", "usdc_price", "wallet"})
                self.assertNotIn("private-fixture", str(r.url) + repr(r.headers))
                self.assertNotIn("1.005", str(r.url) + repr(r.headers))

    async def test_unknown_or_forged_unit_or_rate_never_yields_verified_result(self):
        for bad in (True, -1, 19, 6., None, "6"):
            self.refused(await self.quote(replace(self.market, mint_decimals=bad)))
        for rate in (True, 0, .99499, 1.005001, float("nan"), float("inf"), None, "1"):
            self.refused(await entry_quotes.enrich_quotes(self.client, self.market, self.plan,
                                                          preview=True, usdc=rate))
        self.assertFalse(self.requests)
        # A valid but incompatible scale must not be silently replaced by six.
        self.refused(await self.quote(replace(self.market, mint_decimals=9)))
        self.assertEqual(len(self.requests), 1)

    async def test_verified_non_six_scale_and_both_sides_share_wallet_math(self):
        with patch("live.admission.validate_route_price", wraps=validate_route_price) as validated:
            ok = await self.quote(replace(self.market, mint_decimals=9, price=5.0))
        self.assertTrue(ok.quote_full, ok.quote_status)
        self.assertEqual(validated.call_count, 2)
        for call, side in zip(validated.call_args_list, ("BUY", "SELL"), strict=True):
            self.assertEqual(call.args[0].action, side)
            self.assertEqual(call.args[1], 9)
            self.assertEqual(call.kwargs["usdc"], 1.)
            self.assertEqual(call.kwargs["checking_exit"], side == "SELL")

    async def test_same_size_different_settlement_rate_cannot_reuse_good_legs(self):
        self.out = sale_amount(789_434)
        self.book["usdc_price"] = 1.005
        good = await self.quote()
        self.assertEqual(good.quote_usdc_price, 1.005)
        self.assertTrue(good.quote_full)
        self.assertIs(entry_quotes.check_preview_rate(good, 1.005), good)
        for rate in (1., .995, None, True, "1.005"):
            stale = entry_quotes.check_preview_rate(good, rate)
            self.assertIsNone(stale.quote_usdc_price)
            self.assertIn("USDC price changed", stale.quote_status)
            self.refused(stale)
            decision, _ = await VotingEngine().evaluate(stale, self.book, time.time())
            self.assertFalse(decision.approved)
        self.assertEqual(len(self.requests), 2)

    async def test_two_previously_approved_price_pairs_cannot_clear_sale_band(self):
        # Anonymous recorded quantities only. No transaction, address or provider payload.
        for spot, qty, minimum in ((.001621, 512111776, 794252), (.001609, 512833873, 794730)):
            sale = Intent("sample", "sample", "SELL", qty, spot, 6)
            # Even maximum tolerated USDC/USD and minimum assumed quoted output
            # fail the wallet's lower bound for a six-decimal mint.
            with self.assertRaisesRegex(Blocked, "3%"):
                validate_route_price(sale, 6, minimum, minimum, spot, usdc=1.005, checking_exit=True)
