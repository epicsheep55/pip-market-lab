"""End-to-end scanner-only checks using anonymous fixtures and no external calls."""
from __future__ import annotations

from dataclasses import replace
from email.utils import formatdate
from types import SimpleNamespace
import time
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from core.models import Candidate
from data import entry_quotes as routes, feeds, jupiter_leads as jup
from data.market_checks import _COOL
from live.tokens import TOKEN_2022, USDC, WSOL
from tests.test_entry_quotes import TOKEN, POOL, BRIDGE_A, PLAN, _response, _single_bridge
from tests.test_jupiter_leads import MINT, NOW, candidate, lead
from tests.test_routing_memory import KEY, repeats


class DirectEntry(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.c = Candidate(TOKEN, "TEST", .01, time.time(), pair=POOL, dex_id="pumpswap",
                           quote_mint=USDC, token_program=TOKEN_2022)
        self.requests = []
        self.corrupt = {}
        self.enterContext(patch.object(routes, "_GAP", 0))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.MockTransport(self.respond), trust_env=False))

    def respond(self, request):
        self.requests.append(request)
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.url.path, "/swap/v2/order")
        self.assertFalse({"authorization", "x-api-key", "cookie"} & set(request.headers))
        self.assertFalse({"userPublicKey", "taker", "receiver", "payer"} & set(request.url.params))
        bridged = self.c.quote_mint == WSOL
        data = _response(request.url.params, bridged)
        if bridged:
            _single_bridge(data, "Pump.fun Amm")
            data["priceImpact"] = -1.04
        else:
            info = data["routePlan"][0]["swapInfo"]
            info["label"] = "Pump.fun Amm"
            info.update(self.corrupt)
        return httpx.Response(200, json=data, headers={"date": formatdate(usegmt=True)})

    async def test_no_unnecessary_bridges_requested_on_both_legs(self):
        result = await routes.enrich_quotes(self.client, self.c, PLAN)
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertEqual(result.quote_pool, POOL)
        self.assertEqual(len(self.requests), 2)
        for req in self.requests:
            excluded = req.url.params["excludeDexes"].split(",")
            self.assertTrue(set(routes._RAYDIUM).issubset(excluded))
            self.assertNotIn("Pump.fun Amm", excluded)

    async def test_ignored_exclusions_and_wrong_pool_cannot_pass(self):
        for bad in ({"ammKey": BRIDGE_A}, {"label": "Raydium CP"}):
            self.requests.clear()
            self.corrupt = bad
            result = await routes.enrich_quotes(self.client, self.c, PLAN)
            self.assertFalse(result.quote_full)
            self.assertIsNone(result.quote_at)
            self.assertEqual(len(self.requests), 1)

    async def test_bridge_and_impact_both_visible_never_retried_or_used(self):
        self.c = replace(self.c, quote_mint=WSOL)
        result = await routes.enrich_quotes(self.client, self.c, PLAN)
        self.assertEqual(result.quote_status, "entry unsupported SOL bridge · Impact 1.04% exceeds the 1% cap")
        self.assertFalse(result.quote_full)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(repeats(quote=result.quote_status)[KEY].reason, "unsupported path")
        self.assertNotIn(KEY, repeats(quote=result.quote_status.replace("1.04", "0.94")))


