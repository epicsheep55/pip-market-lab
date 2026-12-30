"""Offline coverage of discovery slots, exact pool identity and review recency."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from data import feeds, gecko_window, public_context as pc
from data.jupiter_leads import Listing
from data.review_memory import remember
from live.tokens import USDC, WSOL
from tests.test_actionable_rank import NOW, address, pool
from tests.test_jupiter_leads import MINT, candidate
from tests.test_migration import POOL, USDC_POOL
from tests.test_public_context import active, response
from tests.test_routing_memory import CAP, KEY, LOW, decline, reviewed
from tests.test_scout_review import coin, refusal


def direct_surges():
    return [pool(1, quote_mint=USDC, volume_5m=3000),
            pool(2, quote_mint=USDC, volume_5m=2600),
            pool(3, mint=MINT, dex_id="pumpswap", pair=USDC_POOL,
                 quote_mint=USDC, volume_5m=2500)]


class FlowRotation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        clock = SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now - NOW + 1)
        for module in (feeds, pc):
            self.enterContext(patch.object(module, "time", clock))
        self.context = self.enterContext(patch.object(
            feeds, "market_context", AsyncMock(return_value=pc.PublicContext())))
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(
            httpx.MockTransport(lambda _: self.fail("unexpected request"))))
        self.market._discover = AsyncMock(return_value=([], "fixture"))
        self.market._gecko = AsyncMock(return_value=({}, "fixture"))
        self.market._popular.discover = AsyncMock(return_value=Listing())
        self.market._macros = AsyncMock(return_value=((None, "fixture", []),) * 2)
        self.market._inspect = AsyncMock(side_effect=lambda c: c)
        self.items, self.calls = {}, []

        async def quotes(ids):
            if ids:
                self.calls.append(list(ids))
            return {m: self.items[m] for m in ids if m in self.items}, "fixture"

        self.market._quotes = quotes

    async def test_overlap_fills_one_batch_from_the_same_panel_and_rechecks_expiry(self):
        ids = [address(i) for i in range(1, 60)] + [MINT]
        requests = []

        def panel(request):
            requests.append(request)
            return response(request, trending=[active(m) for m in ids])

        async with httpx.AsyncClient(transport=httpx.MockTransport(panel), trust_env=False) as client:
            ctx = await pc.market_context(client)
        self.assertEqual(len(requests), 4)
        self.assertEqual(ctx.fresh_flow_ids(), tuple(ids[:30]))
        self.assertNotIn(MINT, repr(ctx) + ctx.status)
        self.context.return_value = ctx
        self.market.funded_search = True
        self.items[MINT] = candidate()
        batch = await self.market.scan([])
        self.assertEqual(self.calls, [ids[:30], ids[30:]])
        self.assertEqual([c.mint for c in batch.candidates], [MINT])
        self.assertIsNone(batch.candidates[0].migration_verified)
        self.assertFalse(batch.candidates[0].quote_full)
        for reserve in ((ids[0],), ("invalid",), tuple(address(i) for i in range(100, 171))):
            self.assertFalse(replace(ctx, _flow_reserve=reserve).fresh_flow_ids())
        self.now += 180
        self.items[MINT] = candidate(observed_at=self.now)
        self.assertEqual(self.market._flow_matches((MINT,), self.items, self.now), ({}, {}))
        self.assertFalse(ctx.fresh_flow_ids(excluded=set(ids[:30])))

    async def test_three_watch_batches_keep_recency_and_drop_failed_reads(self):
        self.enterContext(patch.object(feeds, "WATCH_BATCH", 5))
        coins = [pool(i, volume_5m=3000-i) for i in range(1, 16)]
        for start in range(0, 15, 5):
            page = {c.mint: c for c in coins[start:start+5]}
            self.market._watch_quotes(page, {}, set(), self.now)
        visited = set()
        for tick in range(6):
            self.now += 61
            self.items = {c.mint: replace(c, observed_at=self.now) for c in coins}
            batch = await self.market.scan([], limit=3)
            self.assertEqual(len(batch.candidates), 3)
            self.assertTrue(all(c.observed_at == self.now for c in batch.candidates))
            visited.update(c.mint for c in batch.candidates)
            if tick == 2:
                # A's quote is now too old for other consumers. Its review
                # tick alone should survive until the next scheduled lookup.
                self.assertEqual({key[0] for key in self.market.resting_pools}, set(self.calls[1]))
                self.assertTrue(set(self.calls[0]).intersection(self.market.reviewed))
        self.assertEqual(visited, set(self.items))
        self.assertEqual([len(group) for group in self.calls], [5] * 6)
        self.assertEqual(self.market._inspect.await_count, 18)
        self.items.clear()
        self.now += 61
        self.assertFalse((await self.market.scan([])).candidates)
        self.assertEqual(set(self.market.reviewed), visited.difference(self.calls[-1]))

    async def test_older_regular_pair_cannot_replace_or_rank_a_newer_watch(self):
        c = pool(1)
        self.market._discover.return_value = ([c.mint], "fixture")
        self.items[c.mint] = c
        await self.market.scan([])
        prior = self.market._watched[c.mint]
        other = replace(c, pair=address(777))
        for stamp in (NOW-1, NOW, NOW-300):
            self.now += 30
            self.items[c.mint] = replace(other, observed_at=stamp)
            batch = await self.market.scan([])
            self.assertFalse(batch.candidates or batch.marks or batch.ticker)
            self.assertEqual(self.market._watched[c.mint], prior)
        self.assertEqual(self.market._inspect.await_count, 1)
        self.items[c.mint] = replace(other, observed_at=self.now)
        current, = (await self.market.scan([])).candidates
        self.assertEqual(current.pair, other.pair)
        self.assertEqual(current.closes, (other.price,))

    async def test_review_recency_ends_on_pool_change_or_watch_expiry(self):
        c = pool(1)
        self.market._watch_quotes({c.mint: c}, {}, set(), self.now)
        self.market.reviewed[c.mint] = 1
        self.now += 30
        other = replace(c, pair=address(777), observed_at=self.now)
        self.market._watch_quotes({c.mint: other}, {}, set(), self.now)
        self.assertNotIn(c.mint, self.market.reviewed)
        self.market.reviewed[c.mint] = 2
        self.now += feeds.WATCH_TTL
        self.market._watch_due({c.mint}, set(), self.now)
        self.assertFalse(self.market._watched or self.market.reviewed)

    async def test_new_pool_for_a_previously_unwatched_mint_gets_normal_priority(self):
        old = pool(1, change_5m=-1)
        self.items = {old.mint: old}
        self.market._discover.return_value = (list(self.items), "fixture")
        await self.market.scan([])
        self.assertFalse(self.market._watched)
        self.now += 30
        changed = pool(1, pair=address(777), volume_5m=2000)
        pools = [pool(2, volume_5m=3000), changed, pool(3, volume_5m=1500)]
        self.items = {c.mint: replace(c, observed_at=self.now) for c in pools}
        self.market._discover.return_value = (list(self.items), "fixture")
        batch = await self.market.scan([], limit=2)
        self.assertEqual([c.mint for c in batch.candidates], [pools[0].mint, changed.mint])

    async def test_funded_tape_tie_preserves_leader_and_uses_the_same_two_starts(self):
        ranked = direct_surges()
        reviewed = {}
        window = gecko_window.GeckoWindow()
        window.throttled()
        self.enterContext(patch.object(gecko_window, "time",
                                      SimpleNamespace(monotonic=lambda: self.now-NOW)))
        for cycle, expected in ((3, [0, 2]), (6, [0, 1])):
            seen = reviewed.copy()
            items = [replace(c, observed_at=self.now) for c in ranked]
            picks = feeds._shortlist(items, 3, cycle, reviewed, funded_search=True)
            self.assertEqual(picks, items)
            started = []
            for i in feeds._inspection_order(picks, self.now, reviewed=seen):
                status = await window.trade(lambda: False)
                if not status:
                    started.append(picks[i].mint)
                else:
                    self.assertEqual(status, gecko_window.LIMITED)
                self.now += 1
            self.assertEqual(started, [ranked[i].mint for i in expected])
            self.assertTrue(all(c.migration_verified is None and not c.quote_full for c in picks))
            self.now += 87

    async def test_order_protects_retries_recency_freshness_and_exact_market(self):
        a, b, c = direct_surges()
        rank = feeds._inspection_order
        for protected in (b, c):
            retry = ((protected.mint, protected.pair),)
            self.assertEqual(rank([a,b,c], NOW, rechecks=retry), [0,1,2])
            self.assertEqual(rank([a,b,c], NOW, reviewed={protected.mint: 9}), [0,1,2])
        self.assertEqual(rank([a,b,c], NOW+90), [0,2,1])
        self.assertEqual(rank([a,b,c], NOW+90.01), [0,1,2])
        self.assertEqual(rank([a,b,pool(4, quote_mint=USDC),c], NOW), [0,1,2,3])
        for changes in (dict(pair=POOL), dict(mint=address(18)), dict(quote_mint=WSOL, pair=POOL),
                        dict(migration_verified=False), dict(volume_windows=2),
                        dict(closes=(.028,.029,.03)), dict(observed_at=NOW-91)):
            with self.subTest(changes=changes):
                self.assertEqual(rank([a,b,replace(c, **changes)], NOW), [0,1,2])

    async def test_scan_reorders_only_funded_inspections_and_publishes_original_order(self):
        coins = direct_surges()
        self.items = {c.mint: c for c in coins}
        self.market._discover.return_value = (list(self.items), "fixture")
        self.enterContext(patch.object(feeds, "record_volume",
                                      return_value=dict(volume_windows=3, volume_median_5m=1000)))
        self.market.funded_search = True
        batch = await self.market.scan([])
        inspected = [call.args[0].mint for call in self.market._inspect.await_args_list]
        self.assertEqual(inspected, [coins[i].mint for i in (0,2,1)])
        self.assertEqual([c.mint for c in batch.candidates], list(self.items))
        self.market._inspect.reset_mock()
        self.market.funded_search = False
        self.market.reviewed.clear()
        batch = await self.market.scan([])
        inspected = [call.args[0].mint for call in self.market._inspect.await_args_list]
        self.assertEqual(inspected, [c.mint for c in batch.candidates])
        self.assertEqual(len(inspected), 3)


class ReviewRecency(unittest.TestCase):
    def test_cached_or_older_snapshot_cannot_establish_a_soft_cooldown(self):
        first = coin(t=NOW)
        for offset in (-1, 0, 1):
            with self.subTest(offset=offset):
                history = {}
                remember(history, refusal(first, NOW, "route"), NOW)
                second = replace(first, observed_at=NOW+offset)
                remember(history, refusal(second, NOW+30, "route"), NOW+30)
                review = history[first.mint, first.pair]
                self.assertEqual(review.reason, "three missing signals")
                self.assertEqual(review.repeated, offset > 0)
                self.assertEqual(review.penalty(second, NOW+30), int(offset > 0))
                remember(history, refusal(first, NOW+60, "route"), NOW+60)
                self.assertEqual(history[first.mint, first.pair], review)

    def test_changed_issuer_warning_can_clear_an_old_hold_on_a_repeated_snapshot(self):
        first = decline(NOW-30, creator="issuer", dev=LOW, change_5m=50.)
        second = decline(NOW, creator="issuer", dev=LOW, change_5m=51.)
        last = decline(NOW+30, creator="issuer", dev=CAP, change_5m=51.)
        last["evidence"]["observed_at"] = NOW
        self.assertTrue(reviewed(first, second)[KEY].off_band)
        self.assertFalse(reviewed(first, second, last)[KEY].off_band)
