"""Offline walk-throughs of the distinctions in the wallet log."""
import asyncio
import time
import unittest
from dataclasses import replace
from unittest.mock import AsyncMock, patch

import httpx

from core.storage import read
from live import session
from live.admission import Blocked, validate_route_price
from live.preflight import PreflightError
from live.rpc import RpcError
from tests import test_exchange as ex
from tests.test_preflight import FakeRPC
from tests.test_session import Sandbox, SENSITIVE


class RouteContext(unittest.IsolatedAsyncioTestCase):
    setUp = ex.ExchangeTests.setUp
    checked = ex.ExchangeTests.checked
    orders = ex.ExchangeTests.orders

    async def test_exit_quote_for_buy_does_not_imply_sale(self):
        self.assertFalse(self.balances["tokens"])
        reverse = ex.build(ex.MIN_OUT, ex.START * 988 // 1000, True)
        self.orders(reverse=ex.reply(reverse | {"priceImpactPct": "-0.0123"}))
        with self.assertRaisesRegex(Blocked, "Buy blocked. Exit quote failed. Estimated impact above 1%"):
            await self.checked()
        self.assertEqual(len(self.requests), 2)
        self.preflight.assert_not_awaited()

    async def test_actual_exit_still_identified_as_sell(self):
        self.responses = [ex.reply(ex.build(ex.END, ex.START, True) | {"priceImpactPct": "0.012"})]
        with self.assertRaisesRegex(Blocked, "Sell route blocked. Estimated impact above 1%"):
            await self.checked(replace(ex.BUY, action="HARD_STOP", raw=ex.END, decimals=6))
        self.assertEqual(len(self.requests), 1)
        self.preflight.assert_not_awaited()

    async def test_exit_provider_failure_has_buy_context_and_no_payload(self):
        for failure in (ex.reply({"message": SENSITIVE}, status=429),
                        ex.reply({}, ago=60), httpx.ReadTimeout(SENSITIVE)):
            self.orders(reverse=failure)
            with self.assertRaisesRegex(Blocked, "Buy blocked.*exit quote") as caught:
                await self.checked()
            self.assertNotIn(SENSITIVE, str(caught.exception))
        self.assertEqual(len(self.requests), 6)
        self.preflight.assert_not_awaited()

    async def test_reverse_band_failure_has_a_separate_label(self):
        self.orders(reverse=ex.reply(ex.build(ex.MIN_OUT, 482_737, True)))
        with self.assertRaisesRegex(Blocked, "Buy blocked. Exit quote outside the 3%"):
            await self.checked()
        self.preflight.assert_not_awaited()

    def test_explanation_has_no_effect_on_boundary_math(self):
        for action, reverse, subject in (("BUY", False, "Buy quote"),
                                         ("SELL", True, "Buy blocked. Exit quote"),
                                         ("HARD_STOP", False, "Sell quote")):
            order = replace(ex.BUY, action=action, price=1., raw=1_000_000)
            validate_route_price(order, 6, 970_000, 1_030_000, 1., checking_exit=reverse)
            for low, high in ((969_999, 1_030_000), (970_000, 1_030_001)):
                with self.assertRaisesRegex(Blocked, subject + " outside the 3%"):
                    validate_route_price(order, 6, low, high, 1., checking_exit=reverse)


class NoticeSafety(unittest.IsolatedAsyncioTestCase):
    async def test_unsigned_preparation_keeps_only_known_categories(self):
        for error, expected in (
                (RpcError("RPC minimum slot not ready"), "behind"),
                (RpcError("RPC rate limited"), "limited requests"),
                (RpcError("RPC read timed out"), "timed out"),
                (TimeoutError(SENSITIVE), "timed out"),
                (RpcError(SENSITIVE), "Solana"),
                (ValueError(SENSITIVE), "unsigned swap")):
            rpc = FakeRPC()
            rpc.call = AsyncMock(side_effect=error)
            with self.assertRaises(PreflightError) as caught:
                await rpc.prepare()
            rpc.call.assert_awaited_once()
            self.assertNotIn(SENSITIVE, str(caught.exception))
            notice = session._pause_notice(caught.exception, "entry", pending=False)
            self.assertIn(expected, notice)
            self.assertTrue(notice.startswith("Buy skipped."))
            self.assertNotIn(SENSITIVE, notice)

    def test_pending_and_submission_warnings_have_priority(self):
        for kind in (PreflightError, TimeoutError, RpcError, ValueError):
            error = kind("Transaction simulation failed")
            for stage in ("refresh", "selection", "entry", "exit", "submit"):
                msg = session._pause_notice(error, stage, pending=True)
                self.assertIn("original transaction", msg)
                self.assertIn("locked", msg)
                self.assertNotIn("skipped", msg)
            msg = session._pause_notice(error, "submit", pending=False)
            self.assertIn("Verify transaction status", msg)
            self.assertNotIn("skipped", msg)

    def test_no_provider_text_from_unexpected_errors(self):
        for error in (RpcError(SENSITIVE), RpcError("RPC rate limited", SENSITIVE),
                      RpcError({"body": SENSITIVE}), PreflightError([SENSITIVE]),
                      PreflightError("Transaction simulation failed", SENSITIVE),
                      httpx.ConnectError(SENSITIVE), httpx.ReadTimeout(SENSITIVE),
                      ValueError(SENSITIVE), RuntimeError(SENSITIVE)):
            for stage in ("refresh", "selection", "entry", "exit", "check", "submit"):
                notice = session._pause_notice(error, stage, pending=False)
                self.assertNotIn(SENSITIVE, notice)
                self.assertNotIn("limited requests", notice)
                self.assertNotIn("trial swap failed", notice)
                self.assertTrue(notice.isascii() and notice.isprintable())
                self.assertLess(len(notice), 160)

    def test_refresh_cause_is_separate_from_entry_failure(self):
        for key, match in (("RPC minimum slot not ready", "behind"),
                           ("RPC node unavailable", "unhealthy"),
                           ("RPC rate limited", "limited requests"),
                           ("RPC request rejected", "rejected"),
                           ("RPC read timed out", "timed out")):
            msg = session._pause_notice(RpcError(key), "refresh", pending=False)
            self.assertIn(match, msg)
            self.assertIn("No order sent on this check", msg)
            self.assertNotIn("Buy", msg)


class SessionBoundaries(Sandbox, unittest.IsolatedAsyncioTestCase):
    async def test_entry_or_exit_refusal_never_reaches_submit(self):
        for action, label in (("BUY", "Buy skipped."), ("HARD_STOP", "Exit delayed.")):
            session._retire_prior_stop(self.state)
            instance = self.session()
            instance.enabled_at = time.time()
            def refuse(*args):
                (self.state / "DISARM").touch()
                raise PreflightError("Transaction simulation failed")
            with patch.object(instance, "next_order", return_value=replace(ex.BUY, action=action)), \
                    patch.object(instance.journal, "available"), \
                    patch.object(session, "check_order", side_effect=refuse) as check:
                await instance.run()
            check.assert_awaited_once()
            self.submit.assert_not_called()
            state = read(self.state / "account-view.json")
            self.assertFalse(state["armed"] or state["pending"])
            self.assertEqual(state["message"], label + " The unsigned trial swap failed.")

    async def test_failed_market_read_cancels_sibling_balance_request(self):
        instance = self.session()
        active, ended = asyncio.Event(), asyncio.Event()
        async def balances(*args):
            active.set()
            try:
                await asyncio.Event().wait()
            finally:
                ended.set()
        async def fail(*args):
            await active.wait()
            raise Blocked("Market provider refused this request")
        self.rpc.balances.side_effect = balances
        self.rates.side_effect = fail
        with self.assertRaisesRegex(Blocked, "Market provider"):
            await asyncio.wait_for(instance.observe(), 2)
        self.assertTrue(ended.is_set())
        self.assertIsNone(instance.balances)
        self.assertEqual(instance.observed, 0)

    async def test_plain_balance_command_drains_its_pending_read(self):
        self.provision()
        active, ended = asyncio.Event(), asyncio.Event()
        async def balances(*args):
            active.set()
            try:
                await asyncio.Event().wait()
            finally:
                ended.set()
        async def fail(*args):
            await active.wait()
            raise Blocked("No settlement price")
        self.rpc.balances.side_effect = balances
        self.rates.side_effect = fail
        with self.assertRaisesRegex(Blocked, "settlement price"):
            await asyncio.wait_for(session.operate(self.state, "balance"), 2)
        self.assertTrue(ended.is_set())
        self.assertFalse((self.state / "account-view.json").exists())
