"""Offline guard regressions for static wallet route feedback. No services or wallet files."""
import unittest
from unittest.mock import patch

from live import exchange
from live.admission import Blocked
from live.tokens import USDC, TOKEN_2022
from tests import test_exchange as fixture


class RouteNotices(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.ExchangeTests.setUp
    checked = fixture.ExchangeTests.checked
    orders = fixture.ExchangeTests.orders

    async def denied(self, leg, change, notice):
        before = len(self.requests)
        if leg == "Buy":
            self.orders(forward=fixture.reply(fixture.build() | change))
        else:
            reverse = fixture.build(fixture.MIN_OUT, fixture.START * 988 // 1000, True)
            self.orders(reverse=fixture.reply(reverse | change))
        with self.assertRaises(Blocked) as err:
            await self.checked()
        prefix = "Buy route blocked. " if leg == "Buy" else "Buy blocked. Exit quote failed. "
        self.assertEqual(str(err.exception), prefix + notice)
        self.assertEqual(len(self.requests)-before, 1 if leg == "Buy" else 2)
        self.preflight.assert_not_awaited()

    async def test_impact_limit_directions_and_signs(self):
        for leg in ("Buy","Sell"):
            for impact in ("0.010001", "-0.015", "0.0100000000000000000000000000000001"):
                with self.subTest(leg=leg,impact=impact):
                    await self.denied(leg, {"priceImpactPct":impact}, "Estimated impact above 1%.")

    async def test_exact_limit_remains_allowed(self):
        for impact in ("0.01","-0.0100","0","0.0099999999999999999999999999999999"):
            self.orders(forward=fixture.reply(fixture.build() | {"priceImpactPct":impact}))
            await self.checked()
        self.assertEqual(self.preflight.await_count,4)
        self.assertEqual(len(self.requests),8)

    async def test_invalid_price_is_not_excess(self):
        for malformed in (".09", "0.1e1", 0.9, None, False, [], "nan", "9"*500, "0.025\n", "a string"):
            await self.denied("Buy", {"priceImpactPct":malformed}, "Invalid price impact estimate.")

    async def test_amount_and_minimum_before_impact(self):
        for leg in ("Buy","Sell"):
            await self.denied(leg, {"otherAmountThreshold":"1","priceImpactPct":"0.8"},
                              "The minimum output did not match the slippage limit.")
            await self.denied(leg, {"slippageBps":76}, "The quote did not match the requested order.")
            await self.denied(leg, {"inAmount":"1"}, "The quote did not match the requested order.")

    async def test_unknown_fields_and_unexpected_instructions(self):
        for leg in ("Buy","Sell"):
            await self.denied(leg, {"unknown":"data"}, "Unsupported or inconsistent route.")
            await self.denied(leg, {"otherInstructions":["ignored"]}, "Unexpected extra instructions.")

    async def test_token_2022_still_rejects_shared_route(self):
        self.orders()
        with self.assertRaises(Blocked) as err:
            await exchange.route_for(self.client, fixture.OWNER, USDC, fixture.JUP, fixture.START,
                                     token_program=TOKEN_2022)
        self.assertEqual(str(err.exception),"Buy route blocked. Unsupported shared Token-2022 route.")
        self.assertEqual(len(self.requests),1)
        self.preflight.assert_not_awaited()

    async def test_never_echo_external_text(self):
        for reason in ("remote quote text ignored", "X"*5000, None, 42, ["ignored"], {"message":"data"}):
            with patch.object(exchange,"parse_build",side_effect=ValueError(reason)):
                await self.denied("Buy", {}, "Unsupported or inconsistent route.")
        decoder = exchange.parse_build
        for args in ((), ("Invalid slippage threshold", "additional text")):
            def refuse_sell(payload, owner, src, *rest, **kwargs):
                if src != USDC:
                    raise ValueError(*args)
                return decoder(payload, owner, src, *rest, **kwargs)
            with patch.object(exchange,"parse_build",side_effect=refuse_sell):
                await self.denied("Sell", {}, "Unsupported or inconsistent route.")

    async def test_transport_error_is_still_distinct(self):
        self.orders(forward=fixture.reply({}, status=429))
        with self.assertRaisesRegex(Blocked,"Market provider refused this request"):
            await self.checked()
        self.assertEqual(len(self.requests),1)
        self.preflight.assert_not_awaited()

    def test_message_length_and_characters(self):
        for key in tuple(exchange._BUILD_REASONS)+("Invalid or excessive price impact","unknown"):
            for src in (USDC,fixture.JUP):
                phrase=exchange._route_notice(src,ValueError(key),{})
                self.assertLessEqual(len(phrase),95)
                self.assertTrue(phrase.isascii() and phrase.isprintable())
                self.assertNotIn(src,phrase)
                self.assertNotIn(fixture.OWNER,phrase)
