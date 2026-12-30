"""Offline scheduling tests. A better discovery lead still needs every live check."""
from dataclasses import fields, replace
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from solders.pubkey import Pubkey

from agents.market import volume_signal
from core.models import Candidate, MAX_AGE
from data import feeds
from data.migration import canonical_pump_address
from data.review_memory import LastReview
from live.tokens import USDC, WSOL
from tests.test_migration import MINT, POOL, USDC_POOL

NOW = 1_800_000_000


def address(i):
    return str(Pubkey.from_bytes(i.to_bytes(32, "little")))


def pool(i, **changes):
    c = Candidate(address(i), "TOK", .03, NOW, pair=address(10_000+i), dex_id="raydium",
                  quote_mint=WSOL, age_minutes=1800, liquidity_usd=25_000, change_5m=1,
                  buys_5m=13, sells_5m=12, volume_5m=1500, volume_1h=100_000,
                  volume_median_5m=1000, volume_windows=3)
    return replace(c, **changes)


class FeeRoom(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)))
        self.ready = pool(1, mint=MINT, pair=POOL, dex_id="pumpswap", price=.002,
                          closes=(.00192,.00195,.002), liquidity_usd=110_000)
        self.expensive = pool(2, price=.001, volume_5m=3000, closes=(.00097,.00099,.001),
                              liquidity_usd=180_000)

    def test_fee_rank_is_specific_to_verified_address_price_units_and_depth(self):
        self.assertTrue(feeds.fee_room(self.ready, 60))
        for value in (None, False, float("nan"), 0., "60", 70., -1):
            self.assertFalse(feeds.fee_room(self.ready, value))
        for change in (dict(liquidity_usd=99999), dict(price=.0016), dict(pair=USDC_POOL),
                       dict(mint=address(11)), dict(quote_mint=USDC), dict(dex_id="raydium")):
            self.assertFalse(feeds.fee_room(replace(self.ready, **change), 60.))

    def test_ranking_requires_funded_search_and_strong_chart_and_preserves_flow(self):
        def winner(a, b, armed=True, price=60):
            return feeds._shortlist([a,b],1,2,{},funded_search=armed,sol_price=price)[0]
        self.assertEqual(winner(self.ready,self.expensive), self.ready)
        self.assertEqual(winner(self.ready,self.expensive,False), self.expensive)
        self.assertEqual(winner(self.ready,self.expensive,price=None), self.expensive)
        for change in (dict(observed_at=NOW-122), dict(volume_windows=1), dict(closes=()),
                       dict(change_5m=-1), dict(buys_5m=5), dict(dex_id="wrong")):
            self.assertEqual(winner(replace(self.ready, **change),self.expensive), self.expensive)
        self.assertIsNone(self.ready.impact_pct)
        self.assertIsNone(self.ready.migration_verified)

    def test_research_slot_leaves_leader_retry_and_measured_surge_intact(self):
        c = replace(self.ready, volume_median_5m=1500)
        young = pool(20, age_minutes=22, volume_median_5m=1600)
        other = pool(21, age_minutes=35, volume_median_5m=1600)
        def choose(cycle=2, seen=None, rechecks=(), change=other):
            return feeds._shortlist([c,young,self.expensive,change],3,cycle,seen or {},
                            funded_search=True,sol_price=60.,rechecks=rechecks)
        self.assertEqual(choose()[:2], [self.expensive,c])
        self.assertEqual(choose(3)[1],young)
        self.assertEqual(choose(seen={c.mint:1})[1],young)
        self.assertEqual(choose(rechecks=((other.mint,other.pair),))[1],other)
        surge = replace(other, volume_median_5m=990)
        self.assertEqual(choose(change=surge)[1],surge)