class PublicDiscovery(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.requests = []
        self.code = 200
        self.f = await self.enterAsyncContext(feeds.MarketFeeds(httpx.MockTransport(self.respond)))
        clock = SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now - NOW + 1)
        for module in (feeds, jup, routes):
            self.enterContext(patch.object(module, "time", clock))
        self.enterContext(patch.object(feeds, "market_context", AsyncMock(return_value=feeds.PublicContext())))
        self.f._discover = AsyncMock(return_value=([], "fixture"))
        self.f._gecko = AsyncMock(return_value=({}, "fixture"))
        self.f._quotes = AsyncMock(side_effect=self.quoted)
        self.f.funded_search = True

    def respond(self, request):
        self.requests.append(request)
        self.assertEqual(request.method, "GET")
        self.assertEqual(str(request.url), jup.URL)
        self.assertFalse(request.content)
        self.assertFalse(set(request.headers) & {"authorization", "cookie", "x-api-key"})
        return httpx.Response(self.code, json=[lead()], headers={"retry-after": "127"})

    async def quoted(self, mints):
        self.assertEqual(mints, [MINT])
        return {MINT: candidate(observed_at=self.now)}, "fixture"

    async def test_only_fresh_quotes_can_create_or_revisit_a_watch(self):
        first, status = await self.f._market([])
        self.assertIn("Jupiter 5m 1/1 matched", status)
        self.assertEqual(first, {MINT: candidate()})
        self.assertEqual(self.f._watched[MINT].listed_at, NOW)
        self.assertEqual(self.f.resting_pools, ())
        self.now += 31
        new, status = await self.f._market([])
        self.assertEqual(new[MINT].observed_at, self.now)
        self.assertEqual(self.f._watched[MINT].listed_at, NOW)
        self.assertEqual(self.f._watched[MINT].latest_at, self.now)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.f._quotes.await_count, 2)
        self.assertIn("Jupiter 5m already covered", status)
        self.now += 31
        self.f._quotes.side_effect = None
        self.f._quotes.return_value = ({}, "failed")
        self.assertFalse((await self.f._market([]))[0])
        self.assertEqual(self.f.resting_pools, ())

    async def test_holds_or_disabled_scans_do_not_contact_jupiter(self):
        self.assertFalse((await self.f._market([MINT]))[0])
        self.f.funded_search = False
        self.assertFalse((await self.f._market([]))[0])
        self.assertEqual(self.requests, [])

    async def test_credential_scope_and_endpoint(self):
        check = self.f._jupiter_ids
        self.assertFalse((await check(jup.URL + "&other=1", max_age=300))[0])
        self.f.client.headers["x-api-key"] = "fake"
        self.assertFalse((await check(jup.URL, max_age=300))[0])
        del self.f.client.headers["x-api-key"]
        self.f.client.cookies.set("test", "fixture", domain="api.jup.ag")
        self.assertFalse((await check(jup.URL, max_age=300))[0])
        self.assertFalse(self.requests)
        self.f.client.cookies.clear()
        self.f.client.cookies.set("other", "fixture", domain="example.invalid")
        self.assertTrue((await check(jup.URL, max_age=300))[0])
        self.assertEqual(len(self.requests), 1)

    async def test_no_listing_can_jump_a_quote_or_ignore_shared_cooldown(self):
        pace = routes._PACING.setdefault(self.f.client, routes._Pace())
        async with pace.lock:
            self.assertEqual((await self.f._jupiter_ids(jup.URL, max_age=300))[2], "busy")
        pace.due = 2
        self.assertEqual((await self.f._jupiter_ids(jup.URL, max_age=300))[2], "busy")
        self.assertFalse(self.requests)
        self.now += 3
        self.code = 429
        self.assertEqual((await self.f._jupiter_ids(jup.URL, max_age=300))[2], "HTTP 429")
        self.assertEqual(_COOL[self.f.client]["api.jup.ag"], routes.time.monotonic() + 127)
        self.now += 100
        self.assertEqual((await self.f._jupiter_ids(jup.URL, max_age=300))[2], "busy")
        self.assertEqual(len(self.requests), 1)

    async def test_shared_backoff_also_applies_to_quotes(self):
        self.code = 403
        self.assertFalse((await self.f._market([]))[0])
        result = await routes.enrich_quotes(self.f.client, candidate(), PLAN)
        self.assertIn("cooldown", result.quote_status)
        self.assertFalse(result.quote_full)
        self.assertEqual(len(self.requests), 1)
