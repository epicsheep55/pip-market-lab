"""Offline discovery checks. All state is disposable and all transports are inert."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from agents.strength import MARKET, ORIGINAL
from core import market_history
from core.models import Batch
from core.pipeline import Pipeline
from data import feeds
from live.watch import WatchAccount
from tests.test_actionable_rank import NOW, address, pool


class Rotate(unittest.TestCase):
    def setUp(self):
        self.first, self.second, self.third, self.extra = [pool(i) for i in range(11, 15)]
        self.chosen = [self.first, self.second, self.third]
        self.seen = {self.first.mint: 10}
        self.warnings = frozenset([self.first.mint])

    def pick(self, **overrides):
        args = dict(chosen=self.chosen, pool=self.chosen + [self.extra], warnings=self.warnings,
                    reviewed=self.seen, history={}, rechecks=(), cycle=11, now=NOW)
        return feeds.rotate_warned_lead(**(args | overrides))

    def test_one_fresh_slot_no_cached_vote(self):
        result = self.pick()
        self.assertEqual(result, [self.extra, self.second, self.third])
        self.assertIs(result[0], self.extra)
        self.assertFalse(result[0].quote_full or result[0].migration_verified)
        self.assertEqual(self.chosen[0], self.first)
        self.assertEqual(self.seen, {self.first.mint: 10})
        self.assertEqual(self.warnings, {self.first.mint})

    def test_first_observation_and_periodic_research(self):
        for last in [None, 0, 1, 11, 12]:
            self.assertIs(self.pick(reviewed={} if last is None else {self.first.mint: last}), self.chosen)
        for last in [2, 7, 10]:
            self.assertEqual(self.pick(reviewed={self.first.mint: last})[0], self.extra)

    def test_ignore_non_issuer_rejections_and_unknown_data(self):
        for warning in (None, set(self.warnings), self.first.mint, frozenset(), frozenset([self.extra.mint])):
            self.assertIs(self.pick(warnings=warning), self.chosen)
        self.assertIs(self.pick(pool=self.chosen), self.chosen)
        short = self.chosen[:2]
        self.assertIs(self.pick(chosen=short), short)

    def test_protected_issuer_rechecks_in_either_slot(self):
        for c in (self.first, self.extra):
            self.assertIs(self.pick(rechecks=((c.mint, c.pair),)), self.chosen)

    def test_never_displace_a_clean_selection_or_lose_two_slots(self):
        flagged = frozenset([self.first.mint, self.third.mint])
        result = self.pick(warnings=flagged, reviewed={self.first.mint: 9, self.third.mint: 10},
                           pool=self.chosen + [self.extra, pool(32)])
        self.assertEqual(result[:2], self.chosen[:2])
        self.assertNotIn(result[2].mint, flagged)
        protected = self.pick(warnings=flagged, reviewed={self.first.mint: 9, self.third.mint: 10},
                              rechecks=((self.third.mint, self.third.pair),))
        self.assertEqual(protected, [self.extra, self.second, self.third])

    def test_no_duplicate_warned_or_ineligible_alternative(self):
        for change in (dict(mint=self.first.mint, pair=address(789)), dict(mint=self.third.mint),
                       dict(dex_id="unsupported"), dict(migration_verified=False), dict(change_5m=-1),
                       dict(source="mock"), dict(observed_at=NOW-121), dict(observed_at=NOW+1),
                       dict(buys_5m=0), dict(sells_5m=0), dict(liquidity_usd=24_999),
                       dict(volume_5m=999), dict(price=0.0)):
            with self.subTest(change=change):
                self.assertIs(self.pick(pool=self.chosen+[replace(self.extra, **change)]), self.chosen)
        self.assertIs(self.pick(warnings=self.warnings | {self.extra.mint}), self.chosen)
        self.assertIs(self.pick(reviewed=self.seen | {self.extra.mint: 10}), self.chosen)
        key = self.extra.mint, self.extra.pair
        self.assertIs(self.pick(history={key: SimpleNamespace(penalty=lambda c, now: 1)}), self.chosen)

    def test_prioritize_surge_and_later_rotate_among_ties(self):
        extra2 = pool(75)
        options = self.chosen + [self.extra, extra2]
        self.assertEqual(self.pick(pool=options, reviewed=self.seen | {self.extra.mint: 7})[0], extra2)
        options[-1] = replace(extra2, volume_5m=1200, volume_median_5m=1100)
        self.assertEqual(self.pick(pool=options, reviewed=self.seen | {self.extra.mint: 7})[0], self.extra)


class Schedule(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.state = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)))
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(
            httpx.MockTransport(lambda _: self.fail("no network"))))
        self.market._quotes = AsyncMock(return_value=({}, "offline"))
        self.market._macros = AsyncMock(return_value=((None, "offline", []),)*2)
        self.market._inspect = AsyncMock(side_effect=lambda c: c)
        self.coins = [pool(i, volume_5m=7000-i*20) for i in range(11, 19)]
        self.market._market = AsyncMock(return_value=({c.mint:c for c in self.coins}, "offline"))
        self.market.funded_search = True
        self.blocked = self.coins[0]
        self.market.issuer_warnings = frozenset([self.blocked.mint])

    async def test_issuer_repeat_releases_one_turn_and_retains_price_history(self):
        one = await self.market.scan([])
        self.assertIn(self.blocked.mint, [c.mint for c in one.candidates])
        self.assertNotIn("issuer warning rotated", one.sources["Repeat checks"])
        two = await self.market.scan([])
        self.assertEqual(len(two.candidates), 3)
        self.assertNotIn(self.blocked.mint, [c.mint for c in two.candidates])
        self.assertIn("one issuer warning rotated", two.sources["Repeat checks"])
        self.assertEqual(self.market.reviewed[self.blocked.mint], 1)
        self.assertTrue(all(self.market.reviewed[c.mint]==2 for c in two.candidates))
        self.assertEqual(self.market._inspect.await_count, 6)
        self.assertEqual(len(self.market.history), len(self.coins))
        self.assertTrue(all(not c.quote_full for c in two.candidates))

    async def test_no_extra_replacement_with_existing_rotation(self):
        await self.market.scan([])
        with patch.object(feeds, "rotate_weak_lead", side_effect=lambda ranked,*args:list(ranked)), \
                patch.object(feeds, "rotate_warned_lead") as fn:
            await self.market.scan([])
        fn.assert_not_called()

    async def test_repricing_protected_and_small_batches_unchanged(self):
        self.market.reviewed[self.blocked.mint] = 0
        with patch.object(feeds, "rotate_warned_lead") as fn:
            await self.market.scan([address(30)])
            await self.market.scan([],limit=2)
            self.market.funded_search = False
            await self.market.scan([])
        fn.assert_not_called()

    async def test_pool_change_gets_fresh_inspection(self):
        await self.market.scan([])
        updated = replace(self.blocked, pair=address(9911))
        self.market._market.return_value[0][updated.mint] = updated
        new = await self.market.scan([])
        self.assertIn(updated.pair,[c.pair for c in new.candidates])
        self.assertNotIn("issuer warning rotated", new.sources["Repeat checks"])

    async def test_regular_observation_of_a_continuous_but_blocked_leader(self):
        seen = []
        for i in range(1, 23):
            batch = await self.market.scan([])
            active = {c.mint for c in batch.candidates}
            self.assertEqual(len(active), 3)
            if self.blocked.mint in active:
                seen.append(i)
        self.assertEqual(seen, [1, 11, 21])
        self.assertEqual(self.market._inspect.await_count, 66)

    async def test_no_scheduling_hint_after_failed_read_and_no_index_rewrite(self):
        market_history.save_index(self.state, {self.blocked.mint})
        original = (self.state / market_history.INDEX).read_bytes()
        p = Pipeline(self.state, WatchAccount(self.state))
        self.assertFalse(p.issuer_warnings)
        await p.process(Batch(source="live"), now=NOW)
        self.assertTrue(p.warning_ready)
        self.assertEqual(p.issuer_warnings, {self.blocked.mint})
        self.assertIs(type(p.issuer_warnings), frozenset)
        with patch.object(market_history, "record_warnings", side_effect=OSError("test")):
            await p.process(Batch(source="live"), now=NOW+10)
        self.assertFalse(p.warning_ready or p.issuer_warnings)
        self.assertEqual((self.state / market_history.INDEX).read_bytes(), original)
        await p.process(Batch(source="live"), now=NOW+20)
        self.assertEqual(p.issuer_warnings, {self.blocked.mint})
        self.assertEqual((self.state / market_history.INDEX).read_bytes(), original)

    async def test_only_idle_verified_market_session_supplies_hint(self):
        book = dict(mode="live", armed=True, authorized=True, entry_strategy=MARKET,
                    funded=True, stale=[], halt_until=0, positions=[], history=[], pending=False)
        acct = SimpleNamespace(snapshot=lambda: book.copy(), voting_snapshot=lambda: book.copy(), held=lambda: [])
        p = Pipeline(self.state, acct)
        p.issuer_warnings = self.market.issuer_warnings
        p.warning_ready = True
        p.process = AsyncMock()
        self.market.scan = AsyncMock(return_value=Batch(source="live"))
        original = book.copy()
        for diff in ({}, dict(entry_strategy=ORIGINAL), dict(positions=[{}]), dict(pending=True),
                     dict(authorized=False), dict(armed=False), dict(halt_until=1), dict(stale=['x']),
                     dict(funded=False), dict(pending=None), {}):
            book.update(original | diff)
            await p.live_cycle(self.market)
            self.assertEqual(self.market.issuer_warnings, frozenset() if diff else p.issuer_warnings)
        p.warning_ready = False
        await p.live_cycle(self.market)
        self.assertFalse(self.market.issuer_warnings)
        p.warning_ready = True
        p.status["scans"] = [dict(approved=True)]
        await p.live_cycle(self.market)
        self.assertFalse(self.market.issuer_warnings)
