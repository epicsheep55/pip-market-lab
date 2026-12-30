"""Offline validation for the optional Raydium USDC discovery path."""
import asyncio
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from data import direct_pools as direct, feeds
from data.discovery import SKIP
from live.routes import DEX_PROGRAM
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL
from tests.test_actionable_rank import NOW, address, pool
from tests.test_migration import MINT, POOL


def asset(mint):
    return {"chainId": 101, "address": mint, "programId": TOKEN_PROGRAM}


def row(i, **changes):
    return dict({"mintA": asset(address(i)), "mintB": asset(USDC), "id": address(10_000+i),
                 "programId": DEX_PROGRAM["Raydium CLMM"], "tvl": 50_000,
                 "day": {"volume": 1_000_000-i}}, **changes)


def payload(*rows):
    return {"success": True, "data": {"data": list(rows)}}


def dex(i, now=NOW, **changes):
    return dict({"chainId": "solana", "dexId": "raydium", "baseToken": {"address": address(i)},
                 "quoteToken": {"address": USDC}, "pairAddress": address(i+10_000),
                 "priceUsd": "0.032", "liquidity": {"usd": 30_000},
                 "pairCreatedAt": (now-3600)*1000, "volume": {"m5": 3000, "h1": 35000},
                 "txns": {"m5": {"buys": 19, "sells": 10}}, "priceChange": {"m5": 2}}, **changes)


class RaydiumLists(unittest.TestCase):
    def test_exact_program_chain_native_usdc_and_distinct_keys(self):
        for name in ("Raydium", "Raydium CP", "Raydium CLMM"):
            candidate = row(1, tvl=25_000, programId=DEX_PROGRAM[name],
                            mintA=asset(USDC), mintB=asset(address(1)))
            self.assertEqual(direct.direct_ids(payload(candidate)), ((address(1), address(10_001)),))
        bad = [None, {}, [], row(1, tvl=24_999), row(1, tvl=float("inf")), row(1, tvl="99999"),
               row(1, day={"volume": True}), row(1, day={"volume": 0}), row(1, day=None),
               row(1, id=USDC), row(1, id=address(1)), row(1, id="z"*44),
               row(1, mintA=asset("not a key")), row(1, mintB=asset(address(6))),
               row(1, programId=DEX_PROGRAM["Pump.fun Amm"]), row(1, programId=[]),
               row(1, mintB=dict(asset(USDC), chainId=1)), row(1, mintA=dict(asset(address(1)), chainId=True)),
               row(1, mintA=dict(asset(address(1)), programId=TOKEN_2022)),
               *(row(1, mintA=asset(m)) for m in SKIP)]
        self.assertFalse(direct.direct_ids(payload(*bad)))
        for document in (None, {}, [], {"success": 1, "data": {"data": [row(1)]}},
                         {"success": True, "data": {"data": {}}}):
            with self.assertRaises(ValueError):
                direct.direct_ids(document)

    def test_deepest_unique_pool_per_mint_and_prior_volume_order_with_bounds(self):
        rows = [row(1, day={"volume": 90}), row(1, tvl=60_000, id=address(300), day={"volume": 5}),
                row(2, day={"volume": 7}), row(3), row(4, id=address(10_003))]
        self.assertEqual(direct.direct_ids(payload(*rows)),
                         ((address(2), address(10_002)), (address(1), address(300))))
        bounded = direct.direct_ids(payload(*(row(i) for i in range(60, 0, -1)),
                                             row(70, day={"volume": 10_000_000})))
        self.assertEqual([mint for mint, _ in bounded], [address(i) for i in range(1, 31)])

    def test_extra_listings_fill_only_spare_slots_and_stop_after_row_120(self):
        primary = [row(i) for i in range(1, 28)]
        later = [row(i, day={"volume": 10_000_000-i}) for i in range(70, 75)]
        first, second = direct.pool_groups(payload(*primary, *([None]*33), *later))
        self.assertEqual(len(first), 27)
        self.assertEqual([m for m, _ in second], [address(i) for i in range(70, 73)])
        self.assertEqual(direct.direct_ids(payload(*([None]*120), row(9))), ())

    def test_ambiguous_extra_pool_is_rejected_and_secondary_mint_never_replaces_primary(self):
        first, second = direct.pool_groups(payload(row(1), row(2), *([None]*58),
                    row(1, tvl=20_000_000, id=address(321)),
                    row(7, id=address(10_002)), row(8), row(8)))
        self.assertEqual(first, ((address(1),address(10_001)),))
        self.assertEqual(second, ((address(8),address(10_008)),))

    def test_high_daily_volume_cannot_displace_a_measured_pump_pool_surge(self):
        warm = [pool(i, quote_mint=USDC, volume_median_5m=None, volume_windows=1,
                     volume_5m=50_000, age_minutes=50) for i in range(1, 31)]
        pump = pool(31, mint=MINT, pair=POOL, dex_id="pumpswap")
        retry = (warm[-1].mint, warm[-1].pair)
        with patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)):
            for tick in range(1, 8):
                picks = feeds._shortlist([*warm, pump], 3, tick, {}, rechecks=(retry,))
                self.assertEqual(picks[:2], [pump, warm[-1]])

    def test_full_direct_page_keeps_a_fair_exploration_slot_for_an_unseen_mature_pump(self):
        page = [pool(i, quote_mint=USDC, volume_median_5m=None, volume_windows=1,
                     volume_5m=50_000, age_minutes=50) for i in range(1, 31)]
        pump = pool(31, mint=MINT, pair=POOL, dex_id="pumpswap", volume_5m=1100)
        seen = {}
        with patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)):
            feeds._shortlist([*page, pump], 3, 1, seen)
            picks = feeds._shortlist([*page, pump], 3, 2, seen)
            self.assertIn(pump, picks)
            # Recent coverage yields back to unreviewed eligible pools.
            self.assertNotIn(pump, feeds._shortlist([*page, pump], 3, 4, seen))


