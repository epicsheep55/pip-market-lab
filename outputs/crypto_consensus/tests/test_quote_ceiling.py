"""The planner may only save a call when the twelve real voters cannot reach ten."""
from dataclasses import replace
from itertools import product
from unittest import IsolatedAsyncioTestCase

from core.pipeline import below_quote_threshold, deferred_quotes
from core.voting_engine import VotingEngine
from tests.test_scout_review import coin, BOOK, T
from agents.market import entry_signal, ENTRY_READY
from data.mock import strong

class IndependentMisses(IsolatedAsyncioTestCase):
    async def test_proof_for_all_independent_combinations(self):
        engine=VotingEngine()
        base=replace(strong(T),source="live")
        self.assertEqual(entry_signal(base)[0],ENTRY_READY)
        for whale,dev,tape,chart,migration in product((False,True),repeat=5):
            with self.subTest(whale=whale,dev=dev,tape=tape,chart=chart,migration=migration):
                # A fresh perfect route and both social votes give the upper bound.
                c=replace(base,
                     whale_wallets=base.whale_wallets if whale else 1,
                     dev_at=T if dev else None,
                     volume_windows=base.volume_windows if tape else 0,
                     closes=base.closes if chart else (),
                     migration_verified=True if migration else None)
                d,p=await engine.evaluate(c,BOOK,T)
                self.assertFalse(d.faults)
                self.assertEqual(len(d.votes),12)
                fails={v['agent'] for v in d.votes if v['vote']=='NO'}
                self.assertEqual(below_quote_threshold(c),sum((whale,dev,tape,chart,migration))<3)
                if below_quote_threshold(c):
                    self.assertGreaterEqual(len(fails),3)
                    self.assertFalse(d.approved)
                if d.approved:
                    self.assertFalse(deferred_quotes([c],BOOK,2,T))

    async def test_never_cut_an_actual_ten_vote_path(self):
        base=replace(strong(T),source="live")
        voters=VotingEngine()
        for loss in [dict(dev_at=None,closes=()),dict(dev_at=None,migration_verified=None),
                     dict(migration_verified=None,closes=()),dict(volume_windows=0,dev_at=None)]:
            c=replace(base,**loss)
            d,_=await voters.evaluate(c,BOOK,T)
            self.assertEqual(d.yes,10)
            self.assertTrue(d.approved)
            self.assertFalse(deferred_quotes([c],BOOK,9,T))

    def test_health_probe_and_watch_mode_survive(self):
        bad=[coin(i,dev_at=None,volume_windows=None,closes=()) for i in range(3)]
        self.assertEqual(deferred_quotes(bad,BOOK,2,T),{0,1,2})
        self.assertEqual(deferred_quotes(bad,BOOK,5,T),{1,2})
        self.assertEqual(deferred_quotes(bad,BOOK,10,T),{0,2})
        self.assertFalse(deferred_quotes(bad,BOOK | {'armed':False},2,T))
        self.assertFalse(deferred_quotes(bad,BOOK | {'reference_only':True},2,T))

    def test_adverse_creator_evidence_cannot_be_cleaned_by_a_route(self):
        for flag in ['dev_dumps','dev_rugs']:
            adverse=coin(volume_windows=1,migration_verified=None,**{flag:1})
            self.assertTrue(below_quote_threshold(adverse))
            self.assertFalse(below_quote_threshold(replace(adverse,**{flag:0})))


    async def test_seven_vote_review_can_still_prioritize_unfinished_history(self):
        base=replace(strong(T,ticket=.75),source="live",dev_at=None,dev_prior_launches=None,
                     x_at=None,tg_at=None,whale_wallets=2,closes=())
        engine=VotingEngine()
        for progress in ["creator transactions verified 325/546, extended public review",
                         "creator transaction check pending, 13/90 verified",
                         "creator signature check pending"]:
            c=replace(base,dev_status=progress)
            decision,_=await engine.evaluate(c,BOOK | {'sol_price':59.},T)
            self.assertEqual(decision.yes,7)
            self.assertFalse(decision.vetoes)
            self.assertFalse(decision.approved)
            self.assertTrue(below_quote_threshold(c))
            self.assertFalse(deferred_quotes([c],BOOK,2,T))
            self.assertEqual(deferred_quotes([replace(c,volume_windows=None)],BOOK,2,T),{0})

    def test_unverifiable_signer_saves_only_impossible_probes(self):
        from data.issuer_status import OFF_CURVE, PUMP_SHARING
        for reason in (OFF_CURVE, PUMP_SHARING):
            c=replace(strong(T),source="live",dev_at=None,dev_prior_launches=None,dev_status=reason)
            self.assertFalse(deferred_quotes([c],BOOK,3,T))
            self.assertFalse(deferred_quotes([replace(c,whale_wallets=2)],BOOK,3,T))
            self.assertEqual(deferred_quotes([replace(c,whale_wallets=2,closes=())],BOOK,3,T),{0})

    def test_fee_account_does_not_hide_low_cost_route_coverage(self):
        from tests.test_migration import MINT, POOL
        from data.issuer_status import PUMP_SHARING
        from live.tokens import WSOL

        c=replace(strong(T),source="live",dex_id="pumpswap",mint=MINT,pair=POOL,quote_mint=WSOL,
                  price=.002,liquidity_usd=120000,closes=(),whale_wallets=2,
                  dev_at=None,dev_prior_launches=None,dev_status=PUMP_SHARING)
        book=BOOK|dict(authorized=True,funded=True,sol_price=60.)
        self.assertTrue(below_quote_threshold(c))
        self.assertFalse(deferred_quotes([c], book, 3,T))
        for updates in (dict(price=.0001),dict(liquidity_usd=50000),dict(volume_windows=0)):
            self.assertEqual(deferred_quotes([replace(c,**updates)],book,3,T),{0})

    def test_immutable_overflow_receives_no_unfinished_issuer_exception(self):
        c=replace(strong(T),source="live",dev_at=None,dev_prior_launches=None,whale_wallets=2,
                  closes=(),dev_status="review limit reached at 999 signatures, earlier history unknown")
        self.assertEqual(deferred_quotes([c],BOOK,2,T),{0})
        self.assertFalse(deferred_quotes([c],BOOK,5,T))

    async def test_priority_label_is_never_a_risk_or_sale_override(self):
        from core.pipeline import Pipeline
        from unittest.mock import patch, AsyncMock
        from types import SimpleNamespace
        c=replace(strong(T),source="live",dev_at=None,dev_prior_launches=None,whale_wallets=2,
                  closes=(),dev_status="creator transactions verified 100/500")
        for unusable in (replace(c,mint_disabled=False),replace(c,sale_at=None),
                         replace(c,migration_verified=False)):
            self.assertFalse(deferred_quotes([unusable],BOOK,2,T))
            with patch('core.pipeline.enrich_quotes',new_callable=AsyncMock) as check, \
                 patch('core.pipeline.time',SimpleNamespace(time=lambda:T)):
                result=await Pipeline._routes(None,object(),unusable,BOOK)
                check.assert_not_awaited()
                self.assertFalse(result.quote_full)
                self.assertTrue(result.quote_status.startswith('Quote skipped'))
        fixed=replace(c,dev_status="review limit reached at 600 successful transactions")
        self.assertEqual(deferred_quotes([fixed,c],BOOK,2,T),{0})


    async def test_unknown_creator_identity_preserves_diagnostic_before_any_progress(self):
        base=replace(strong(T),source="live",dev_at=None,dev_prior_launches=None,
                     x_at=None,tg_at=None,volume_windows=0,closes=())
        for status in ("current signed mint creation could not be verified",
                       "creator transaction history unavailable or truncated",
                       "temporary error", ""):
            c=replace(base,dev_status=status)
            vote,_=await VotingEngine().evaluate(c,BOOK,T)
            self.assertFalse(vote.approved)
            self.assertTrue(below_quote_threshold(c))
            self.assertFalse(deferred_quotes([c],BOOK,3,T))
            self.assertEqual(deferred_quotes([replace(c,whale_wallets=0)],BOOK,3,T),{0})
        for status in ("review limit reached at 999 signatures, earlier history unknown",
                       "review limit reached at 600 successful transactions"):
            self.assertEqual(deferred_quotes([replace(base,dev_status=status)],BOOK,3,T),{0})
