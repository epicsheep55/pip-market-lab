"""Sealed synthetic searches, real quota journals and independent ballots."""
import json
import os
import sqlite3
import tempfile
import unittest
import httpx
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from core.pipeline import early_x_slot, x_slot
from core.voting_engine import VotingEngine
from data import social, weir, weir_quota as q, x_window
from data.mock import strong
from live.tokens import USDC, WSOL
from tests import test_weir as fixtures
from tests.test_migration import MINT, POOL, USDC_POOL
from tests.test_actionable_rank import address
from tests.test_weir import NOW, END
from tests.test_balance_votes import _funded


def post(i, age):
    entry = fixtures.post(i, age)
    entry["text"] = entry["text"].replace(fixtures.MINT, MINT)
    return entry


class EarlyReserve(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(q, "_PATH", Path(self.directory) / "weir.db"))
        self.enterContext(patch.object(q, "time", return_value=NOW))

    def read(self, stamp, costs, *, early=True):
        sample = q.start(50, stamp, early=early)
        for i, cost in enumerate(costs, 1):
            q.reserve(sample, i, stamp, 1800)
            if cost is not None:
                q.settle(sample, i, cost, stamp, 1800)
        return sample

    def test_actual_empty_read_allows_bounded_new_window_after_restart(self):
        self.assertEqual(self.read(NOW, [1]).size, 9)
        with self.assertRaises(q.Cooling):
            q.start(50, NOW + 1799, early=True)
        second = self.read(NOW + 1800, [9, 9, None])
        self.assertEqual((second.size, second.remaining), (8, 27))
        with self.assertRaises(q.ReservedForDecision):
            q.start(50, NOW + 4000, early=True)
        self.assertEqual(q.start(50, NOW + 4000).remaining, 22)

    def test_four_empty_requests_are_the_absolute_maximum(self):
        for i in range(4):
            self.read(NOW + i*1800, [1])
        with self.assertRaises(q.ReservedForDecision):
            q.start(50, NOW + 7200, early=True)

    def test_minimum_twenty_after_three_small_receipts(self):
        self.read(NOW, [1])
        self.read(NOW+1800, [1])
        self.read(NOW+3600, [1])
        self.read(NOW+5400, [9, 9, 9])
        self.assertEqual(q.start(50, NOW+7200).remaining, 20)

    def test_irregular_ledger_is_never_reinterpreted_as_empty(self):
        for i, (costs, early) in enumerate([([], True), ([None], True), ([1], False),
                                              ([1, 1], True), ([4], True)]):
            with self.subTest(i=i), patch.object(q, "_PATH", Path(self.directory) / f"case{i}.db"):
                self.read(NOW, costs, early=early)
                with self.assertRaises(q.ReservedForDecision):
                    q.start(50, NOW+1800, early=True)

    def test_seed_and_unconfirmed_cost_preserve_the_reserved_twenty(self):
        self.read(NOW, [3])
        second = q.start(50, NOW+1800, early=True)
        q.seed_usage(20, observed_at=NOW-7200)
        with self.assertRaises(q.Exhausted):
            q.reserve(second, 1, NOW+1800, 1800)

    def test_concurrent_restarts_claim_only_one_slot(self):
        self.read(NOW, [1])
        def claim(_):
            try:
                return int(q.start(50, NOW+1800, early=True).size == 8)
            except q.QuotaError:
                return 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(claim, range(8))), 1)


