"""Quiet observations may complete a real baseline, never a new inspection."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from agents.market import volume_signal
from core.models import MAX_AGE
from data import feeds
from data.evidence import attach_windows
from data.volume_windows import VolumeWindows
from live.tokens import USDC
from tests.test_actionable_rank import NOW, address, pool


class QuietWatches(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: self.now)))
        self.enterContext(patch.object(feeds, "market_context", AsyncMock(return_value=feeds.PublicContext())))
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(
            httpx.MockTransport(lambda _: self.fail("unexpected request"))))
        self.windows = attach_windows(self.market.client, VolumeWindows())
        self.market._macros = AsyncMock(return_value=((None, "offline", []),) * 2)
        self.market._gecko = AsyncMock(return_value=({}, "offline"))
        self.market._inspect = AsyncMock(side_effect=lambda c: c)
        self.c = pool(1, volume_median_5m=None, volume_windows=None, tg_link="https://t.me/example")
        self.key = (self.c.mint, self.c.pair)

    async def scan(self, seconds, volume, *, discovery=False, **changes):
        self.now = NOW + seconds
        c = replace(self.c, volume_5m=volume, observed_at=self.now, **changes)
        self.market._discover = AsyncMock(return_value=([c.mint] if discovery else [], "fixture"))
        self.market._quotes = AsyncMock(side_effect=lambda ids: (
            {c.mint: c} if c.mint in ids else {}, "fixture"))
        return await self.market.scan([])

    async def test_rebound_gets_three_real_windows_without_extra_inspection_or_flow_credit(self):
        await self.scan(0, 1500, discovery=True)
        for seconds, volume in ((300, 800), (600, 900)):
            quiet = await self.scan(seconds, volume)
            self.assertFalse(quiet.candidates or quiet.ticker or quiet.marks or self.market.telegram_leads)
            self.assertEqual(self.market._inspect.await_count, 1)
            item = self.market._watched[self.c.mint]
            self.assertEqual((item.listed_at, item.latest_at), (NOW, NOW + seconds))
        current, = (await self.scan(900, 1800)).candidates
        self.assertEqual(self.market._inspect.await_count, 2)
        self.assertEqual(current.closes, (self.c.price,))
        self.assertIsNone(current.volume_median_5m)
        observation = feeds.record_volume(self.market.client, current, self.now)
        self.assertEqual((observation["volume_windows"], observation["volume_median_5m"]), (3, 900))
        ranked = replace(current, **observation)
        self.assertTrue(feeds._flow_lead(ranked, self.now))
        self.assertFalse(volume_signal(ranked))

    async def test_activity_limits_are_unchanged_for_new_and_existing_watches(self):
        await self.scan(0, 999, discovery=True)
        await self.scan(30, 1000, discovery=True, buys_5m=10, sells_5m=9)
        self.assertFalse(self.market._watched)
        await self.scan(60, 1000, discovery=True, buys_5m=11, sells_5m=9)
        self.assertIn(self.c.mint, self.market._watched)
        weak = await self.scan(90, 1200, buys_5m=10, sells_5m=9)
        self.assertFalse(weak.candidates)
        self.assertEqual(self.windows._pools[self.key][-1], (NOW+90, 1200))
        strong = await self.scan(120, 1000, buys_5m=11, sells_5m=9)
        self.assertEqual(len(strong.candidates), 1)

    async def test_quiet_rechecks_and_ordinary_discoveries_cannot_extend_the_watch(self):
        await self.scan(0, 1500, discovery=True)
        await self.scan(300, 500, discovery=True)
        await self.scan(600, 600)
        await self.scan(feeds.WATCH_TTL-30, 900)
        self.assertEqual(self.market._watched[self.c.mint].listed_at, NOW)
        expired = await self.scan(feeds.WATCH_TTL, 2000)
        self.assertFalse(expired.candidates or self.market._watched)
        self.assertEqual(self.windows._pools[self.key][-1], (NOW+feeds.WATCH_TTL-30, 900))

    async def test_echo_and_older_observations_cannot_advance_a_watch(self):
        await self.scan(0, 1500, discovery=True)
        await self.scan(30, 725)
        before = list(self.windows._pools[self.key])
        self.now += 30
        for at in (NOW+30, NOW+29):
            for volume in (725, 1500):
                c = replace(self.c, volume_5m=volume, observed_at=at)
                self.assertFalse(self.market._watch_quotes({}, {c.mint: c}, set(), self.now))
        self.assertEqual(self.market._watched[self.c.mint].latest_at, NOW+30)
        self.assertEqual(list(self.windows._pools[self.key]), before)

    async def test_invalid_or_changed_quiet_market_cannot_survive_or_write_a_sample(self):
        self.now += 60
        for values in (dict(pair=address(913)), dict(dex_id="pumpswap"), dict(quote_mint=USDC),
                       dict(source="mock"), dict(observed_at=self.now+1),
                       dict(observed_at=self.now-MAX_AGE-1), dict(mint=address(921)), dict(price=0),
                       dict(liquidity_usd=24999), dict(age_minutes=9), dict(buys_5m=0),
                       dict(sells_5m=0), dict(buys_5m=True), dict(sells_5m=None), dict(volume_5m=0),
                       dict(volume_5m=None), dict(volume_5m=float("nan")), dict(volume_5m=-1), {}):
            with self.subTest(**values):
                self.market._watch_quotes({self.c.mint: self.c}, {}, set(), NOW)
                self.assertIn(self.c.mint, self.market._watched)
                c = replace(self.c, **dict({"volume_5m": 400, "observed_at": self.now}, **values))
                excluded = set() if values else {self.c.mint}
                self.assertFalse(self.market._watch_quotes({}, {self.c.mint: c}, excluded, self.now))
                self.assertFalse(self.market._watched or self.windows._pools)
