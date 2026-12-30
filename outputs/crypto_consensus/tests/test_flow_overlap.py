"""A discovery hint can buy an inspection, never a wallet vote."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from agents.market import accumulation_signal, volume_signal
from core.models import MAX_AGE
from data import feeds, jupiter_leads as jup
from live.tokens import USDC, WSOL
from tests.test_actionable_rank import NOW, pool, address
from tests.test_flow_search import ExtraFlow as _Setup
from tests.test_jupiter_leads import candidate, lead
from tests.test_migration import MINT, POOL, USDC_POOL

# Reuse just the fixtures, not another copy of their suite.
setup, scan_one, context = _Setup.asyncSetUp, _Setup.scan, _Setup.set_leads
del _Setup


class ListingOrder(unittest.TestCase):
    def test_breadth_and_dollar_share_prefer_realistic_activity_not_just_counts(self):
        stats = dict(numBuys=20, numSells=10, priceChange=7, numTraders=10,
                     buyVolume=2000, sellVolume=1000)
        compatible = lead(address(1), stats5m=stats)
        more = lead(address(2), stats5m=stats | dict(buyVolume=5500, sellVolume=5000))
        self.assertEqual(jup.lead_ids([more, compatible], NOW), (address(1),address(2)))
        for changes in (dict(numTraders=9), dict(numTraders=True), dict(numTraders=31),
                        dict(numTraders="12"), dict(numTraders=None), dict(buyVolume=98_000),
                        dict(sellVolume=4000), dict(numBuys=7, numSells=13)):
            weaker = lead(address(3), stats5m=stats | changes)
            self.assertEqual(jup.lead_ids([weaker, compatible], NOW), (address(1), address(3)))
        self.assertEqual(jup.lead_ids([compatible,compatible,more], NOW), (address(2),))

    def test_priority_does_not_set_a_market_signal(self):
        ready = candidate(volume_windows=3,volume_median_5m=1500,volume_5m=3200,
                          volume_1h=1_000_000, liquidity_usd=50_000,age_minutes=1800)
        small = pool(2,volume_5m=2200,volume_1h=2300,age_minutes=100)
        with patch.object(feeds,"time",SimpleNamespace(time=lambda:NOW)):
            for funded, first in ((False,small), (True,ready)):
                chosen = feeds._shortlist([small,ready],2,10,{},funded_search=funded)
                self.assertIs(chosen[0],first)
                self.assertCountEqual(chosen,[ready,small])
            direct = replace(small, quote_mint=USDC)
            self.assertIs(feeds._shortlist([direct,ready],1,1,{},funded_search=True)[0],direct)
        self.assertFalse(accumulation_signal(ready) or volume_signal(ready))
        self.assertFalse(ready.quote_full or ready.migration_verified or ready.dev_at)

    def test_secondary_surge_keeps_rechecks_and_exploration(self):
        high = candidate(price=.002,closes=(.0019,.00195,.002),liquidity_usd=175_000,volume_5m=4000,
                         volume_windows=3,volume_median_5m=1100)
        low = pool(2,volume_5m=2000)
        leader = pool(3,volume_5m=30_000,quote_mint=USDC,closes=(.028,.029,.03))
        opts = dict(funded_search=True,sol_price=60.)
        with patch.object(feeds,"time",SimpleNamespace(time=lambda:NOW)):
            base = [low,high,leader,*[pool(i)for i in range(10,15)]]
            order = feeds._shortlist(base,3,6,{high.mint:2},**opts)
            self.assertEqual(order[:2],[leader,high])
            protected=((low.mint,low.pair),)
            self.assertEqual(feeds._shortlist(base,3,6,{},rechecks=protected,**opts)[:2],[leader,low])
            visited, seen = set(), {}
            for i in range(1,30):
                visited.update(c.mint for c in feeds._shortlist(base,3,i,seen,**opts))
            self.assertEqual(visited,{c.mint for c in base})
        self.assertEqual(feeds._inspection_order([leader,low,high],NOW,
                                                rechecks=protected),[0,1,2])


class QuietWindows(unittest.IsolatedAsyncioTestCase):
    scan = scan_one
    set_leads = context

    async def asyncSetUp(self):
        await setup(self)
        self.set_leads()
        self.enterContext(patch.object(jup,"time",SimpleNamespace(
            time=lambda:self.now,monotonic=lambda:self.now-NOW+1)))
        self.market._popular.discover.return_value = jup.Listing((MINT,),NOW,301)
        self.market.search_sol_price = 60.

    async def test_quiet_account_uses_real_windows_before_it_can_reach_the_shortlist(self):
        for dt,value in [(0,400),(300,500),(600,600)]:
            batch = await self.scan(dt,volume_5m=value,liquidity_usd=180_000,
                                    buys_5m=6,sells_5m=3)
            self.assertFalse(batch.candidates or batch.ticker or batch.marks)
            self.assertTrue(self.market._watched[MINT].warming_only)
            self.assertNotIn(MINT,self.market._resting_reviews)
            self.assertEqual(self.market._watched[MINT].listed_at,NOW)
        batch = await self.scan(900,volume_5m=3600,liquidity_usd=180_000)
        c, = batch.candidates
        measures = feeds.record_volume(self.market.client,c,self.now)
        self.assertEqual((measures["volume_windows"],measures["volume_median_5m"]),(3,500))
        self.assertEqual(self.calls, [[MINT]] * 4)
        self.assertEqual(self.market._inspect.await_count,1)
        self.assertFalse(volume_signal(replace(c,**measures)) or accumulation_signal(c))
        self.assertFalse(c.migration_verified or c.quote_full or c.dev_at)
        self.assertEqual(c.closes,(c.price,))

    async def test_quiet_direct_can_warm_but_wrong_identity_never_can(self):
        for bad in (dict(pair=USDC_POOL), dict(quote_mint=USDC),dict(mint=address(4)),
                    dict(source="mock"),dict(dex_id="raydium"),dict(sells_5m=0),
                    dict(volume_5m=0),dict(liquidity_usd=99_999),dict(buys_5m=True)):
            changed=dict(volume_5m=400,liquidity_usd=120_000) | bad
            result=await self.scan(0,**changed)
            self.assertFalse(result.candidates or self.market._watched, bad)
        result=await self.scan(0,pair=USDC_POOL,quote_mint=USDC,volume_5m=350)
        self.assertFalse(result.candidates)
        self.assertTrue(self.market._watched[MINT].warming_only)
        changed=await self.scan(35,pair=POOL,quote_mint=WSOL,liquidity_usd=180_000)
        self.assertFalse(changed.candidates or self.market._watched)

    async def test_no_warming_on_expiry_or_missing_independent_quote(self):
        listing=self.market._popular.discover.return_value
        for c in (None,candidate(observed_at=NOW-MAX_AGE-1),candidate(observed_at=NOW+1)):
            quiet={}
            out=await listing.reprice(AsyncMock(return_value=({MINT:c},"")),set(),quiet=quiet)
            self.assertFalse(out[0] or quiet)
        self.assertFalse((await self.scan(300,volume_5m=500,liquidity_usd=120_000)).candidates)
        self.assertFalse(self.market._watched)