class EntryPriority(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)))

    def test_same_pool_surge_gets_a_slot_every_scan_without_starving_issuer_or_exploration(self):
        steady = [pool(i, volume_median_5m=1400, age_minutes=40 if i % 2 else 2000,
                       volume_5m=2000-i) for i in range(1, 10)]
        lead, issuer = pool(20), steady[-2]
        due = ((issuer.mint, issuer.pair),)
        seen, covered = {}, set()
        for tick in range(1, 21):
            picks = feeds._shortlist([*steady, lead], 3, tick, seen, rechecks=due)
            self.assertEqual(picks[:2], [lead, issuer])
            self.assertEqual(len({c.mint for c in picks}), 3)
            covered.update(c.mint for c in picks)
        self.assertEqual(covered, {c.mint for c in [*steady, lead]})
        self.assertFalse(volume_signal(lead))
        self.assertIsNone(lead.migration_verified)
        self.assertIsNone(lead.quote_at)

    def test_canonical_pool_is_only_an_address_hint(self):
        pump = pool(1, dex_id="pumpswap", mint=MINT, pair=POOL)
        self.assertIs(canonical_pump_address(pump), True)
        self.assertIs(canonical_pump_address(replace(pump, quote_mint=USDC)), False)
        self.assertIs(canonical_pump_address(replace(pump, quote_mint=USDC, pair=USDC_POOL)), True)
        for c in (pool(2), replace(pump, mint="invalid"), replace(pump, quote_mint=address(82))):
            self.assertIsNone(canonical_pump_address(c))
        wrong = pool(8, dex_id="pumpswap", volume_5m=100_000, age_minutes=35)
        self.assertIs(canonical_pump_address(wrong), False)
        self.assertEqual(feeds._shortlist([wrong, pump], 1, 2, {}), [pump])
        self.assertIsNone(pump.migration_verified)
        self.assertIsNone(pump.migration_at)

    def test_direct_pair_breaks_a_tie_but_does_not_outrank_a_measured_spike(self):
        direct = pool(2, quote_mint=USDC)
        bridge = pool(1)
        self.assertEqual(feeds._shortlist([bridge, direct], 1, 2, {}), [direct])
        steady = replace(direct, volume_median_5m=1500)
        self.assertEqual(feeds._shortlist([steady, bridge], 1, 2, {}), [bridge])

    def test_busy_but_unusable_leads_cannot_displace_compatible_alternatives(self):
        good = [pool(i, volume_median_5m=None, volume_windows=1) for i in range(1, 5)]
        noisy = pool(9, volume_5m=100_000, age_minutes=45)
        for changes in (dict(source="mock"), dict(observed_at=NOW+1),
                        dict(observed_at=NOW-MAX_AGE-1), dict(liquidity_usd=24_999),
                        dict(buys_5m=0), dict(sells_5m=0), dict(dex_id="other"),
                        dict(quote_mint=address(999)), dict(dex_id="pumpswap"),
                        dict(change_5m=-1), dict(change_5m=26), dict(change_5m=None)):
            bad = replace(noisy, **changes)
            with self.subTest(**changes):
                for tick in (1, 2):
                    self.assertNotIn(bad, feeds._shortlist([bad, *good], 3, tick, {}))

    def test_mature_non_surge_rejections_yield_to_fresh_alternatives(self):
        candidates = [pool(i, volume_5m=1400) for i in range(1, 7)]
        first = candidates[0]
        key = first.mint, first.pair
        memory = {key: LastReview(NOW-30, "ownership or lock", first.price, first.volume_5m,
                                  first.liquidity_usd, first.dex_id, first.quote_mint, True)}
        self.assertFalse(feeds._rank(first)[1])
        self.assertFalse(feeds._flow_lead(first, NOW))
        result, delayed = feeds._rotate(candidates, 3, memory, (), NOW)
        self.assertEqual((len(result), delayed), (3, 1))
        self.assertNotIn(first, result)
        self.assertIn(first, feeds._rotate(candidates, 3, memory, (key,), NOW)[0])
        changed = replace(first, quote_mint=USDC)
        self.assertIn(changed, feeds._rotate([changed, *candidates[1:]], 3, memory, (), NOW)[0])


