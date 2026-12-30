"""Offline Solana public pool discovery. Provider hints never substitute for prices."""
import time
import unittest
from datetime import UTC, datetime
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from solders.pubkey import Pubkey

from data import evidence
from data.discovery import CAPACITY, MAX_AGE, MIN_AGE, PAGE, PER_SCAN, SKIP, LaunchQueue, leads
from data.feeds import MarketFeeds
from tests.test_feeds import HELD, MINT, POOL, pair, respond

NOW = 1_800_000_000


def mint(i):
    return str(Pubkey.from_bytes(i.to_bytes(32, "little")))


def pool(addr, age=0, now=NOW):
    return {
        "id": "solana_" + POOL, "type": "pool",
        "attributes": {"pool_created_at": datetime.fromtimestamp(now - age, UTC).isoformat(),
                       "base_token_price_usd": "888", "reserve_in_usd": "999999999"},
        "relationships": {"base_token": {"data": {"type": "token", "id": "solana_" + addr}}},
    }


class LeadValidation(unittest.TestCase):
    def test_ignore_wrong_network_quote_tokens_bad_keys_and_reserved_assets(self):
        wrong = pool(mint(1))
        wrong["relationships"]["base_token"]["data"]["id"] = "eth_" + mint(1)
        rows = [None, [], {}, wrong, dict(pool(mint(2)), id="eth_" + POOL),
                dict(pool(mint(3)), type="token"), pool("z" * 44), pool("0" * 43),
                dict(pool(mint(4)), relationships={"quote_token": {"data": {"id": "solana_" + mint(4)}}}),
                *map(pool, SKIP), pool(mint(5)), pool(mint(5))]
        self.assertEqual(leads({"data": rows}, NOW, launches=False), {mint(5): NOW})
        for bad in [[], {}, None, {"data": {}}, {"data": "token"}]:
            with self.assertRaises(ValueError):
                leads(bad, NOW, launches=False)

    def test_reject_future_old_or_ambiguous_launch_times_and_bound_rows(self):
        rows = [pool(mint(1), -1), pool(mint(2), MAX_AGE), pool(mint(3), 30),
                pool(mint(3), 5), dict(pool(mint(4)), attributes={}),
                dict(pool(mint(5)), attributes={"pool_created_at": "2027-01-01"})]
        self.assertEqual(leads({"data": rows}, NOW, launches=True), {mint(3): NOW - 30})
        rows = [pool(mint(i + 1)) for i in range(PAGE + 100)]
        self.assertEqual(len(leads({"data": rows}, NOW, launches=True)), PAGE)

    def test_queue_follows_launch_after_it_leaves_page_and_does_not_renew_expiry(self):
        q = LaunchQueue()
        self.assertEqual(q.due({"a": NOW, "b": NOW}, set(), NOW), [])
        self.assertEqual(q.due({}, set(), NOW + MIN_AGE - 1), [])
        self.assertEqual(q.due({}, {"a"}, NOW + MIN_AGE), ["b"])
        self.assertEqual(q.due({}, set(), NOW + MIN_AGE + 60), ["a", "b"])
        self.assertEqual(q.due({"a": NOW + 60}, set(), NOW + MAX_AGE), [])
        self.assertFalse(q.pending)

    def test_queue_rotates_and_bounds_memory(self):
        q = LaunchQueue()
        result = q.due({f"item{i}": NOW - MIN_AGE for i in range(CAPACITY + 100)}, set(), NOW)
        self.assertEqual(len(q.pending), CAPACITY)
        self.assertEqual(len(result), PER_SCAN)
        self.assertFalse(set(result).intersection(q.due({}, set(), NOW + 60)))
        self.assertFalse(LaunchQueue().pending)


