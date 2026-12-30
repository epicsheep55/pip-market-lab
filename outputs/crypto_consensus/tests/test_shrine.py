"""Offline protocol and integration checks for the public market-data fallback."""
import asyncio
import json
import math
import re
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature

from core.models import Candidate
from data import evidence, feeds, shrine

NOW = 1_800_000_000


def address(n):
    return str(Pubkey.from_bytes(bytes([n]) * 32))


MINT, POOL, DEV = address(100), address(101), address(102)
TOKEN = Candidate(MINT, "TEST", .25, NOW, pair=POOL, creator=DEV,
                  dex_id="pumpswap", quote_mint=shrine.WSOL)
SOL = {"priceUSD": 100, "time": NOW - 5}
MARK = {"pool": POOL, "price": .0025, "quote": shrine.WSOL, "time": NOW - 1}


def trade(n, **updates):
    return {"pool": POOL, "mint": MINT, "protocol": "PUMPSWAP", "timestamp": NOW - 1,
            "wallet": address(n), "signature": str(Signature.from_bytes(bytes([n]) * 64)),
            "token_amount": 1000, "quote_amount": 2.5, "is_buy": n <= 8, **updates}


def packet(name, data):
    return "42" + json.dumps([name, data])


def sample():
    feed = shrine._Feed()
    feed.pools[POOL] = shrine._Pool(MINT)
    feed.wanted[POOL] = MINT
    feed.approved.update({(shrine.SOL, ""), (shrine.PRICE, POOL), (shrine.TRADES, POOL)})
    return feed


