"""Offline coverage-aware ranking. No account or Internet access."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import AsyncMock,patch
import httpx

from agents.strength import MARKET,ORIGINAL
from agents.proof import migration_problem
from core.models import Batch
from core.pipeline import Pipeline
from data import feeds
from live.tokens import USDC,WSOL
from tests.test_actionable_rank import NOW,address,pool
from tests.test_migration import MINT,POOL,USDC_POOL


def pump(direct=False):
    return pool(41,mint=MINT,dex_id="pumpswap",quote_mint=USDC if direct else WSOL,
                pair=USDC_POOL if direct else POOL,liquidity_usd=105000)


class Coverage(TestCase):
    def setUp(self):
        self.chosen=[pool(i,quote_mint=USDC) for i in range(11,14)]
        self.first=self.chosen[0]
        self.p=pump()
        self.seen={self.first.mint:9}

    def select(self,extras=(),**kw):
        args=dict(chosen=self.chosen,pool=self.chosen+list(extras),warnings=frozenset(),
                  reviewed=self.seen,history={},rechecks=(),cycle=10,now=NOW,
                  migration_only=True,sol_price=61.29)
        return feeds.rotate_warned_lead(**(args|kw))

    def test_coverage_when_no_issuer_warnings(self):
        for cfg in [self.p,pump(True)]:
            actual=self.select([cfg])
            self.assertEqual(actual,[cfg,*self.chosen[1:]])
            self.assertTrue(migration_problem(actual[0],NOW))
            self.assertFalse(actual[0].quote_full)

    def test_only_repeats_and_respect_periodic_turn(self):
        for last in (None,0,-1,10,11):
            seen={} if last is None else {self.first.mint:last}
            self.assertIs(self.select([self.p],reviewed=seen),self.chosen)

    def test_no_repeat_if_too_few_or_no_option(self):
        self.assertIs(self.select(),self.chosen)
        for n in (0,1,2):
            rows=self.chosen[:n]
            self.assertIs(self.select([self.p],chosen=rows),rows)

    def test_do_not_double_rotate(self):
        result=self.select([self.p],warnings=frozenset([self.chosen[1].mint]),
                           reviewed={c.mint:9 for c in self.chosen})
        self.assertEqual(sum(a!=b for a,b in zip(self.chosen,result)),1)
        self.assertEqual(len({c.mint for c in result}),3)

    def test_exempt_retries_and_penalties(self):
        for c in (self.first,self.p):
            self.assertIs(self.select([self.p],rechecks=((c.mint,c.pair),)),self.chosen)
        h={(self.p.mint,self.p.pair):SimpleNamespace(penalty=lambda c,now:1)}
        self.assertIs(self.select([self.p],history=h),self.chosen)
        self.assertIs(self.select([self.p],warnings=frozenset([MINT])),self.chosen)
        self.assertIs(self.select([self.p],reviewed=self.seen|{MINT:9}),self.chosen)

    def test_never_swap_in_unverified_address_or_stale_data(self):
        for changes in (dict(pair=address(88)),dict(migration_verified=False),dict(dex_id='raydium'),
                        dict(dex_id='other'),dict(quote_mint=USDC),dict(source='mock'),
                        dict(liquidity_usd=24999),dict(observed_at=NOW+1),dict(observed_at=NOW-121),
                        dict(volume_5m=400),dict(change_5m=-2),dict(mint=self.first.mint)):
            with self.subTest(changes=changes):
                self.assertIs(self.select([replace(self.p,**changes)]),self.chosen)

    def test_do_not_swap_one_unsupported_market_for_another(self):
        other=pool(99,liquidity_usd=200000,quote_mint=USDC)
        self.assertIs(self.select([other],warnings=frozenset(self.seen)),self.chosen)
        self.assertEqual(self.select([other,self.p],warnings=frozenset(self.seen))[0],self.p)

    def test_warning_only_mode_keeps_previous_ranking(self):
        other=pool(97,quote_mint=USDC)
        self.assertIs(self.select([self.p],migration_only=False),self.chosen)
        self.assertEqual(self.select([other],warnings=frozenset(self.seen),migration_only=False)[0],other)

    def test_skip_on_malformed_metadata(self):
        for x in (None,1,"live"):
            self.assertIs(self.select([self.p],migration_only=x),self.chosen)
        self.assertIs(self.select([self.p],warnings=set()),self.chosen)

    def test_eligible_distinct_migration_pool_never_displaced(self):
        self.chosen[0]=self.p
        with patch.object(feeds,"canonical_pump_address",return_value=True):
            self.assertIs(self.select([pool(51,dex_id='pumpswap')],reviewed={MINT:9}),self.chosen)


class Schedule(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.state=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(feeds,'time',SimpleNamespace(time=lambda:NOW)))
        scanner=feeds.MarketFeeds(httpx.MockTransport(lambda _:self.fail('unexpected request')))
        self.scanner=await self.enterAsyncContext(scanner)
        scanner._quotes=AsyncMock(return_value=({},'none'))
        scanner._macros=AsyncMock(return_value=((None,'none',[]),)*2)
        scanner._inspect=AsyncMock(side_effect=lambda c:c)
        self.base=[pool(i,quote_mint=USDC,volume_5m=10000-i)for i in range(21,24)]
        self.p=pump()
        scanner._market=AsyncMock(return_value=({c.mint:c for c in [*self.base,self.p]},'public sample'))
        scanner.funded_search=scanner.migration_priority=True

    async def test_two_rounds_and_six_calls_only(self):
        def select(full,limit,cycle,reviewed,**kwargs):
            reviewed.update({c.mint:cycle for c in self.base})
            return self.base.copy()
        with patch.object(feeds,'_shortlist',side_effect=select):
            first=await self.scanner.scan([])
            second=await self.scanner.scan([])
        self.assertNotIn(MINT,{c.mint for c in first.candidates})
        self.assertIn(MINT,{c.mint for c in second.candidates})
        self.assertEqual(self.scanner._inspect.await_count,6)
        self.assertEqual(len(self.scanner.history),4)
        self.assertIn('outside migration coverage rotated',second.sources['Repeat checks'])
        self.assertEqual(sorted(self.scanner.reviewed.values()),[1,2,2,2])
        self.assertTrue(all(not c.migration_verified for c in second.candidates))

    async def test_idle_gate_resets_on_each_cycle(self):
        baseline=dict(mode='live',armed=True,authorized=True,entry_strategy=MARKET,
                      funded=True,stale=[],halt_until=0,positions=[],history=[],pending=False)
        book=baseline.copy()
        fake=SimpleNamespace(snapshot=lambda:book.copy(),voting_snapshot=lambda:book.copy(),held=lambda:[])
        p=Pipeline(self.state,fake)
        p.process=AsyncMock()
        p.warning_ready=True
        self.scanner.scan=AsyncMock(return_value=Batch(source='live'))
        for change in ({},dict(entry_strategy=ORIGINAL),dict(authorized=False),dict(armed=False),
                       dict(funded=False),dict(stale=['sol']),dict(positions=[{}]),dict(pending=True),
                       dict(pending=None),dict(halt_until=1),{}):
            book.update(baseline|change)
            await p.live_cycle(self.scanner)
            self.assertIs(self.scanner.migration_priority,not change)
        p.warning_ready=False
        await p.live_cycle(self.scanner)
        self.assertFalse(self.scanner.migration_priority)
        p.warning_ready=True
        p.status['scans']=[dict(approved=True)]
        await p.live_cycle(self.scanner)
        self.assertFalse(self.scanner.migration_priority)

    async def test_no_rotation_when_held(self):
        with patch.object(feeds,'rotate_warned_lead')as change:
            await self.scanner.scan([address(40)])
            await self.scanner.scan([],limit=2)
            self.scanner.funded_search=False
            await self.scanner.scan([])
            change.assert_not_called()
