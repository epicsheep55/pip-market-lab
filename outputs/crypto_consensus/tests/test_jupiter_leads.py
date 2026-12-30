"""Offline tests for Jupiter discovery, with no wallet, key or live HTTP access."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from core.models import MAX_AGE
from data import jupiter_leads as jup
from data.discovery import SKIP
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL
from tests.test_actionable_rank import NOW, address, pool
from tests.test_migration import MINT, POOL, USDC_POOL


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def lead(mint=MINT, **changes):
    return dict({"id": mint, "launchpad": "pump.fun", "tokenProgram": TOKEN_2022,
                 "liquidity": 100_000, "updatedAt": stamp(NOW),
                 "stats5m": {"numBuys": 12, "numSells": 8, "buyVolume": 600,
                             "sellVolume": 400, "priceChange": 7}}, **changes)


def candidate(**kw):
    return pool(10, **dict({"mint": MINT, "pair": POOL, "dex_id": "pumpswap",
                            "volume_median_5m": None, "volume_windows": None}, **kw))


class LeadRules(unittest.TestCase):
    def test_accept_only_known_launches_valid_mints_and_finite_trade_activity(self):
        for program in TOKEN_PROGRAM, TOKEN_2022:
            self.assertEqual(jup.lead_ids([lead(tokenProgram=program)], NOW), (MINT,))
        rejected = [None, [], "text", {}, lead(5), lead("a"*31), lead("a"*45), lead("z"*44),
                    *(lead(m) for m in SKIP), lead(tokenProgram=None), lead(tokenProgram=[]),
                    lead(launchpad="another"), lead(stats5m=[]), lead(liquidity=24999),
                    lead(liquidity=float("inf")), lead(liquidity="100000"), lead(liquidity=True),
                    lead(updatedAt=stamp(NOW-301)), lead(updatedAt=stamp(NOW+1)),
                    lead(updatedAt="2023-12-24T03:00"), lead(updatedAt=[])]
        for bad in (dict(numSells=True), dict(numBuys=None), dict(numBuys=13.0),
                    dict(numSells=0), dict(numBuys=11), dict(buyVolume=599),
                    dict(sellVolume=float("nan")), dict(sellVolume=0), dict(buyVolume=True)):
            rejected.append(lead(stats5m=lead()["stats5m"] | bad))
        for item in rejected:
            with self.subTest(item=item):
                self.assertFalse(jup.lead_ids([item], NOW))
        for bad in (None, {}, "text", {"data":[lead()]}, [lead()] * 101):
            with self.assertRaises(ValueError):
                jup.lead_ids(bad, NOW)
        self.assertEqual(jup.lead_ids([], NOW), ())

    def test_suspicious_duplicate_never_chosen_and_provider_fields_never_retained(self):
        discard = [lead(), lead(launchpad="other"), lead()]
        self.assertEqual(jup.lead_ids([*discard, lead(address(20), dev="ignored")], NOW),
                         (address(20),))

    def test_chart_band_then_two_sided_buys_then_depth_without_capping_age(self):
        stats = lead()["stats5m"]
        high = lead(address(1), liquidity=250_000, stats5m=stats | {"priceChange":25.0001})
        few_buys = lead(address(2), stats5m=stats | {"numBuys":8,"numSells":12})
        shallow = lead(address(3), liquidity=25_000, stats5m=stats | {"priceChange":0})
        favored = lead(address(4), stats5m=stats | {"priceChange":25},
                       createdAt=stamp(NOW-366*86400))
        self.assertEqual(jup.lead_ids([high,few_buys,shallow,favored], NOW),
                         tuple(address(i) for i in (4,3,2,1)))


class Discovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now, self.tick = NOW, 1.
        self.enterContext(patch.object(jup, "time", SimpleNamespace(
            time=lambda:self.now, monotonic=lambda:self.tick)))
        self.adapter = jup.JupiterLeads()
        self.fetch = AsyncMock(return_value=([lead()],NOW,"OK"))

    def forward(self, n):
        self.now += n
        self.tick += n

    async def listed(self):
        return await self.adapter.discover(self.fetch, True)

    async def test_disabled_including_non_boolean_choices_never_calls(self):
        for enabled in (False,1,None,"true"):
            self.assertFalse((await self.adapter.discover(self.fetch, enabled)).ids)
        self.fetch.assert_not_awaited()
        self.assertTrue((await self.listed()).ids)
        self.assertFalse((await self.adapter.discover(self.fetch, False)).ids)
        self.assertFalse((await self.listed()).ids)
        self.fetch.assert_awaited_once_with(
            "https://api.jup.ag/tokens/v2/toptraded/5m?limit=100", max_age=300)

    async def test_one_fetch_per_window_including_concurrency_and_failures(self):
        self.fetch.side_effect = ValueError("credential-like private error")
        first, other = await asyncio.gather(self.listed(), self.listed())
        self.assertEqual((first.status,other.status), ("unavailable","unavailable"))
        self.fetch.assert_awaited_once()
        self.forward(299.99)
        self.assertFalse((await self.listed()).ids)
        self.fetch.assert_awaited_once()
        self.forward(.02)
        self.fetch.side_effect = TimeoutError()
        self.assertEqual((await self.listed()).status, "timeout")
        self.assertEqual(self.fetch.await_count,2)

    async def test_lingering_request_cannot_restore_a_disabled_source(self):
        begun, release = asyncio.Event(), asyncio.Event()
        async def held(*args,**kwargs):
            begun.set()
            await release.wait()
            return [lead()], NOW, "OK"
        self.fetch.side_effect = held
        pending = asyncio.create_task(self.listed())
        await begun.wait()
        self.assertFalse((await self.adapter.discover(self.fetch,False)).ids)
        release.set()
        self.assertFalse((await pending).ids)
        self.assertFalse((await self.listed()).ids)
        self.fetch.assert_awaited_once()

    async def test_expiry_uses_snapshot_age_and_both_clocks(self):
        self.fetch.return_value = ([lead()], NOW-290, "OK")
        listing = await self.listed()
        self.assertTrue(listing.current())
        self.tick += 10
        self.assertFalse(listing.current())
        self.assertEqual((await self.listed()).status, "expired")
        quotes = AsyncMock()
        self.assertEqual(await listing.reprice(quotes, set()), ({}, "expired"))
        quotes.assert_not_awaited()
        self.fetch.assert_awaited_once()
        self.tick += 290
        self.fetch.return_value = ([lead()], NOW, "OK")
        listing = await self.listed()
        self.now += 300
        self.assertFalse(listing.current())
        self.now = NOW-1
        self.assertFalse(listing.current())

    async def test_aging_or_broken_http_response_cannot_supply_a_listing(self):
        for stamp_value in (None, True, NOW+1, NOW-300, float("nan")):
            self.fetch.return_value = ([lead()],stamp_value,"cached")
            self.tick += 301
            self.assertFalse((await self.listed()).ids)
        self.fetch.return_value = ({"data":[lead()]}, NOW, "OK")
        self.tick += 301
        self.assertEqual((await self.listed()).status, "unavailable")

    async def test_exclude_previously_checked_ids_before_capping_one_batch(self):
        mints = [address(i) for i in range(1,101)]
        self.fetch.return_value = ([lead(m) for m in mints], NOW, "OK")
        listing = await self.listed()
        quotes = AsyncMock(return_value=({}, "provider text"))
        result,status = await listing.reprice(quotes,set(mints[:60]))
        self.assertEqual((result,status),({}, "0/30 matched"))
        quotes.assert_awaited_once_with(mints[60:90])
        self.assertEqual(await listing.reprice(quotes,set(mints)), ({}, "already covered"))
        quotes.assert_awaited_once()

    async def test_same_mint_canonical_native_pairs_no_other_values_pass_through(self):
        self.fetch.return_value = ([lead(usdPrice=80, dev="ignored", audit={"isSus":False},
                                         telegram="https://example.invalid", symbol="spoof")],NOW,"OK")
        listed = await self.listed()
        for pool_id, coin, age in ((POOL,WSOL,10),(USDC_POOL,USDC,100_000)):
            real = candidate(pair=pool_id, quote_mint=coin, age_minutes=age, symbol="DEX")
            quotes = AsyncMock(return_value=({MINT:real,address(1):candidate()}, "hidden"))
            matched, status = await listed.reprice(quotes,set())
            self.assertEqual(status,"1/1 matched")
            self.assertEqual(list(matched),[MINT])
            self.assertIs(matched[MINT], real)
            self.assertEqual((real.price,real.symbol,real.token_program,real.tg_link),(.03,"DEX","",""))
            self.assertIsNone(real.contract_safe)
            self.assertIsNone(real.migration_verified)
            self.assertIsNone(real.dev_at)
            self.assertIsNone(real.quote_at)

    async def test_never_substitute_a_thinner_pool_or_a_nonlive_candidate(self):
        listed = await self.listed()
        for kw in (dict(mint=address(1)),dict(pair=USDC_POOL),dict(quote_mint=USDC),
                   dict(quote_mint=address(55)), dict(dex_id="raydium"),dict(liquidity_usd=24999),
                   dict(observed_at=NOW+1),dict(observed_at=NOW-MAX_AGE-1),dict(source="mock"),
                   dict(age_minutes=9.99),dict(price=None),dict(volume_5m=0),dict(sells_5m=0),
                   dict(sells_5m=4),dict(buys_5m=True)):
            with self.subTest(kw=kw):
                quotes = AsyncMock(return_value=({MINT:candidate(**kw)}, "offline"))
                self.assertEqual(await listed.reprice(quotes,set()), ({}, "0/1 matched"))
                quotes.assert_awaited_once_with([MINT])

    async def test_each_cycle_reprices_and_rechecks_expiry_after_the_quote(self):
        listing = await self.listed()
        async def quote(ids):
            self.forward(150)
            return {MINT:candidate(observed_at=self.now,price=self.tick)},"offline"
        one, _ = await listing.reprice(quote, set())
        self.assertEqual(one[MINT].price,151)
        self.assertEqual(await listing.reprice(quote,set()),({},"expired"))

    async def test_lookups_fail_locally_and_propagate_cancellation(self):
        listed = await self.listed()
        for err, reason in ((ValueError("sensitive"), "quotes unavailable"),
                            (TimeoutError("sensitive"), "quote timeout")):
            self.assertEqual(await listed.reprice(AsyncMock(side_effect=err),set()),({},reason))
        with self.assertRaises(asyncio.CancelledError):
            await listed.reprice(AsyncMock(side_effect=asyncio.CancelledError), set())
        self.tick += 300
        self.fetch.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.listed()
        self.assertFalse((await self.listed()).ids)
        self.assertEqual(self.fetch.await_count, 2)