class SearchChecks(unittest.IsolatedAsyncioTestCase):
    handler = fixtures.FreeReader.handler
    client = fixtures.FreeReader.client
    paginate = fixtures.FreeReader.paginate
    used = fixtures.FreeReader.used

    async def asyncSetUp(self):
        await fixtures.FreeReader.asyncSetUp(self)
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.enterContext(patch.object(social.time, "time", return_value=NOW))
        self.clock = self.enterContext(patch.object(x_window, "time", return_value=NOW))
        self.ticks = self.enterContext(patch.object(x_window, "monotonic", return_value=1500))
        self.book = _funded("8.27", armed=True, authorized=True, pending=False)
        self.a = strong(NOW, source="live", mint=MINT, pair=USDC_POOL, quote_mint=USDC, ticket=.82,
                        impact_pct=.4, dev_at=None, dev_prior_launches=None,
                        x_at=None, x_mentions=None, x_independent=None, tg_at=None,
                        tg_mentions=None, tg_independent=None, tg_forwarded=None,
                        tg_x_copies=None, social_mentions=None, social_at=None,
                        social_velocity_pct=None, bot_pct=None)
        self.b = strong(NOW, source="live", mint=address(3), pair=address(4), ticket=.82,
                        quote_mint=WSOL, dev_at=None, dev_prior_launches=None,
                        x_at=None, x_mentions=None, x_independent=None, tg_at=None,
                        tg_mentions=None, tg_independent=None, tg_forwarded=None)
        self.recent = [post(i, i*14) for i in range(1, 21)]
        self.prior = [post(i, 301+i) for i in range(21, 26)]

    async def cached(self, recent=None):
        self.paginate([self.recent[:10] if recent is None else recent, self.prior])
        client = await self.client()
        first = await social.enrich_social(client, self.a, x_reader=weir.weir_reader, reuse_weir=True)
        self.assertNotIn("Public observation", str(first))
        return client

    async def test_wait_outlives_http_client_without_refunding_uncertain_search(self):
        previous = self.override
        def delayed(req):
            if req.method == "GET":
                from email.utils import formatdate
                return httpx.Response(200, headers={"Date":formatdate(NOW, usegmt=True)},
                                      json={"data":self.usage,"meta":{"requestId":"check"}})
            return httpx.Response(429,headers={"Retry-After":"17200"})
        self.override = delayed
        with self.assertRaisesRegex(weir.WeirUnavailable, "rate limited"):
            await weir.weir_reader(await self.client(), MINT, END, early=True)
        self.override = previous
        self.assertEqual((self.used(),len(self.seen)),(10,2))
        with self.assertRaises(q.Cooling) as paused:
            q.start(50,NOW+17200-1)
        self.assertGreaterEqual(paused.exception.seconds,1)
        self.assertEqual(q.start(50,NOW+17200).remaining,40)

    async def test_terminal_third_page_keeps_query_and_receipts(self):
        self.paginate([self.recent, self.prior, []])
        c = await self.client()
        header, rows = await weir.weir_reader(c, MINT, END)
        self.assertEqual((header["events"], len(rows), self.used()), (25, 25, 28))
        self.assertEqual([req.method for req in self.seen], ["GET","POST"]*3)
        bodies = [json.loads(req.content) for req in self.seen if req.method == "POST"]
        self.assertEqual([body.pop("cursor", "") for body in bodies], ["","opaque.value=1","opaque.value=2"])
        self.assertEqual(bodies, [bodies[0]]*3)
        self.assertEqual(bodies[0]["limit"], 20)

    async def test_no_terminal_cursor_or_overlapping_page_never_proves_coverage(self):
        for third, more in [([], True), ([self.prior[-1]], False), ([post(50, 5)], False)]:
            self.paginate([self.recent, self.prior, third], extra=more)
            with self.assertRaises(weir.WeirUnavailable):
                await weir.weir_reader(await self.client(), MINT, END)
            self.assertLessEqual(self.used(), 29)

    async def test_deciding_search_requires_room_for_the_whole_last_page(self):
        self.paginate([self.recent, self.prior, []])
        client = await self.client()
        q.seed_usage(3, observed_at=NOW-3600)
        with self.assertRaises(weir.WeirUnavailable):
            await weir.weir_reader(client, MINT, END)
        self.assertEqual((len(self.seen), self.used()), (4, 30))

    async def test_missing_last_receipt_holds_maximum(self):
        self.paginate([self.recent, self.prior, TimeoutError()])
        with self.assertRaises(weir.WeirUnavailable):
            await weir.weir_reader(await self.client(), MINT, END)
        self.assertEqual(self.used(), 48)
        with closing(sqlite3.connect(q._PATH)) as db:
            self.assertEqual(db.execute("SELECT held,billed FROM quota WHERE page=3").fetchall(), [(21,None)])

    async def test_two_nines_favor_scoped_sample_and_still_require_a_fresh_vote(self):
        client = await self.cached()
        self.assertEqual(await x_slot([self.a, self.b], self.book, NOW), 1)
        self.assertEqual(await x_slot([self.a, self.b], self.book, NOW, client=client), 0)
        actual = await social.enrich_social(client, self.a, x_reader=weir.weir_reader, reuse_weir=True)
        self.assertIn("X window reused", actual.notes)
        result, _ = await VotingEngine().evaluate(actual, self.book, NOW)
        self.assertEqual((result.yes, result.approved, self.used()), (10, True, 17))
        bad = replace(self.a, top10_pct=80)
        self.assertEqual(await x_slot([bad, self.b], self.book, NOW, client=client), 1)
        rejected, _ = await VotingEngine().evaluate(replace(actual, top10_pct=80), self.book, NOW)
        self.assertFalse(rejected.approved)
        self.assertIn('RUG_GUARD', rejected.vetoes)

    async def test_cached_eight_never_delays_a_nine(self):
        c = await self.cached()
        eight = replace(self.a, whale_dominance_pct=70.)
        self.assertTrue(x_window.matching_window(c, eight, NOW))
        self.assertEqual(await x_slot([eight, self.b], self.book, NOW, client=c), 1)

    async def test_tie_rejects_stale_wrong_or_insufficient_windows(self):
        c = await self.cached()
        for diff in (dict(pair="other",quote_pool="other"), dict(quote_pool="mismatch"),
                     dict(quote_mint=WSOL),dict(mint=USDC),dict(dex_id="other")):
            self.assertFalse(x_window.matching_window(c, replace(self.a, **diff), NOW))
        with patch.dict(self.env, {"WEIR_API_KEY":"weir_test_unrelated-key-for-offline-tests"}):
            self.assertFalse(x_window.matching_window(c, self.a, NOW))
        self.ticks.return_value += 4
        self.assertFalse(x_window.matching_window(c, self.a, NOW))
        self.ticks.return_value += 72
        self.clock.return_value += 76
        self.assertFalse(x_window.matching_window(c, self.a, NOW+76))
        self.clock.return_value = NOW
        weak = await self.cached(self.recent[:9])
        self.assertFalse(x_window.matching_window(weak, self.a, NOW))

    async def test_early_eight_needs_both_a_fresh_third_buyer_and_new_quote_for_ten(self):
        # After one empty, receipted search, an exact token can still qualify.
        with patch.object(q, "time", return_value=NOW-3600):
            empty = q.start(50, NOW-3600, early=True)
            q.reserve(empty, 1, NOW-3600, 1800)
            q.settle(empty, 1, 1, NOW-3600, 1800)
        self.paginate([self.recent[:8], self.recent[8:10] + self.prior, []])
        client = await self.client(shared=True)
        def snapshot(now, buyers, ticket):
            return strong(now, source="live", mint=MINT, pair=POOL, quote_mint=WSOL,
                          ticket=ticket, whale_wallets=buyers, whale_net_usd=1200,
                          whale_dominance_pct=40. if buyers==3 else 60.,
                          dev_at=None, dev_prior_launches=None, x_link="",
                          x_at=None, x_mentions=None, x_independent=None, tg_at=None,
                          tg_mentions=None, tg_independent=None, tg_forwarded=None,
                          tg_x_copies=None, social_mentions=None, social_at=None,
                          social_velocity_pct=None, bot_pct=None)
        voter = VotingEngine()
        token = snapshot(NOW,2,.62)
        self.assertEqual((await voter.evaluate(token,self.book,NOW))[0].yes,8)
        self.assertEqual(await early_x_slot([token],self.book,NOW),0)
        x = await social.enrich_social(client, token, x_reader=weir.weir_reader,
                                       early=True, reuse_weir=True)
        nine, plan = await voter.evaluate(x, self.book, NOW)
        self.assertEqual((nine.yes, nine.approved,plan.amount,self.used()), (9,False,.62,19))
        self.assertEqual([json.loads(req.content)['limit'] for req in self.seen if req.method=='POST'], [8]*3)
        x_window.mark_near_miss(client,x,nine)
        self.clock.return_value += 30
        self.ticks.return_value += 30
        self.wall.return_value += 30
        future = NOW+30
        self.enterContext(patch.object(social.time,"time",return_value=future))
        new = snapshot(future,3,.82)
        self.assertEqual(x_window.take_revisit(client,[new],future),((new.mint,new.pair),))
        self.assertEqual(x_window.take_revisit(client,[new],future),())
        for fresh, expected in ((snapshot(future,2,.62),False),
                                (snapshot(future,3,.62),False),(new,True)):
            with self.subTest(three=fresh.whale_wallets==3, valid=expected):
                second = await social.enrich_social(client,fresh,x_reader=weir.weir_reader,reuse_weir=True)
                vote, _ = await voter.evaluate(second,self.book,future)
                self.assertEqual(vote.approved,expected)
                self.assertEqual(second.x_at,x.x_at)
                self.assertIn("X window reused",second.notes)
        self.assertEqual((vote.yes,self.used(),len(self.seen)),(10,19,6))

    async def test_upper_size_or_direct_before_a_verified_developing_eight(self):
        direct = replace(self.a, whale_dominance_pct=70)
        rising = strong(NOW, source="live", mint=MINT, pair=POOL, quote_mint=WSOL, ticket=.62,
                        whale_wallets=1, whale_net_usd=262.02, whale_dominance_pct=100.,
                        dev_at=None, dev_prior_launches=None, x_link="https://x.com/a/status/6",
                        x_at=None, tg_at=None, x_independent=None, tg_independent=None)
        self.assertEqual(await early_x_slot([rising], self.book, NOW), 0)
        self.assertEqual(await early_x_slot([rising,direct], self.book, NOW), 1)
        self.assertIsNone(await early_x_slot([rising,self.b], self.book, NOW))
        for diff in (dict(whale_net_usd=249.9),dict(whale_wallets=0),dict(impact_pct=1.01),
                     dict(dev_rugs=1),dict(dev_dumps=1),dict(liquidity_usd=99_999),
                     dict(volatility_pct=14),dict(migration_verified=False),dict(sale_at=None)):
            with self.subTest(diff=diff):
                self.assertIsNone(await early_x_slot([replace(rising, **diff)], self.book, NOW))
