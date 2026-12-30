"""Offline scheduling checks for the pool trade read and the independent audit."""
import asyncio
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from core.models import MAX_AGE
from data import evidence, feeds
from tests.test_feeds import report
from tests.test_flow_evidence import A, D, MINT, NOW, POOL, TOKEN, event, sample


class OverlapTape(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        clock = SimpleNamespace(time=lambda: self.now, monotonic=time.monotonic)
        self.enterContext(patch.object(evidence, "time", clock))
        self.enterContext(patch.object(feeds, "time", clock))
        self.enterContext(patch.object(evidence, "_read_observations", return_value={}))
        self.fallback = self.enterContext(patch.object(evidence, "shrine_fallback",
                                                       AsyncMock(return_value=[])))

        async def skip(client, candidate, *args, **kwargs):
            return candidate

        self.enterContext(patch.object(evidence, "observe_launch", skip))
        self.token = replace(TOKEN, creator="")
        self.report = dict(report(), mint=MINT, creator=D)
        self.rows = [*sample(), event(7, D, -150, 1)]
        self.http = 200
        self.requests = []
        self.tape_ready = asyncio.Event()
        self.audit_waits = True
        self.advance = 0
        self.feeds = await self.enterAsyncContext(feeds.MarketFeeds(httpx.MockTransport(self.handle)))

    async def handle(self, request):
        url = str(request.url)
        self.requests.append(url)
        if url == f"{feeds.RUG}/{MINT}/report":
            if self.audit_waits:
                # A sequential implementation deadlocks at this barrier.
                await self.tape_ready.wait()
            self.now += self.advance
            return httpx.Response(200, json=self.report)
        if url == f"{evidence.POOL_API}/{POOL}/trades":
            self.tape_ready.set()
            return httpx.Response(self.http, json={"data": self.rows}, headers={"Retry-After": "90"})
        raise AssertionError(url)

    async def inspect(self):
        return await asyncio.wait_for(self.feeds._inspect(self.token), 2)

    async def test_tape_overlaps_report_then_excludes_actual_creator_from_sellers(self):
        c = await self.inspect()
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(c.creator, D)
        self.assertEqual((c.dev_dumps, c.seller_wallets, c.sale_at), (1, 1, NOW - 37))
        self.assertTrue(c.contract_safe)
        self.fallback.assert_not_awaited()

    async def test_mismatched_report_cannot_supply_creator_or_seller_proof(self):
        self.report["mint"] = A
        c = await self.inspect()
        self.assertFalse(c.creator)
        self.assertIsNone(c.contract_safe)
        self.assertIsNone(c.dev_dumps)
        self.assertIsNone(c.sale_at)
        self.assertIn("RugCheck: invalid report", c.notes)

    async def test_evidence_expires_during_audit_but_keeps_creator_warning(self):
        self.advance = MAX_AGE + 1
        c = await self.inspect()
        self.assertIsNone(c.sale_at)
        self.assertIsNone(c.flow_at)
        self.assertIsNone(c.whale_wallets)
        self.assertEqual(c.dev_dumps, 1)

    async def test_gecko_cooldown_still_shared_and_fallback_receives_audited_candidate(self):
        self.http = 429
        first = await self.inspect()
        second = await self.inspect()
        self.assertEqual(sum(url.endswith("/trades") for url in self.requests), 1)
        self.assertIn("GeckoTerminal: HTTP 429", first.notes)
        self.assertIn("GeckoTerminal: HTTP 429 cooldown", second.notes)
        self.assertTrue(evidence.gecko_cooling_down(self.feeds.client))
        self.assertEqual(self.fallback.await_count, 2)
        for call in self.fallback.await_args_list:
            self.assertEqual(call.args[1].creator, D)
            self.assertLessEqual(call.args[2], 2.7)

    async def test_valid_empty_and_malformed_tapes_never_retry_or_reuse(self):
        self.assertIsNotNone((await self.inspect()).flow_at)
        for self.rows in ([], {}, [event(1, A, 900)]):
            c = await self.inspect()
            self.assertIsNone(c.flow_at)
            self.assertIsNone(c.whale_wallets)
            self.assertIsNone(c.sale_at)
        self.assertEqual(sum(url.endswith("/trades") for url in self.requests), 4)
        self.fallback.assert_not_awaited()

    async def test_cancellation_or_audit_failure_drains_pending_read(self):
        for cancel in (True, False):
            started, closed = asyncio.Event(), asyncio.Event()

            async def waiting_tape(*args):
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    closed.set()

            async def wait_report(*args):
                await started.wait()
                if cancel:
                    await asyncio.Event().wait()
                raise RuntimeError("audit failed")

            with patch.object(evidence, "_fetch", waiting_tape), patch.object(
                    self.feeds, "_fetch", wait_report):
                task = asyncio.create_task(self.feeds._inspect(self.token))
                await asyncio.wait_for(started.wait(), 2)
                if cancel:
                    task.cancel()
                with self.assertRaises(asyncio.CancelledError if cancel else RuntimeError):
                    await asyncio.wait_for(task, 2)
                self.assertTrue(closed.is_set())

    async def test_unexpected_read_failure_keeps_veto_and_marks_missing_data(self):
        self.audit_waits = False
        self.report["rugged"] = True
        with patch.object(evidence, "_fetch", side_effect=RuntimeError) as read:
            c = await self.inspect()
        read.assert_awaited_once()
        self.assertFalse(c.contract_safe)
        self.assertIsNone(c.flow_at)
        self.assertIn("Auxiliary: RuntimeError", c.notes)
        self.fallback.assert_not_awaited()

    async def test_read_bound_to_one_client_and_one_exact_quote_once(self):
        client = self.feeds.client
        async with evidence.prefetch_tape(client, self.token) as pending:
            for changes in (dict(mint=A), dict(pair=A), dict(quote_mint=A), dict(observed_at=NOW - 1)):
                with self.assertRaises(ValueError):
                    await evidence.enrich(client, replace(self.token, **changes), None, pending=pending)
            with self.assertRaises(ValueError):
                await evidence.enrich(object(), self.token, None, pending=pending)
            c = await evidence.enrich(client, self.token, self.report, pending=pending)
            self.assertEqual(c.dev_dumps, 1)
            with self.assertRaises(ValueError):
                await evidence.enrich(client, self.token, None, pending=pending)
        self.assertEqual(len(self.requests), 1)

    async def test_invalid_or_non_live_inputs_do_not_start_reads(self):
        for changes in (dict(source="mock"), dict(pair="bad"), dict(mint="bad")):
            async with evidence.prefetch_tape(self.feeds.client, replace(self.token, **changes)) as task:
                self.assertIsNone(task)
        self.assertFalse(self.requests)
