"""Offline discovery order only. No account, external data or order submission."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from solders.pubkey import Pubkey

from agents.market import volume_signal
from core.models import Candidate, MAX_AGE
from data import feeds
from data.review_memory import LastReview
from live.tokens import USDC, WSOL

NOW = 1_800_000_000


def quote(i, **changes):
    def address(n):
        return str(Pubkey.from_bytes(bytes([n]) * 32))

    c = Candidate(address(i), "TEST", 1, NOW, pair=address(i + 100),
                  dex_id="pumpswap", quote_mint=WSOL, age_minutes=1800,
                  liquidity_usd=25_000, volume_5m=1500, volume_1h=100_000,
                  buys_5m=13, sells_5m=12, change_5m=0,
                  volume_windows=3, volume_median_5m=1000)
    return replace(c, **changes)


def ordinary(i):
    return quote(i, age_minutes=100-i, volume_5m=20_000-i*1000,
                 volume_median_5m=None, volume_windows=0)


class DiscoveryPriority(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)))

    def test_priority_does_not_supply_wallet_flow_or_a_volume_vote(self):
        c = quote(1)
        self.assertTrue(feeds._flow_lead(c, NOW))
        self.assertFalse(volume_signal(c))
        self.assertFalse(feeds._rank(c)[1])  # Hourly heuristic misses this mature pool.
        self.assertTrue(feeds._flow_lead(quote(1, quote_mint=USDC, dex_id="raydium",
                                             buys_5m=17, sells_5m=3, age_minutes=20,
                                             change_5m=25, observed_at=NOW-MAX_AGE), NOW))

    def test_cold_research_yields_to_a_measured_surge(self):
        regular=[replace(ordinary(i),buys_5m=1) for i in range(1,5)]
        # Keep this candidate out of the independent youngest-launch slot.
        cold=replace(ordinary(7),age_minutes=1400,quote_mint=USDC)
        ready=quote(8)
        self.assertIn(cold,feeds._shortlist([*regular,cold],3,1,{}))
        self.assertNotIn(cold,feeds._shortlist([*regular,cold,ready],3,1,{}))
        self.assertIs(feeds._shortlist([*regular,cold,ready],3,1,{})[-1],ready)
        self.assertFalse(volume_signal(cold))
        for change in (dict(volume_windows=None), dict(volume_windows=3), dict(buys_5m=0),
                       dict(source="mock"),dict(change_5m=-1),dict(volume_median_5m=100)):
            self.assertFalse(feeds._warming_lead(replace(cold,**change),NOW))

    def test_overlapping_discovery_lists_and_verified_quiet_slots_preserve_active_leads(self):
        base=tuple(quote(i).mint for i in range(1,31))
        add=tuple(quote(i).mint for i in range(41,45))
        profile=feeds.PublicContext(base[:26]+add,baseline=base)
        self.assertEqual(feeds._context_ids(profile,set(),{},NOW),list(base))
        overlap=set(base[:2])
        self.assertEqual(feeds._context_ids(profile,overlap,{},NOW),[*base[2:],*add[:2]])
        sample=[quote(26,volume_5m=0,buys_5m=0,sells_5m=0),
                quote(28,volume_5m=None,buys_5m=0,sells_5m=0),
                quote(29,volume_5m=500),quote(30)]
        quiet=feeds._update_quiet({},profile,{c.mint:c for c in sample},NOW)
        ids=feeds._context_ids(profile,overlap,quiet,NOW)
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(len(ids),30)
        self.assertTrue(set(add).issubset(ids))
        self.assertTrue(set(base[-2:]).issubset(ids))
        self.assertEqual(feeds._context_ids(profile,set(),quiet,NOW+301),list(base))
        renewed={c.mint:c for c in (quote(26),quote(28))}
        self.assertFalse(feeds._update_quiet(quiet,profile,renewed,NOW))
        self.assertEqual(feeds._context_ids(profile,set(),{base[-1]:NOW+3},NOW),list(base))

    def test_missing_unusable_or_weak_evidence_has_no_special_priority(self):
        for changes in (dict(source="mock"), dict(mint=""), dict(pair=quote(1).mint),
                        dict(observed_at=NOW+1), dict(observed_at=NOW-MAX_AGE-1),
                        dict(quote_mint=quote(3).mint), dict(dex_id="other"),
                        dict(liquidity_usd=24_999), dict(price=0), dict(age_minutes=19.99),
                        dict(change_5m=-.01), dict(change_5m=25.01), dict(change_5m=None),
                        dict(buys_5m=12), dict(buys_5m=18, sells_5m=2),
                        dict(buys_5m=10, sells_5m=9), dict(sells_5m=None),
                        dict(volume_5m=1499), dict(volume_5m=999, volume_median_5m=50),
                        dict(volume_windows=2), dict(volume_windows=12),
                        dict(volume_median_5m=None), dict(volume_median_5m=float("nan")),
                        dict(volume_median_5m=True), dict(volume_median_5m=0)):
            with self.subTest(**changes):
                self.assertFalse(feeds._flow_lead(quote(1, **changes), NOW))

    def test_leader_retry_and_search_share_fixed_slots_without_starvation(self):
        regular = [ordinary(i) for i in range(1, 7)]
        bridge, direct = quote(8), quote(9, quote_mint=USDC)
        pool = [*regular, bridge, direct]
        leader, retry = regular[0], regular[-1]
        due = ((retry.mint, retry.pair),)
        reviewed = {}
        visited = set()
        for cycle in range(1, 17):
            picks = feeds._shortlist(pool, 3, cycle, reviewed, rechecks=due)
            self.assertEqual(picks[:2], [leader, retry])
            self.assertEqual(len({c.mint for c in picks}), 3)
            if cycle == 1:
                self.assertIs(picks[2], direct)
            if cycle == 3:
                self.assertIs(picks[2], bridge)
            visited.update(c.mint for c in picks)
        self.assertEqual(visited, {c.mint for c in pool})
        for limit in (0, 1, 2):
            self.assertEqual(feeds._shortlist(pool, limit, 1, {}), regular[:limit])

    def test_flow_priority_respects_existing_rejection_cooldown(self):
        delayed = quote(8, quote_mint=USDC)
        lead = quote(9)
        memory = {(delayed.mint, delayed.pair): LastReview(
            NOW-10, "ownership or lock", delayed.price, delayed.volume_5m,
            delayed.liquidity_usd, delayed.dex_id, delayed.quote_mint, True)}
        pool = [ordinary(1), ordinary(2), ordinary(3), delayed, lead]
        remaining, n = feeds._rotate(pool, 3, memory, (), NOW)
        self.assertEqual(n, 1)
        self.assertNotIn(delayed, remaining)
        self.assertIn(lead, feeds._shortlist(remaining, 3, 1, {}))


class DiscoverySnapshots(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: self.now)))
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(
            httpx.MockTransport(lambda _: self.fail("unexpected request"))))
        self.market._macros = AsyncMock(return_value=((None, "offline", []),) * 2)
        self.market._inspect = AsyncMock(side_effect=lambda c: c)

    async def scan(self, *coins, limit=3):
        self.market._market = AsyncMock(return_value=({c.mint: c for c in coins}, "offline"))
        return (await self.market.scan([], limit)).candidates

    async def test_unreviewed_baseline_influences_current_scan_without_extra_calls(self):
        c = quote(8, volume_median_5m=None, volume_windows=None)
        for lag in (900, 600, 300, 300):
            self.now = NOW-lag
            await self.scan(replace(c, observed_at=self.now, volume_5m=1000), limit=0)
        self.now = NOW
        picks = await self.scan(ordinary(1), ordinary(2), ordinary(3), c)
        self.assertEqual(self.market._inspect.await_count, 3)
        self.assertEqual(picks[-1].mint, c.mint)
        self.assertIsNone(picks[-1].volume_median_5m)  # Inspection revalidates separately.
        self.assertEqual(feeds.record_volume(self.market.client, c, NOW)["volume_windows"], 3)
        self.assertEqual(picks[-1].closes, (1,))

    async def test_duplicate_stale_and_changed_mint_marks_cannot_extend_price_history(self):
        c = ordinary(1)
        for lag in (60, 30, 30, 0):
            self.now = NOW-lag
            picks = await self.scan(replace(c, price=100-lag, observed_at=self.now))
        self.assertEqual(picks[0].closes, (40, 70, 100))
        other = replace(c, mint=quote(8).mint, price=9)
        self.assertEqual((await self.scan(other))[0].closes, (9,))
        self.assertEqual(await self.scan(replace(other, observed_at=NOW-MAX_AGE-1)), [])
        self.assertFalse(self.market.history)
        self.assertEqual((await self.scan(other))[0].closes, (9,))