class WatchQuotes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: self.now)))
        self.enterContext(patch.object(feeds, "market_context", AsyncMock(return_value=feeds.PublicContext())))
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(
            httpx.MockTransport(lambda _: self.fail("unexpected network request"))))
        self.market._gecko = AsyncMock(return_value=({}, "offline"))
        self.listed, self.current, self.calls = [], {}, []
        self.discovery_delay = 0

        async def discover(source):
            if source == "profiles":
                self.now += self.discovery_delay
            return (self.listed if source == "profiles" else []), "fixture"

        async def quote(mints):
            self.calls.append(list(mints))
            return {m: self.current[m] for m in mints if m in self.current}, "fixture"

        self.market._discover = discover
        self.market._quotes = quote

    async def refresh(self, listed, *coins, held=()):
        self.listed = [c.mint for c in listed]
        self.current = {c.mint: c for c in (*listed, *coins)}
        self.calls.clear()
        return (await self.market._market(held))[0]

    async def test_fresh_only_no_replay_no_renewal_on_watch_and_no_held_requests(self):
        c, held = pool(1), pool(2)
        await self.refresh([c, held, pool(3, mint=WSOL), pool(4, mint=USDC)])
        self.assertEqual(set(self.market._watched), {c.mint, held.mint})
        self.assertEqual({f.name for f in fields(self.market._watched[c.mint])},
                         {"identity", "listed_at", "latest_at", "checked_at", "warming_only"})
        self.assertIs(self.market._watched[c.mint].warming_only, False)
        self.now += 29
        self.assertEqual(await self.refresh([], held=[held.mint]), {})
        self.assertEqual(self.calls, [])
        self.now += 1
        self.assertEqual(await self.refresh([], c), {})  # Same timestamp as last discovery.
        self.assertEqual(self.calls, [[c.mint]])
        self.now += 30
        self.assertEqual(await self.refresh([]), {})  # Empty DEX response.
        self.now += 30
        fresh = replace(c, observed_at=self.now, price=.08)
        self.assertEqual(await self.refresh([], fresh), {c.mint: fresh})
        self.assertEqual(self.market._watched[c.mint].listed_at, NOW)
        self.now = NOW + 1500
        self.assertEqual(await self.refresh([], replace(c, observed_at=self.now)), {})
        self.assertFalse(self.calls)
        self.assertFalse(self.market._watched)

    async def test_pair_venue_quote_source_and_liquidity_loss_invalidate_watch(self):
        changes = [dict(pair=address(9999)), dict(dex_id="pumpswap"), dict(quote_mint=USDC),
                   dict(source="mock"), dict(observed_at=NOW+100), dict(observed_at=NOW-200),
                   dict(liquidity_usd=24_999), dict(sells_5m=0)]
        coins = [pool(i+1) for i in range(len(changes))]
        await self.refresh(coins)
        self.now += 60
        altered = [replace(c, **dict({"observed_at": self.now}, **kw)) for c, kw in zip(coins, changes)]
        self.assertEqual(await self.refresh([], *altered), {})
        self.assertFalse(self.market._watched)

    async def test_discovery_overlap_never_duplicates_and_only_valid_directional_quotes_enter(self):
        good = pool(1)
        others = [pool(2, source="mock"), pool(3, dex_id="pumpswap"), pool(4, age_minutes=9),
                  pool(5, buys_5m=2), pool(6, mint="z"*44), pool(7, change_5m=-1),
                  pool(8, sells_5m=None), pool(9, price=0), pool(10, volume_5m=999)]
        await self.refresh([good, *others])
        self.assertEqual(set(self.market._watched), {good.mint})
        self.now += 60
        changed = replace(good, pair=address(500), observed_at=self.now)
        self.assertEqual(await self.refresh([changed]), {changed.mint: changed})
        self.assertEqual(self.calls, [[good.mint]])
        self.assertEqual(self.market._watched[good.mint].identity[0], changed.pair)
        self.now += 60
        self.assertFalse(await self.refresh([], replace(good, observed_at=self.now)))
        self.assertFalse(self.market._watched)

    async def test_scan_pacing_uses_start_times_while_freshness_uses_actual_observation(self):
        for tick, delay in enumerate((4, 2, 1, 5, 3, 0)):
            self.now = NOW + 30*tick
            self.discovery_delay = delay
            c = pool(1, observed_at=self.now + delay)
            result = await self.refresh([c]) if not tick else await self.refresh([], c)
            self.assertEqual(result.get(c.mint), c)
            self.assertEqual(self.calls, [[c.mint]])
        self.now += 30
        self.discovery_delay = 4
        stale = replace(c, observed_at=self.now - MAX_AGE)
        self.assertFalse(await self.refresh([], stale))

    async def test_cadence_starts_before_profile_refresh_and_is_consumed_only_once(self):
        for tick in range(12):
            self.market.scan_epoch = NOW + tick * 30
            self.now = self.market.scan_epoch + (.1 if tick % 2 else .02)
            c = pool(1, observed_at=self.now)
            result = await self.refresh([c]) if not tick else await self.refresh([], c)
            self.assertEqual(result[c.mint], c)
            self.assertEqual(self.calls, [[c.mint]])
            self.assertIsNone(self.market.scan_epoch)

    async def test_only_scheduled_omissions_are_idle_and_only_for_the_exact_pool(self):
        coins = [pool(i+1) for i in range(31)]
        # Discovery admits at most 30 new watches at once.
        await self.refresh(coins[:30])
        self.now += 3
        await self.refresh(coins[30:])
        self.assertEqual(len(self.market._watched), 31)
        self.now += 30
        await self.refresh([])
        self.assertEqual(len(self.calls[0]), 30)
        self.assertEqual(len(self.market.resting_pools), 1)
        rest, = self.market.resting_pools
        c, = [c for c in coins if c.mint not in self.calls[0]]
        self.assertEqual(rest, (c.mint, c.pair, c.dex_id, c.quote_mint))
        self.now += 30
        await self.refresh([], held=[c.mint])
        self.assertFalse(self.market.resting_pools)

    async def test_stale_replays_cannot_add_to_historical_windows_or_reopen_an_expired_watch(self):
        c = pool(1, volume_windows=None, volume_median_5m=None)
        for lag in (0, 300, 600):
            self.now = NOW+lag
            tick = replace(c, observed_at=self.now)
            await self.refresh([tick])
            feeds.record_volume(self.market.client, tick, self.now)
        self.now = NOW+2401
        self.assertFalse(await self.refresh([], tick))
        self.assertFalse(self.calls)
        self.assertIsNone(feeds.record_volume(self.market.client, tick, self.now)["volume_windows"])
        # Historical intervals remain valid for up to an hour. A duplicate
        # timestamp cannot become a fourth window or renew the older ones.
        for lag, count in ((2401, 3), (2401, 3), (3601, 2)):
            self.now = NOW+lag
            current = replace(c, observed_at=self.now)
            self.assertEqual(feeds.record_volume(self.market.client, current, self.now)["volume_windows"],
                             count)

    async def _turnover(self, cadence, start):
        # A new page every cycle with no overlap. Previous pages still need a new
        # quote each time and the full 3 earlier non-overlapping 5m windows.
        first_page = set()
        seen = {}
        ready = {}
        for lag in range(0, 1500, cadence):
            tick = lag // cadence
            self.now = start + lag
            page = [pool(i+1+tick*30, observed_at=self.now, volume_windows=None,
                         volume_median_5m=None) for i in range(30)]
            if not tick:
                first_page.update(c.mint for c in page)
            retained = [replace(seen[m], observed_at=self.now)
                        for m in self.market._watched if m in seen]
            snapshots = await self.refresh(page, *retained)
            self.assertLessEqual(len(self.market._watched), 90)
            self.assertLessEqual(len(self.calls), 2)
            self.assertTrue(all(len(batch) <= 30 for batch in self.calls))
            self.assertEqual(len({m for call in self.calls for m in call}), sum(map(len, self.calls)))
            for mint, c in snapshots.items():
                if mint in seen:
                    self.assertLessEqual(c.observed_at - seen[mint].observed_at, 300)
                seen[mint] = c
                result = feeds.record_volume(self.market.client, c, self.now)
                if result["volume_median_5m"]:
                    self.assertGreaterEqual(lag, 900)
                    ready.setdefault(mint, lag)
        self.assertEqual(len(self.market._watched), 90)
        self.assertTrue(first_page.issubset(ready))
        self.assertEqual(set(ready), set(self.market._watched))
        return min(ready.values()), max(ready.values())

    async def test_rapid_turnover_builds_real_windows_with_one_extra_batch_and_bounded_memory(self):
        fast = await self._turnover(30, NOW)
        normal = await self._turnover(60, NOW+7200)
        slower = await self._turnover(69, NOW+14400)
        # Elapsed time until the first and last of the same 90 pools have
        # three separate historical windows, with no provider failures.
        self.assertEqual(fast, (1020, 1140))
        self.assertEqual(normal, (1080, 1200))
        self.assertEqual(slower, (1242, 1380))