class PublicFallback(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        clock = SimpleNamespace(time=lambda: self.now, monotonic=time.monotonic)
        self.enterContext(patch.object(shrine, "time", clock))
        self.enterContext(patch.object(evidence, "time", clock))
        self.enterContext(patch.object(shrine, "os", SimpleNamespace(getenv=lambda k, d: d)))
        self.enterContext(patch.object(evidence, "_read_observations", return_value={}))

        async def skip(client, c, *args, **kwargs):
            return c

        self.enterContext(patch.object(evidence, "observe_launch", skip))
        self.gecko_status = 429
        self.gecko_data = []
        self.handshake_status = 200
        self.requests = []
        self.queue = ["40{\"sid\":\"namespace\"}", "\x1e".join([
            "431" + json.dumps([{"ok": True, "snapshot": SOL}]), '432[{"ok":true}]',
            '433[{"ok":true}]', packet("token_update", MARK),
            *(packet("trade", trade(n)) for n in range(1, 11)), "2"])]

        async def handle(request):
            if request.url.host == "api.geckoterminal.com":
                return httpx.Response(self.gecko_status, json={"data": self.gecko_data})
            self.requests.append(request)
            if "sid" not in request.url.params:
                return httpx.Response(self.handshake_status, text='0{"sid":"sample"}',
                                      headers={"Retry-After": "190"})
            if request.method == "POST":
                return httpx.Response(200, text="ok")
            if self.queue:
                return httpx.Response(200, text=self.queue.pop(0))
            await asyncio.Event().wait()

        self.handle = handle
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.MockTransport(handle), headers={"X-Api-Key": "test-only"},
            cookies={"test-cookie": "private"}, auth=("test", "test")))
        self.addAsyncCleanup(shrine.close_shrine, self.client)
        shrine.watch_pools(self.client, [TOKEN])

    async def test_single_shared_public_connection_and_shutdown(self):
        self.assertEqual(self.requests, [])
        one, two = await asyncio.gather(*(evidence.enrich(self.client, TOKEN, {}) for _ in range(2)))
        for c in (one, two):
            self.assertEqual((c.flow_at, c.flow_wallets, c.seller_wallets), (NOW - 1, 10, 2))
            self.assertEqual((c.whale_net_usd, c.whale_wallets, c.whale_dominance_pct),
                             (1500, 8, 12.5))
            self.assertEqual(c.buy_share_pct, 80)
            self.assertTrue(any("Shrine:" in s and "WSOL converted" in s for s in c.notes))
        self.assertIn("10/10 trades matched", shrine.shrine_status(self.client))
        await shrine.close_shrine(self.client)
        self.assertEqual(shrine.shrine_status(self.client), "standby")
        self.assertEqual(sum("sid" not in r.url.params for r in self.requests), 1)
        for req in self.requests:
            self.assertEqual((req.url.host, req.url.path), ("sol.shrine.trade", "/socket.io/"))
            self.assertEqual(set(req.url.params) - {"EIO", "transport", "sid"}, set())
            self.assertEqual(req.url.params["transport"], "polling")
            self.assertFalse({"authorization", "cookie", "x-api-key"} & set(req.headers))
        posts = [r.content.decode() for r in self.requests if r.method == "POST"]
        self.assertEqual((posts[0], posts[2], posts[-1]), ("40", "3", "41\x1e1"))
        sent = [json.loads(re.sub(r"^42\d+", "", p)) for p in posts[1].split("\x1e")]
        self.assertEqual(sent, [[shrine.SOL], [shrine.PRICE, {"pool": POOL}],
                                [shrine.TRADES, {"pool": POOL}]])

    async def test_primary_empty_or_sparse_response_stays_primary(self):
        self.gecko_status = 200
        for data in ([], [{}], [None] * 5):
            self.gecko_data = data
            c = await evidence.enrich(self.client, TOKEN, {})
            self.assertIsNone(c.flow_wallets)
        self.assertEqual(self.requests, [])
        self.gecko_status = 403
        await evidence.enrich(self.client, TOKEN, {})
        self.assertEqual(self.requests, [])

    async def test_market_scan_stages_ranked_pools_and_closes_connection(self):
        with patch.object(feeds, "time", shrine.time):
            async with feeds.MarketFeeds(httpx.MockTransport(self.handle)) as market:
                market._market = AsyncMock(return_value=({MINT: TOKEN}, "offline"))
                market._macros = AsyncMock(return_value=((None, "offline", []),) * 2)
                market._fetch = AsyncMock(return_value=(None, None, "HTTP 503"))
                batch = await market.scan([])
                self.assertIn("10/10 trades matched", batch.sources["Shrine"])
                self.assertEqual(batch.candidates[0].seller_wallets, 2)
            self.assertNotIn(market.client, shrine._feeds)
            self.assertEqual(self.requests[-1].content, b"41\x1e1")

    async def test_wrong_market_stale_or_disabled_never_subscribe(self):
        for change in ({"pair": MINT}, {"mint": POOL}, {"quote_mint": DEV}, {"dex_id": "raydium"},
                       {"source": "mock"}, {"observed_at": NOW - 121}, {"pair": address(99)}):
            self.assertEqual(await shrine.fallback(self.client, replace(TOKEN, **change)), [])
        with patch.object(shrine, "_enabled", return_value=False):
            self.assertEqual(shrine.shrine_status(self.client), "disabled")
            self.assertEqual(await shrine.fallback(self.client, TOKEN), [])
        self.assertEqual(self.requests, [])

    async def test_rate_limit_reaches_entire_client_without_retries(self):
        self.handshake_status = 429
        for _ in range(2):
            self.assertEqual(await shrine.fallback(self.client, TOKEN), [])
        self.assertEqual(len(self.requests), 1)
        self.assertGreater(shrine._feeds[self.client].resume - time.monotonic(), 185)
        self.assertEqual(shrine.shrine_status(self.client), "cooldown")

    async def test_access_denied_does_not_retry(self):
        self.handshake_status = 403
        self.assertEqual(await shrine.fallback(self.client, TOKEN), [])
        self.assertTrue(math.isinf(shrine._feeds[self.client].resume))
        self.assertEqual(len(self.requests), 1)

    async def test_socket_ack_delay_is_honored(self):
        self.queue[1] = '431[{"error":"rate_limited","retryAfterMs":180000}]'
        self.assertEqual(await shrine.fallback(self.client, TOKEN), [])
        self.assertGreater(shrine._feeds[self.client].resume - time.monotonic(), 175)
        self.assertEqual(self.requests[-1].method, "GET")

    async def test_connection_rejects_invalid_handshake_and_bad_payloads(self):
        for text in ('0{"sid":"non/url"}', '0{"sid":"one","sid":"two"}', "x" * (shrine.MAX_BYTES + 1)):
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, text=text))) as client:
                with self.assertRaises(ValueError):
                    await shrine._Socket(client).connect()

    async def test_requires_acknowledgments_and_does_not_replay_on_removal(self):
        feed = sample()
        feed.event("sol_price", SOL)
        feed.event("token_update", MARK)
        feed.event("trade", trade(1))
        self.assertEqual(len(feed.rows(TOKEN)), 1)
        feed.approved.remove((shrine.TRADES, POOL))
        self.assertEqual(feed.rows(TOKEN), [])
        feed.wanted.clear()
        socket = SimpleNamespace(exchange=AsyncMock())
        await feed.sync(socket)
        self.assertIn("unsubscribe_trades", socket.exchange.call_args.args[0])
        self.assertNotIn(POOL, feed.pools)
        feed.event("trade", trade(2))
        self.assertEqual(feed.rows(TOKEN), [])

    async def test_status_distinguishes_unpriced_and_unmatched_swaps(self):
        feed = sample()
        feed.status = "streaming"
        self.assertIn("waiting", feed.summary())
        feed.event("trade", trade(1))
        self.assertIn("waiting for SOL/USD", feed.summary())
        feed.event("sol_price", SOL)
        self.assertIn("0/1", feed.summary())
        feed.event("token_update", MARK)
        self.assertIn("1/1", feed.summary())
        self.now += 400
        self.assertIn("waiting", feed.summary())

    async def test_time_and_exact_price_checks(self):
        feed = sample()
        feed.event("trade", trade(1))
        feed.event("trade", trade(1))  # duplicate signature
        feed.event("token_update", MARK)
        for stamp in (NOW - 32, NOW, NOW + 1):
            feed.event("sol_price", dict(SOL, time=stamp))
            self.assertEqual(feed.rows(TOKEN), [])
        feed.event("sol_price", SOL)
        self.assertEqual(len(feed.rows(TOKEN)), 1)
        self.assertEqual(feed.rows(TOKEN)[0]["attributes"]["volume_in_usd"], 250)
        with self.assertRaises(ValueError):
            feed.event("token_update", dict(MARK, quote=DEV))
        self.now += 300
        self.assertEqual(feed.rows(TOKEN), [])

    async def test_bad_trades_wrong_pool_outlier_and_ambiguous_signature_excluded(self):
        feed = sample()
        feed.event("sol_price", SOL)
        feed.event("token_update", MARK)
        for kwargs in ({"token_amount": 0}, {"quote_amount": 300}, {"quote_amount": float("inf")},
                       {"is_buy": 1}, {"wallet": "no"}, {"signature": "no"},
                       {"protocol": "RAYDIUM"}, {"timestamp": NOW - 125}, {"failed": True},
                       {"pool": MINT}, {"mint": DEV}, {"is_anomalous": True}):
            feed.event("trade", trade(1, **kwargs))
        self.assertEqual(feed.rows(TOKEN), [])
        feed.event("trade", trade(2))
        feed.event("trade", trade(2, is_buy=False))
        self.assertEqual(feed.rows(TOKEN), [])

    async def test_per_pool_memory_and_subscriptions_bounded(self):
        shrine.watch_pools(self.client, [replace(TOKEN, pair=address(n)) for n in range(1, 25)])
        self.assertEqual(len(shrine._feeds[self.client].wanted), 3)
        feed = sample()
        for n in range(shrine.MAX_ROWS * 2):
            feed.event("trade", trade(n % 10 + 1))
        self.assertEqual(len(feed.pools[POOL].trades), 10)
        for n in range(1, shrine.MAX_ROWS + 10):
            distinct = str(Signature.from_bytes(n.to_bytes(64, "big")))
            feed.event("trade", trade(1, signature=distinct))
        self.assertEqual(len(feed.pools[POOL].trades), shrine.MAX_ROWS)

    async def test_replays_cannot_push_out_an_adverse_trade_or_revive_conflicts(self):
        feed = sample()
        feed.event("sol_price", SOL)
        feed.event("token_update", MARK)
        feed.event("trade", trade(11, wallet=DEV))
        feed.event("trade", trade(1))
        feed.event("trade", trade(1, is_buy=False))
        for _ in range(2 * shrine.MAX_ROWS):
            feed.event("trade", trade(1))
            feed.event("trade", trade(2))
        rows = feed.rows(TOKEN)
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["attributes"]["tx_from_address"] for r in rows], [DEV, address(2)])
        tape, _ = evidence._tape(rows, MINT, DEV, set(), NOW, pool=POOL,
                                 quote=shrine.WSOL, source="Shrine")
        self.assertEqual(tape["dev_dumps"], 1)

    async def test_eviction_cannot_revive_a_recently_disputed_fill(self):
        feed = sample()
        feed.event("sol_price", SOL)
        feed.event("token_update", MARK)
        feed.event("trade", trade(1))
        for n in range(1, shrine.MAX_ROWS):
            feed.event("trade", trade(2, signature=str(Signature.from_bytes(n.to_bytes(64, "big")))))
        feed.event("trade", trade(1, is_buy=False))
        feed.event("trade", trade(3))
        feed.event("trade", trade(1))
        self.assertNotIn(trade(1)["signature"], {r["id"] for r in feed.rows(TOKEN)})
        self.assertEqual(len(feed.rows(TOKEN)), shrine.MAX_ROWS)

    async def test_breadth_wait_includes_late_sellers_and_keeps_the_same_deadline(self):
        feed = sample()
        feed.epochs[POOL] = object()
        feed.event("sol_price", SOL)
        feed.event("token_update", MARK)
        for i in range(1, 11):
            feed.event("trade", trade(i, wallet=address(1)))
        feed.task = asyncio.create_task(asyncio.Event().wait())
        try:
            with patch.object(shrine, "_start", return_value=feed), patch.object(
                    feed, "active", return_value=True):
                # Sparse data can still expose risk when the deadline arrives.
                self.assertEqual(len(await shrine.fallback(self.client, TOKEN, .01)), 10)
                pending = asyncio.create_task(shrine.fallback(self.client, TOKEN, 1.))
                await asyncio.sleep(0)
                self.assertFalse(pending.done())
                for i in range(20, 29):
                    feed.event("trade", trade(i, is_buy=False))
                feed.notify()
                rows = await asyncio.wait_for(pending, .5)
                self.assertEqual(len(rows), 19)
                tape, _ = evidence._tape(rows, MINT, DEV, set(), NOW, pool=POOL,
                                         quote=shrine.WSOL, source="Shrine")
                self.assertEqual(tape["flow_wallets"], 10)
                self.assertEqual(tape["seller_wallets"], 10)
                self.assertLess(tape["buy_share_pct"], 52)
        finally:
            feed.task.cancel()
            await asyncio.gather(feed.task, return_exceptions=True)

    async def test_same_creator_sale_across_sources_is_not_double_counted(self):
        feed = sample()
        feed.event("sol_price", SOL)
        feed.event("token_update", MARK)
        feed.event("trade", trade(9, wallet=DEV, token_amount=500, quote_amount=1.25))
        rows = feed.rows(TOKEN)
        self.gecko_status = 200
        gecko = dict(rows[0], id="gecko-event")
        gecko["attributes"] = dict(gecko["attributes"], is_anomalous=False)
        self.gecko_data = [gecko]
        self.assertIsNone((await evidence.enrich(self.client, TOKEN, {})).dev_dumps)
        self.gecko_status = 503
        with patch.object(evidence, "shrine_fallback", AsyncMock(return_value=rows)):
            self.assertIsNone((await evidence.enrich(self.client, TOKEN, {})).dev_dumps)
        feed.event("trade", trade(10, wallet=DEV, token_amount=500, quote_amount=1.25))
        with patch.object(evidence, "shrine_fallback", AsyncMock(return_value=feed.rows(TOKEN))):
            self.assertEqual((await evidence.enrich(self.client, TOKEN, {})).dev_dumps, 1)
        self.gecko_status, self.gecko_data = 200, []
        self.assertEqual((await evidence.enrich(self.client, TOKEN, {})).dev_dumps, 1)