class RaydiumDiscovery(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.providers, self.batches, self.profiles = [], [], []
        self.ray, self.headers, self.code = payload(row(1)), {}, 200
        self.dex = {address(1): [dex(1)]}
        self.quote_latency = 0
        clock = SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now-NOW)
        self.enterContext(patch.object(feeds, "time", clock))
        self.enterContext(patch.object(direct, "time", clock))
        self.enterContext(patch.object(feeds, "market_context", AsyncMock(return_value=feeds.PublicContext())))
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(httpx.MockTransport(self.respond)))
        self.market._gecko = AsyncMock(return_value=({}, "fixture"))

        async def discovery(kind):
            return (self.profiles if kind == "profiles" else []), "fixture"

        self.market._discover = discovery

    def respond(self, req):
        self.assertEqual(req.method, "GET")
        self.assertNotIn("authorization", req.headers)
        if req.url.host == "api-v3.raydium.io":
            self.assertEqual(str(req.url), direct.URL)
            self.assertEqual(req.url.params["mint1"], USDC)
            self.assertEqual(req.url.params["pageSize"], "120")
            self.providers.append(str(req.url))
            return httpx.Response(self.code, json=self.ray, headers=self.headers)
        self.assertEqual(req.url.host, "api.dexscreener.com")
        self.assertTrue(req.url.path.startswith("/tokens/v1/solana/"))
        batch = req.url.path.split("/")[-1].split(",")
        self.batches.append(batch)
        self.now += self.quote_latency
        result = [pair for mint in batch for pair in self.dex.get(mint, [])]
        return httpx.Response(200, json=result)

    async def test_disabled_by_default_and_held_repricing_never_reads_listing(self):
        quotes, status = await self.market._market([])
        self.assertFalse(quotes)
        self.assertNotIn("Raydium USDC", status)
        self.market.direct_enabled = True
        self.assertEqual((await self.market.reprice([address(1)])).marks, {address(1): .032})
        self.assertFalse(self.providers)
        self.assertEqual(self.batches, [[address(1)]])

    async def test_only_ids_survive_cache_and_fresh_dex_fields_are_independent(self):
        self.market.direct_enabled = True
        self.ray = payload(row(1, price=99, tvl=10_000_000, burnPercent=100, launchMigratePool=True))
        quotes, status = await self.market._market([])
        self.assertIn("Raydium USDC 1/1 matched", status)
        first = quotes[address(1)]
        self.assertEqual((first.price, first.liquidity_usd), (.032, 30_000))
        self.assertIsNone(first.lp_locked_pct)
        self.assertIsNone(first.contract_safe)
        self.assertIsNone(first.migration_verified)
        self.assertEqual(first.token_program, "")
        self.assertFalse(self.market._watched)
        self.now += 299
        self.dex[address(1)] = [dex(1, self.now, priceUsd=.08)]
        self.assertEqual((await self.market._market([]))[0][address(1)].price, .08)
        self.assertEqual(len(self.providers), 1)
        self.now += 1
        self.code = 503
        self.assertFalse((await self.market._market([]))[0])
        self.now += 120
        self.assertFalse((await self.market._market([]))[0])
        self.assertEqual(len(self.providers), 2)
        self.assertEqual(len(self.batches), 2)
        self.assertFalse(self.market._direct._listing.ids)

    async def test_upstream_age_counts_and_expiry_during_dex_lookup_rejects_result(self):
        self.market.direct_enabled = True
        self.headers = {"Age": "298"}
        self.quote_latency = 3
        quotes, status = await self.market._market([])
        self.assertFalse(quotes)
        self.assertIn("Raydium USDC expired", status)
        self.assertFalse((await self.market._market([]))[0])
        self.assertEqual((len(self.providers), len(self.batches)), (1, 1))
        self.now = NOW+300
        self.headers = {"Age": "300"}
        self.assertFalse((await self.market._market([]))[0])
        self.assertEqual((len(self.providers), len(self.batches)), (2, 1))

    async def test_wrong_pair_quote_network_or_venue_and_thin_deepest_pool_all_fail_closed(self):
        self.market.direct_enabled = True
        self.ray = payload(*(row(i) for i in range(1, 8)))
        self.dex.update({address(2): [dex(2), dex(2, pairAddress=address(666),liquidity={"usd": 40_000})],
                         address(3): [dex(3, quoteToken={"address": WSOL})],
                         address(4): [dex(4, dexId="pumpswap")],
                         address(5): [dex(5, chainId="ethereum")],
                         address(6): [dex(6, liquidity={"usd": 24_999})],
                         address(7): [dex(7, baseToken={"address": address(70)})]})
        result, status = await self.market._market([])
        self.assertEqual(set(result), {address(1)})
        self.assertIn("Raydium USDC 1/7 matched", status)

    async def test_existing_discovery_and_watch_keep_their_pool_held_and_duplicates_are_excluded(self):
        self.market.direct_enabled = True
        self.ray = payload(row(1, id=address(999)), row(2), row(3), row(4), row(4))
        self.profiles = [address(1), address(2)]
        self.dex.update({address(2): [dex(2)], address(3): [dex(3)], address(4): [dex(4)]})
        result, _ = await self.market._market([address(3)])
        self.assertEqual(set(result), {address(1), address(2), address(4)})
        self.assertEqual(result[address(1)].pair, address(10_001))
        self.assertEqual(self.batches, [[address(1), address(2)], [address(4)]])
        self.batches.clear()
        self.now += 60
        self.profiles = [address(1)]
        result, _ = await self.market._market([address(3)])
        self.assertEqual(set(result), {address(1), address(2), address(4)})
        self.assertEqual(self.batches, [[address(1)], [address(2)], [address(4)]])
        self.assertNotIn(address(4), self.market._watched)

    async def test_full_list_adds_at_most_one_independent_batch_of_30(self):
        self.market.direct_enabled = True
        self.profiles = [address(i) for i in range(100, 130)]
        self.ray = payload(*(row(i) for i in range(1, 61)))
        self.dex = {address(i): [dex(i)] for i in range(1, 160)}
        await self.market._market([])
        self.assertEqual(list(map(len, self.batches)), [30, 30])
        self.now += 60
        self.batches.clear()
        self.profiles = [address(i) for i in range(130, 160)]
        result, status = await self.market._market([])
        self.assertEqual(list(map(len, self.batches)), [30, 30, 30])
        self.assertEqual(len(result), 90)
        self.assertIn("30/30 watch quotes", status)
        self.assertIn("Raydium USDC 30/30 matched", status)

    async def test_extra_usdc_slots_preserve_ordinary_quotes_and_held_exclusions(self):
        self.market.direct_enabled = True
        self.ray = payload(row(1), *([None]*59), row(2), row(3), row(4))
        self.profiles = [address(2)]
        self.dex = {address(i): [dex(i)] for i in range(1,5)}
        result, _ = await self.market._market([address(3)])
        self.assertEqual(set(result), {address(1), address(2), address(4)})
        self.assertEqual(self.batches, [[address(2)], [address(1), address(4)]])
        self.assertEqual(len(self.providers), 1)

    async def test_duplicate_leads_and_held_assets_release_spare_places_before_the_cap(self):
        self.market.direct_enabled = True
        self.ray = payload(*(row(i) for i in range(1, 46)))
        self.profiles = [address(1), address(3)]
        self.dex = {address(i): [dex(i)] for i in range(1, 46)}
        result, _ = await self.market._market([address(2)])
        self.assertEqual(len(self.providers), 1)
        self.assertEqual(self.batches, [self.profiles, [address(i) for i in range(4, 34)]])
        self.assertEqual(len(result), 32)
        self.assertNotIn(address(2), result)

    async def test_overflow_respects_jupiter_and_independent_flow_reservations(self):
        self.market.direct_enabled = True
        self.ray = payload(*(row(i) for i in range(1, 41)))
        self.profiles = [address(1), address(2)]
        self.market._flow_mints = lambda *args: (address(31),)
        alternative = SimpleNamespace(ids=(address(32),), current=lambda: True,
                                      reprice=AsyncMock(return_value=({}, "independent")))
        with patch.object(self.market._popular, "discover", AsyncMock(return_value=alternative)):
            await self.market._market([])
        self.assertEqual(len(self.providers), 1)
        self.assertNotIn(address(32), alternative.reprice.await_args.args[1])
        self.assertEqual(self.batches[-1], [address(i) for i in (*range(3, 31), 33, 34)])
        self.assertEqual(sum(batch.count(address(31)) for batch in self.batches), 1)

    async def test_secondary_pool_gives_priority_to_a_jupiter_or_flow_lookup(self):
        self.market.direct_enabled = True
        self.ray = payload(row(1), *([None]*59), row(2), row(3), row(4))
        self.dex = {address(i): [dex(i)] for i in range(1, 5)}
        self.market._flow_mints = lambda *args: (address(4),)
        alternative = SimpleNamespace(ids=(address(3),), current=lambda: True,
                                  reprice=AsyncMock(return_value=({}, "independent")))
        with patch.object(self.market._popular, "discover", AsyncMock(return_value=alternative)):
            await self.market._market([])
        self.assertEqual(self.batches, [[address(4)], [address(1), address(2)]])
        self.assertNotIn(address(3), alternative.reprice.await_args.args[1])

    async def test_extra_only_listing_gets_cached_and_never_uses_a_wrong_pool(self):
        self.market.direct_enabled = True
        self.ray = payload(*([None]*60),row(1),row(2,id=address(55)))
        self.dex[address(2)] = [dex(2)]
        for _ in range(2):
            result,_ = await self.market._market([])
            self.assertEqual(set(result), {address(1)})
            self.now += 30
        self.assertEqual(len(self.providers),1)
        self.assertEqual(len(self.batches),2)

    async def test_optional_provider_and_quote_failures_do_not_interrupt_normal_discovery(self):
        self.market.direct_enabled = True
        self.profiles = [address(2)]
        self.dex[address(2)] = [dex(2)]
        self.ray = {"success": False, "data": {"data": [row(1)]}}
        self.assertEqual(set((await self.market._market([]))[0]), {address(2)})
        self.now += 300
        self.ray = payload(row(1))
        normal = self.market._quotes

        async def failure(mints):
            if address(1) in mints:
                raise ValueError("private error detail")
            return await normal(mints)

        self.market._quotes = failure
        result, status = await self.market._market([])
        self.assertEqual(set(result), {address(2)})
        self.assertNotIn("private", status)
        self.assertIn("quotes unavailable", status)

    async def test_discovery_parallel_with_profiles_and_failure_respects_five_minute_cap(self):
        self.market.direct_enabled = True
        started = asyncio.Event()
        waiting = asyncio.Event()
        calls = []

        async def blocked(url, *, max_age):
            calls.append((url, max_age))
            started.set()
            await waiting.wait()

        async def profile(_):
            await asyncio.wait_for(started.wait(), .5)
            return [], "test"

        self.market._fetch = blocked
        self.market._discover = profile
        with patch.object(direct, "_TIMEOUT", .05):
            result, status = await self.market._market([])
            self.assertFalse(result)
            self.assertIn("Raydium USDC timeout", status)
            self.now += 299
            self.assertFalse((await self.market._market([]))[0])
            self.assertEqual(calls, [(direct.URL, 300)])

    async def test_untrusted_repricing_cannot_promote_stale_future_mock_or_unrequested_rows(self):
        listing = direct.Listing(tuple((address(i), address(10_000+i)) for i in range(1, 6)),
                                 NOW, 300)
        candidates = [pool(i, quote_mint=USDC) for i in range(1, 7)]
        returned = {address(1): replace(candidates[0], observed_at=NOW-121),
                    address(2): replace(candidates[1], observed_at=NOW+1),
                    address(3): replace(candidates[2], source="mock"),
                    address(4): replace(candidates[3], mint=address(9)),
                    address(5): candidates[4], address(6): candidates[5]}
        result, _ = await listing.reprice(AsyncMock(return_value=(returned, "fixture")), set())
        self.assertEqual(result, {address(5): candidates[4]})
