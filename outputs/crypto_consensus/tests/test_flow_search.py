"""Discovery and ordering checks. Never use a network client or wallet."""
from dataclasses import replace
import os
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from agents.market import volume_signal, accumulation_signal
from data import feeds
from data.evidence import attach_windows
from data.volume_windows import VolumeWindows
from data.public_context import PublicContext
from data.jupiter_leads import Listing
from tests.test_actionable_rank import NOW, address, pool
from tests.test_jupiter_leads import candidate, MINT, POOL


class ExtraFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.enterContext(patch.object(feeds, "time",SimpleNamespace(time=lambda:self.now)))
        self.context = self.enterContext(patch.object(feeds, "market_context",AsyncMock()))
        self.set_leads(MINT)
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(
            httpx.MockTransport(lambda _: self.fail("unexpected request"))))
        self.market.funded_search=True
        self.market._popular.discover=AsyncMock(return_value=Listing())
        self.windows = attach_windows(self.market.client, VolumeWindows())
        self.market._macros=AsyncMock(return_value=((None,"fixture",[]),)*2)
        self.market._gecko=AsyncMock(return_value=({},"offline"))
        self.market._discover=AsyncMock(return_value=([],"fixture"))
        self.market._inspect=AsyncMock(side_effect=lambda c:c)
        self.calls=[]
        self.items={MINT:candidate()}
        async def quotes(ids):
            if ids:
                self.calls.append(list(ids))
                self.assertLessEqual(len(ids),30)
            return {m:self.items[m] for m in ids if m in self.items},"fixture"
        self.market._quotes=quotes

    async def test_only_continuously_listed_two_sided_quiet_pools_can_finish_opt_in_window(self):
        current = candidate(observed_at=self.now)
        with patch.dict(os.environ, {"ENABLE_TELEGRAM_DIRECT":"true", "ENABLE_TELEGRAM_MEMBER":"true"}):
            async def seen(dt, **changes):
                self.now = NOW + dt
                row = replace(current, observed_at=self.now, **changes)
                self.market._market = AsyncMock(return_value=({MINT: row}, "offline"))
                await self.market.scan([])
                return bool(self.market.telegram_leads)

            self.assertFalse(await seen(0, volume_5m=40))
            self.assertTrue(await seen(10))
            for dt in (20, 300, 610):
                self.assertTrue(await seen(dt, volume_5m=40))
            self.assertFalse(await seen(611, volume_5m=40))
            self.assertTrue(await seen(630))
            self.assertFalse(await seen(650, volume_5m=40, sells_5m=0))
            self.assertFalse(await seen(660, volume_5m=40))
            self.assertTrue(await seen(670))
            self.assertFalse(await seen(680, volume_5m=40, pair=address(80)))
            self.assertTrue(await seen(700))
            with patch.dict(os.environ, {"ENABLE_TELEGRAM_DIRECT":"false"}):
                self.assertFalse(await seen(710))
            self.assertFalse(await seen(720, volume_5m=40))

    def set_leads(self,*mints):
        self.context.return_value=PublicContext(flow_ids=tuple(mints),_expires=time.monotonic()+110)

    async def scan(self, seconds=0, **changes):
        self.now=NOW+seconds
        self.items[MINT]=candidate(observed_at=self.now,**changes)
        return await self.market.scan([])

    async def test_full_surge_after_three_real_observations_not_a_free_vote(self):
        for t,volume in ((0,1500),(300,1700),(600,2000)):
            result=await self.scan(t,change_5m=-1,volume_5m=volume)
            self.assertFalse(result.candidates or result.ticker or result.marks)
            self.assertTrue(self.market._watched[MINT].warming_only)
            self.assertEqual(self.market._watched[MINT].listed_at,NOW)
        result=await self.scan(900,change_5m=4,volume_5m=3000)
        c,=result.candidates
        self.assertFalse(self.market._watched[MINT].warming_only)
        self.assertEqual(result.sources["Flow search"],"1 buy-side leads · 1 volume surges · 1 selected")
        self.assertEqual(self.market._inspect.await_count,1)
        self.assertEqual(self.calls, [[MINT]]*4)
        self.assertEqual(c.closes,(c.price,))
        observation=feeds.record_volume(self.market.client,c,self.now)
        self.assertEqual((observation["volume_windows"],observation["volume_median_5m"]),(3,1700))
        self.assertFalse(volume_signal(replace(c,**observation)))
        self.assertFalse(accumulation_signal(c))
        self.assertFalse(c.quote_full or c.migration_verified)

    async def test_no_extra_work_without_idle_eligible_profile(self):
        self.market.funded_search=False
        self.assertFalse((await self.scan()).candidates)
        self.assertFalse(self.calls)
        self.market.funded_search=True
        await self.scan(1,change_5m=-2)
        self.assertEqual(self.calls,[[MINT]])
        self.calls.clear()
        self.now+=60
        quotes,_=await self.market._market([address(19)])
        self.assertFalse(self.calls or quotes or self.market._watched)

    async def test_no_second_lookup_and_no_reuse_of_partial_or_expired_context(self):
        self.market._discover=AsyncMock(return_value=([MINT],"existing"))
        c,=(await self.scan()).candidates
        self.assertEqual(self.calls,[[MINT]])
        self.assertEqual(c.mint,MINT)
        self.assertFalse(self.market._watched[MINT].warming_only)
        self.assertFalse(self.market._flow_matches((MINT,),{MINT:replace(c,source="mock")},NOW)[0])
        self.market.context=PublicContext(flow_ids=(MINT,),_expires=time.monotonic()-1)
        self.assertEqual(self.market._flow_matches((MINT,),{MINT:c},NOW),({},{}))

    async def test_unavailable_provider_or_forged_deepest_pool_cannot_enter(self):
        for bad in (dict(pair=address(123)),dict(dex_id="raydium"),dict(mint=address(121)),
                    dict(liquidity_usd=24999),dict(sells_5m=0),dict(volume_5m=999),
                    dict(quote_mint=address(999)),dict(age_minutes=9.9),dict(source="mock")):
            with self.subTest(bad=bad):
                result=await self.scan(**bad)
                self.assertFalse(result.candidates or self.market._watched)

    async def test_both_sides_and_no_reusing_different_pool_baseline(self):
        await self.scan(change_5m=-4)
        self.set_leads()
        result=await self.scan(35,pair=address(9876))
        self.assertFalse(result.candidates or self.market._watched)
        self.set_leads(MINT)
        result=await self.scan(50)
        c,=result.candidates
        self.assertEqual(c.pair,POOL)
        self.assertFalse(self.market._watched[c.mint].warming_only)

    async def test_existing_group_space_used_and_extra_maximum_one_batch(self):
        baseline=[address(i) for i in range(1,28)]
        leads=[MINT]+[address(i) for i in range(40,69)]
        self.set_leads(*leads)
        self.market._discover=AsyncMock(return_value=(baseline,"fixture"))
        await self.scan()
        self.assertEqual(self.calls,[baseline+leads[:3],leads[3:]])
        self.assertEqual(self.market._inspect.await_count,1)

    async def test_duplicate_direct_popular_held_or_existing_request_suppressed(self):
        self.market.context=self.context.return_value
        direct=SimpleNamespace(ids=())
        self.assertEqual(self.market._flow_mints(set(),direct,Listing(),[]),(MINT,))
        self.assertFalse(self.market._flow_mints({MINT},direct,Listing(),[]))
        self.assertFalse(self.market._flow_mints(set(),SimpleNamespace(ids=((MINT,POOL),)),Listing(),[]))
        self.assertFalse(self.market._flow_mints(set(),direct,SimpleNamespace(ids=(MINT,),current=lambda:True),[]))
        self.assertFalse(self.market._flow_mints(set(),direct,Listing(),[address(12)]))

    async def test_membership_and_direct_only_discovery_are_separate(self):
        from data.public_context import _Profile
        origin="https://t.me/fixtureChannel"
        self.context.return_value=replace(self.context.return_value,_profiles={
            MINT:_Profile(x="",tg=origin,summary=(),developer="",dev_notes=())})
        await self.scan()
        self.assertEqual([c.tg_link for c in self.market.telegram_leads],[origin])
        self.set_leads(MINT)
        with patch.dict(os.environ,{"ENABLE_TELEGRAM_DIRECT":"false","ENABLE_TELEGRAM_MEMBER":"true"}):
            await self.scan(60)
            self.assertFalse(self.market.telegram_leads)
        with patch.dict(os.environ,{"ENABLE_TELEGRAM_DIRECT":"true","ENABLE_TELEGRAM_MEMBER":"true"}):
            await self.scan(120)
            self.assertEqual([c.mint for c in self.market.telegram_leads],[MINT])

    async def test_ordering_never_reassigns_evidence_between_coins(self):
        coins=[pool(i) for i in (4,5,6)]
        data={c.mint:c for c in coins}
        self.market._market=AsyncMock(return_value=(data,"offline"))
        self.market._inspect=AsyncMock(side_effect=lambda c:replace(c,notes=(c.mint,)))
        with patch.object(feeds,"_inspection_order",return_value=[2,0,1]):
            batch=await self.market.scan([])
        self.assertEqual(len(batch.candidates),3)
        for row in batch.candidates:
            self.assertEqual(row.notes,(row.mint,))
        inspected=[call.args[0].mint for call in self.market._inspect.await_args_list]
        self.assertEqual(inspected,[batch.candidates[i].mint for i in [2,0,1]])


class Choice(unittest.TestCase):
    def test_actual_surge_over_novelty_and_keep_issuer(self):
        market=[pool(1,volume_5m=3000), pool(2,volume_5m=2600),
                pool(3,volume_5m=1200,age_minutes=15),pool(4,buys_5m=5,sells_5m=16)]
        with patch.object(feeds,"time",SimpleNamespace(time=lambda:NOW)):
            first=feeds._shortlist(market,3,4,{},funded_search=True)
            self.assertEqual(first[:2],market[:2])
            thanks=feeds._shortlist(market,3,4,{},rechecks=((market[3].mint,market[3].pair),),funded_search=True)
            self.assertEqual(thanks[:2],[market[0],market[3]])
        self.assertEqual(feeds._inspection_order([market[3],market[2],market[0]],NOW),[2,1,0])
        self.assertEqual(feeds._flow_summary(market,first,NOW),"3 buy-side leads · 2 volume surges · 2 selected")
