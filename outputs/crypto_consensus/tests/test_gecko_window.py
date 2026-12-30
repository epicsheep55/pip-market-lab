"""Offline, deterministic tests for continuous public scanning and fallback timing."""
import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx

from data import evidence, feeds, gecko_window as gate, shrine
from core.pipeline import trade_samples
from tests.test_shrine import MINT, POOL, NOW, TOKEN
from tests.test_feeds import report


class Window(IsolatedAsyncioTestCase):
    def test_summary_counts_recent_sale_separately_from_receiving_a_sample(self):
        covered=replace(TOKEN, seller_wallets=2, flow_at=NOW-1, sale_at=NOW-1,
                        notes=("GeckoTerminal: HTTP 429 / Shrine: 12 swaps",))
        stale=replace(covered, sale_at=NOW-140, notes=("GeckoTerminal: HTTP 429 cooldown",))
        unrelated=replace(covered, seller_wallets=0, notes=("ignored / Shrine: fake",))
        limited=replace(stale, notes=("GeckoTerminal: local request limit / Shrine: 1 swap",))
        self.assertEqual(trade_samples([covered, stale, unrelated, limited],[{"at":NOW}]*4),
                         "1/4 with a recent sale · primary limited for 3 · backup data for 2")

    async def asyncSetUp(self):
        self.t = 5.
        clock = SimpleNamespace(time=lambda: NOW, monotonic=lambda: self.t)
        for mod in (gate, feeds, evidence):
            self.enterContext(patch.object(mod, "time", clock))
        self.enterContext(patch.object(gate, "asyncio", SimpleNamespace(
            Lock=asyncio.Lock, sleep=self.advance)))
        self.start = []
        self.code = 200
        self.feed = await self.enterAsyncContext(feeds.MarketFeeds(httpx.MockTransport(self.reply)))
        gate.enable(self.feed.client)
        self.quota = gate.budget(self.feed.client)

    async def advance(self, seconds):
        self.t += seconds
        await asyncio.sleep(0)

    def reply(self, request):
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.url.host, "api.geckoterminal.com")
        self.start.append((self.t, request.url.path.split("/")[-1]))
        return httpx.Response(self.code, json={"data":[]}, headers={"retry-after":"121"})

    async def tape(self):
        return await evidence._fetch(self.feed.client, POOL)

    def assert_limited(self):
        for i, (at, _) in enumerate(self.start):
            if i:
                self.assertGreaterEqual(at-self.start[i-1][0], gate.GAP-1e-7)
            recent = [(t,p) for t,p in self.start[:i+1] if 0 <= at-t <= 60]
            self.assertLessEqual(len(recent), 7)
            self.assertLessEqual(sum(k!="trades" for _,k in recent), 1)

    async def test_full_hour_jitter_quota_is_not_a_fixed_minute_bucket(self):
        # Scan boundaries can drift on each side of a clock minute.
        for k in range(120):
            self.t = 5. + 30*k + (0, .45, -.35, .25, 0)[k%5]
            await asyncio.gather(self.feed._gecko("new_pools"),self.feed._gecko("trending_pools"))
            self.t += .5
            await asyncio.gather(*(self.tape() for _ in range(3)))
        self.assert_limited()
        counts=[k for _,k in self.start]
        self.assertGreaterEqual(counts.count("trades"), 340)
        self.assertGreaterEqual(counts.count("trending_pools"), 8)
        self.assertGreaterEqual(counts.count("new_pools"), 18)

    async def test_429_stops_queued_calls_and_cannot_be_reset_by_reenabling(self):
        self.code = 429
        self.assertEqual((await self.tape())[1], "HTTP 429")
        gate.enable(self.feed.client)
        self.assertIs(gate.budget(self.feed.client), self.quota)
        self.t += 120.
        self.assertEqual((await self.tape())[1], gate.COOLING)
        self.assertEqual(await self.feed._gecko("new_pools"), ({}, "cooldown"))
        self.assertEqual(len(self.start), 1)
        self.t += 1.1
        self.code = 200
        self.assertEqual((await self.tape())[1], "ok")
        self.assert_limited()

    async def test_slow_regular_dex_pricing_cannot_starve_all_discovery(self):
        for tick in range(25):
            self.t = 5.+30*tick
            await self.feed._gecko("new_pools")
            await self.feed._gecko("trending_pools")
            self.t += 4.5
            await asyncio.gather(*(self.tape() for _ in range(3)))
        self.assert_limited()
        counts=[k for _,k in self.start]
        self.assertGreaterEqual(counts.count('new_pools'),5)
        self.assertGreaterEqual(counts.count('trending_pools'),2)
        self.assertGreaterEqual(counts.count('trades'),71)

    async def test_discovery_backoff_holds_both_kinds_of_reads(self):
        self.code=429
        self.assertEqual(await self.feed._gecko("trending_pools"), ({}, "HTTP 429"))
        self.assertEqual((await self.tape())[1], gate.COOLING)
        self.assertEqual(await self.feed._gecko("new_pools"), ({}, "cooldown"))
        self.assertEqual(len(self.start),1)

    async def test_failures_consume_the_window_and_reserve_room_before_discovery(self):
        self.code=503
        for _ in range(4):
            self.assertEqual((await self.tape())[1],"HTTP 503")
        self.t += 1
        self.assertEqual(await self.feed._gecko("trending_pools"),({}, "deferred"))
        self.assertEqual(await self.feed._gecko("new_pools"),({}, "deferred"))
        for _ in range(3):
            self.assertEqual((await self.tape())[1],"HTTP 503")
        self.assertEqual((await self.tape())[1],gate.LIMITED)
        self.assertEqual(len(self.start),7)
        self.assertFalse(evidence.gecko_cooling_down(self.feed.client))
        self.assert_limited()

    async def test_cancelled_waiting_read_does_not_book_a_request(self):
        await self.tape()
        entered=asyncio.Event()
        async def wait(_):
            entered.set()
            await asyncio.Event().wait()
        with patch.object(gate.asyncio,"sleep",wait):
            action=asyncio.create_task(self.tape())
            await asyncio.wait_for(entered.wait(), 2)
            action.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await action
        self.assertEqual(len(self.start),1)
        self.assertFalse(self.quota._lock.locked())
        self.t+=2
        self.assertEqual((await self.tape())[1],"ok")
        self.assert_limited()

    async def test_retry_after_received_while_waiting_prevents_late_request(self):
        await self.tape()
        async def retry_after(seconds):
            self.t += seconds
            evidence.gecko_backoff(self.feed.client, "175")
        with patch.object(gate.asyncio,"sleep",retry_after):
            self.assertEqual((await self.tape())[1],gate.COOLING)
        self.assertEqual(len(self.start),1)

    async def test_local_shortage_starts_fallback_before_audit_consumes_it(self):
        for status in ("HTTP 429", gate.COOLING, gate.LIMITED):
            started=asyncio.Event()
            def warm(client, c):
                self.assertEqual(c.creator,"")
                started.set()
            async def observed(client, c, *args, **kwargs):
                return c
            async def audit(*args, **kwargs):
                await asyncio.wait_for(started.wait(),2)
                return dict(report(),mint=MINT,creator=TOKEN.creator), NOW, "OK"
            fallback=AsyncMock(return_value=[])
            with (patch.object(shrine, "warm_fallback", side_effect=warm) as signal,
                  patch.object(evidence,"_fetch",AsyncMock(return_value=([],status))),
                  patch.object(evidence,"shrine_fallback",fallback),
                  patch.object(evidence,"_read_observations",return_value={}),
                  patch.object(evidence,"observe_launch",observed),
                  patch.object(self.feed,"_fetch",audit)):
                review=await self.feed._inspect(replace(TOKEN,creator=""))
            signal.assert_called_once()
            fallback.assert_awaited_once()
            self.assertEqual(fallback.await_args.args[1].creator,TOKEN.creator)
            self.assertIn("GeckoTerminal: "+status,review.notes)
            self.assertIsNone(review.whale_wallets)
            self.assertIsNone(review.sale_at)
        self.assertFalse(self.start)

    async def test_empty_success_access_denial_and_malformed_response_cannot_warm(self):
        for status in ("HTTP 403","HTTP 451","ok","malformed tape","oversized tape","HTTP 401"):
            with (patch.object(evidence,"_fetch",AsyncMock(return_value=([],status))),
                  patch.object(shrine,"warm_fallback") as signal):
                async with evidence.prefetch_tape(self.feed.client,TOKEN) as request:
                    self.assertEqual(await request.take(self.feed.client,TOKEN,POOL),([],status))
                signal.assert_not_called()