class DiscoveryFeed(unittest.IsolatedAsyncioTestCase):
    async def test_deduplicate_reprice_and_retain_independent_held_refresh(self):
        young, trend = mint(51), mint(52)
        urls = []
        def exchange(req):
            urls.append(req.url.path)
            if req.url.path.endswith("/new_pools"):
                return httpx.Response(200, json={"data": [pool(young, 30, time.time())]})
            if req.url.path.endswith("/trending_pools"):
                return httpx.Response(200, json={"data": [
                    pool(name) for name in [trend, MINT, HELD, *SKIP, trend]]})
            if req.url.path.startswith("/tokens/"):
                return httpx.Response(200, json=[pair(m) for m in req.url.path.split("/")[-1].split(",")])
            return respond(req)

        async def skip_tape(client, c, *args):
            return c

        async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
            with patch("data.feeds.enrich", AsyncMock(side_effect=skip_tape)):
                batch = await feeds.scan([HELD])
            self.assertEqual(batch.marks, {MINT: .04, trend: .04, HELD: .04})
            self.assertEqual({p for p in urls if p.startswith("/tokens/")}, {
                "/tokens/v1/solana/" + HELD, "/tokens/v1/solana/" + MINT + "," + trend})
            self.assertIn("1 new / 3 trending / 0 revisited / 1 tracked", batch.sources["GeckoTerminal"])
            candidate = next(c for c in batch.candidates if c.mint == trend)
            self.assertEqual(candidate.liquidity_usd, 25000)
            self.assertEqual(candidate.pair, POOL)
            self.assertIsNone(candidate.audit_at)  # Fixture's RugCheck report covers MINT only.
            self.assertIsNone(candidate.contract_safe)
            urls.clear()
            await feeds.reprice([HELD])
            self.assertEqual(urls, ["/tokens/v1/solana/" + HELD])

    async def test_maturity_keeps_working_through_a_discovery_outage(self):
        launch = mint(63)
        quoted = []
        def exchange(req):
            if req.url.path.startswith("/token-"):
                return httpx.Response(503)
            if req.url.path.endswith("/new_pools") and time.time() == NOW:
                return httpx.Response(200, json={"data": [pool(launch)]})
            if req.url.path.startswith("/tokens/"):
                quoted.append(req.url.path)
                return httpx.Response(200, json=[pair(launch, pairCreatedAt=(time.time()-25)*1000)])
            return httpx.Response(503)

        async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
            with patch("data.feeds.time.time", return_value=NOW):
                self.assertEqual((await feeds._market([]))[0], {})
            with patch("data.feeds.time.time", return_value=NOW + MIN_AGE):
                quotes, _ = await feeds._market([])
            self.assertEqual(quoted, ["/tokens/v1/solana/" + launch])
            self.assertLess(quotes[launch].age_minutes, 1)  # Only the DEX timestamp sets risk eligibility.
            self.assertIn("1 revisited", feeds.gecko_status)
            self.assertIn("HTTP 503", feeds.gecko_status)

    async def test_stale_and_malformed_payloads_do_not_override_profile_quotes(self):
        def exchange(req):
            if req.url.path.endswith("/new_pools"):
                return httpx.Response(200, json={"data": [pool(mint(77))]}, headers={"Age": "3600"})
            if req.url.path.endswith("/trending_pools"):
                return httpx.Response(200, json={"data": "bad"})
            return respond(req)

        async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
            self.assertEqual(set((await feeds._market([]))[0]), {MINT})
            self.assertIn("stale new / malformed trending", feeds.gecko_status)

    async def test_quota_response_applies_across_both_discovery_endpoints(self):
        calls = []
        def exchange(req):
            calls.append(req.url.path)
            return httpx.Response(429, headers={"Retry-After": "60"})

        async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
            self.assertEqual(await feeds._gecko("new_pools"), ({}, "HTTP 429"))
            self.assertEqual(await feeds._gecko("trending_pools"), ({}, "cooldown"))
            self.assertEqual(len(calls), 1)

    async def test_discovery_and_tape_share_quota_and_http_date_in_either_direction(self):
        for first in ("new_pools", "trending_pools", "tape"):
            with self.subTest(first=first):
                calls = []
                now = NOW
                clock = SimpleNamespace(time=lambda: now, monotonic=lambda: now - NOW)
                def exchange(req):
                    calls.append(req.url.path)
                    if len(calls) == 1:
                        return httpx.Response(429, headers={"Retry-After": formatdate(NOW + 92, usegmt=True)})
                    return httpx.Response(200, json={"data": []})

                with patch("data.evidence.time", clock), patch("data.feeds.time", clock):
                    async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
                        if first == "tape":
                            self.assertEqual(await evidence._fetch(feeds.client, POOL), ([], "HTTP 429"))
                        else:
                            self.assertEqual(await feeds._gecko(first), ({}, "HTTP 429"))
                        now += 91
                        self.assertEqual(await feeds._gecko("new_pools"), ({}, "cooldown"))
                        self.assertEqual(await feeds._gecko("trending_pools"), ({}, "cooldown"))
                        self.assertEqual(await evidence._fetch(feeds.client, POOL), ([], "HTTP 429 cooldown"))
                        self.assertEqual(len(calls), 1)
                        # The quota belongs to this client only and leaves DEX quotes independent.
                        async with MarketFeeds(httpx.MockTransport(exchange)) as other:
                            self.assertEqual(await other._gecko("new_pools"), ({}, "0"))
                        self.assertEqual((await feeds._quotes([MINT]))[1], "0/1 quotes")
                        now += 1
                        self.assertEqual(await evidence._fetch(feeds.client, POOL), ([], "ok"))
                        self.assertEqual(await feeds._gecko("new_pools"), ({}, "0"))
                        self.assertEqual(len(calls), 5)

    async def test_trending_ids_only_do_not_cache_prices_audits_trades_or_new_launches(self):
        now = NOW
        calls = []
        clock = SimpleNamespace(time=lambda: now, monotonic=lambda: now - NOW)
        def exchange(req):
            path = req.url.path
            calls.append(path)
            if path.endswith("/trending_pools"):
                return httpx.Response(200, json={"data": [pool(MINT)]}, headers={"Age": "45"})
            if path.startswith("/token-"):
                return httpx.Response(200, json=[])
            if path.startswith("/tokens/"):
                return httpx.Response(200, json=[pair(priceUsd=calls.count(path), pairCreatedAt=(now-800)*1000)])
            if path.endswith("/trades"):
                return httpx.Response(200, json={"data": []})
            if path.endswith("/report") and calls.count(path) > 1:
                return httpx.Response(503)
            return respond(req)

        with patch("data.feeds.time", clock), patch("data.evidence.time", clock), \
             patch("data.evidence._read_observations", return_value={}), \
             patch("data.feeds.MarketFeeds._macros", return_value=((None, "-", []), (None, "-", []))):
            async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
                first = await feeds.scan([])
                self.assertEqual(first.marks, {MINT: 1})
                self.assertTrue(first.candidates[0].contract_safe)
                self.assertNotIn("cached", first.sources["GeckoTerminal"])
                now += 254
                second = await feeds.scan([])
                self.assertEqual(second.marks, {MINT: 2})
                self.assertIsNone(second.candidates[0].contract_safe)
                self.assertIn("1 cached (299s)", second.sources["GeckoTerminal"])
                self.assertEqual(feeds._trending_ids, (MINT,))
                for suffix in ("/new_pools", "/trades", "/report"):
                    self.assertEqual(sum(p.endswith(suffix) for p in calls), 2)
                self.assertEqual(sum(p.endswith("/trending_pools") for p in calls), 1)
                now += 1
                self.assertEqual((await feeds._gecko("trending_pools"))[1], "1")
                self.assertEqual(sum(p.endswith("/trending_pools") for p in calls), 2)

    async def test_expired_ids_are_never_fallbacks_during_quota_or_provider_outages(self):
        now = NOW
        clock = SimpleNamespace(time=lambda: now, monotonic=lambda: now - NOW)
        calls = []
        def exchange(req):
            calls.append(req.url.path)
            if len(calls) == 1:
                return httpx.Response(200, json={"data": [pool(MINT)]})
            if len(calls) == 2:
                return httpx.Response(429, headers={"Retry-After": "330"})
            if len(calls) == 3:
                return httpx.Response(503)
            return httpx.Response(200, json={"data": [pool(HELD)]})

        with patch("data.feeds.time", clock), patch("data.evidence.time", clock):
            async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
                self.assertEqual((await feeds._gecko("trending_pools"))[1], "1")
                self.assertEqual((await evidence._fetch(feeds.client, POOL))[1], "HTTP 429")
                now += 299
                self.assertIn("cached", (await feeds._gecko("trending_pools"))[1])
                self.assertEqual(await feeds._gecko("new_pools"), ({}, "cooldown"))
                now += 1
                self.assertEqual(await feeds._gecko("trending_pools"), ({}, "cooldown"))
                self.assertFalse(feeds._trending_ids)
                now += 30
                self.assertEqual(await feeds._gecko("trending_pools"), ({}, "HTTP 503"))
                self.assertEqual(set((await feeds._gecko("trending_pools"))[0]), {HELD})
                self.assertEqual(len(calls), 4)

    async def test_pages_and_backlog_fit_two_incremental_quote_requests(self):
        chunks = []
        def exchange(req):
            if req.url.host == "web3.binance.com":
                return httpx.Response(503)
            if req.url.path.startswith("/token-"):
                return httpx.Response(200, json=[])
            if req.url.path.endswith("/new_pools"):
                return httpx.Response(200, json={"data": []})
            if req.url.path.endswith("/trending_pools"):
                return httpx.Response(200, json={"data": [pool(mint(i + 1)) for i in range(60)]})
            chunks.append(req.url.path.split("/")[-1].split(","))
            return httpx.Response(200, json=[])

        async with MarketFeeds(httpx.MockTransport(exchange)) as feeds:
            feeds.launches.pending = {mint(i + 1): (time.time() - MIN_AGE, 0) for i in range(100)}
            quotes, _ = await feeds._market([])
            self.assertFalse(quotes)
            self.assertEqual([len(c) for c in chunks], [30, 20])
            self.assertEqual(len(set(chunks[0] + chunks[1])), 50)
