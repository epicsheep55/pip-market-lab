"""Research copy only. No account, signer, posting API, or public network."""
from dataclasses import asdict, replace
from itertools import product
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from core.models import AGENTS, Batch, MAX_AGE
from core.pipeline import Pipeline, deferred_quotes, unreachable, x_priority
from core.voting_engine import VotingEngine
from data.feeds import _rotate, _shortlist
from data.review_memory import HARD_SECONDS, SOFT_SECONDS, load_history, remember
from data.mock import strong
from live.tokens import USDC, WSOL

T = 1800000000
BOOK = {"equity": 10, "cash": 10, "positions": [], "armed": True, "mode": "live"}


def coin(i=0, t=T, **kw):
    return replace(strong(t), **dict(dict(mint=f"asset{i}", symbol="TWIN", source="live",
                   pair=f"pool{i}", quote_mint=WSOL, volume_5m=22000-500*i), **kw))


def refusal(c, t=T, why="concentrated"):
    evidence = asdict(c)
    if why == "concentrated":
        evidence["largest_pct"] = 12
    if why == "route":
        evidence["quote_status"] = "entry unsupported SOL bridge"
    negatives = {"MACRO_CHIEF", "DEV_WATCHER", "WHALE_TRACKER", "VOLUME_ANALYST",
                 "X_SENTIMENT", "TG_SCANNER", "SNIPER_EXEC", "EXIT_MANAGER"}
    if why == "concentrated":
        negatives.add("RUG_GUARD")
    votes = [{"agent": a, "vote": "NO" if a in negatives else "YES"} for a in AGENTS]
    return dict(roster="flip12-v1", source="live", event="skip", approved=False, entered=False,
                mint=c.mint, at=t, votes=votes, yes=12-len(negatives), faults=[],
                vetoes=[a for a in ("RUG_GUARD", "MACRO_CHIEF") if a in negatives], evidence=evidence)


class MemoryTests(TestCase):
    def setUp(self):
        self.pool = [coin(i) for i in range(6)]
        self.first = self.pool[0]
        self.key = self.first.mint, self.first.pair
        self.history = {}
        remember(self.history, refusal(self.first), T)

    def test_leaders_and_rotation_yield_without_changing_fresh_candidates(self):
        remaining, n = _rotate(self.pool, 3, self.history, (), T+30)
        self.assertEqual(n, 1)
        self.assertNotIn(self.first, remaining)
        picks = _shortlist(remaining, 3, 2, {})
        self.assertEqual(len({c.mint for c in picks}), 3)
        self.assertTrue(all(any(p is c for c in self.pool) for p in picks))
        self.assertEqual(self.first.symbol, picks[0].symbol)
        self.assertNotEqual(self.first.mint, picks[0].mint)
        self.assertEqual(self.history[self.key].at, T)

    def test_unchanged_no_does_not_extend_expiry_and_pool_venue_scope(self):
        h = self.history[self.key]
        for tick in (1, 70, HARD_SECONDS-1):
            self.assertEqual(h.penalty(coin(t=T+tick), T+tick), 2)
        self.assertEqual(h.penalty(coin(t=T+301), T+301), 0)
        for changed in (dict(pair="new"), dict(dex_id="raydium"), dict(quote_mint=USDC),
                        dict(mint="different"), dict(source="mock")):
            new = replace(self.first, **changed)
            self.assertIn(new, _rotate([new, *self.pool[1:]], 3, self.history, (), T)[0])

    def test_unfinished_creator_check_reserves_one_slot(self):
        remaining, n = _rotate(self.pool, 3, self.history, (self.key,), T)
        self.assertEqual(n, 0)
        self.assertIn(self.first, remaining)

    def test_never_promote_stale_thin_inactive_or_untested_fillers(self):
        for changes in (dict(liquidity_usd=24999), dict(volume_5m=999), dict(age_minutes=9),
                        dict(sells_5m=0), dict(observed_at=T-MAX_AGE-1), dict(source="mock"),
                        dict(age_minutes=2000, volume_1h=500000, change_5m=-1),
                        dict(age_minutes=2000, volume_1h=500000, buys_5m=1, sells_5m=1)):
            pool = self.pool[:3]+[replace(self.pool[3], **changes)]
            self.assertEqual(_rotate(pool, 3, self.history, (), T), (pool[1:3], 1))
        self.assertEqual(_rotate(self.pool[:3], 3, self.history, (), T), (self.pool[:3], 0))

    def test_older_alternative_is_substantial_and_direct_pool_breaks_tie(self):
        extra = coin(4, age_minutes=4000, volume_1h=700000)
        direct = replace(coin(5, age_minutes=4000, volume_1h=700000), quote_mint=USDC)
        pool = self.pool[:3] + [extra, direct]
        picks, n = _rotate(pool, 3, self.history, (), T)
        self.assertEqual(n, 1)
        self.assertIn(direct, picks)
        self.assertNotIn(extra, picks)
        other, _ = _rotate(pool, 3, self.history, (), T, {direct.mint: 10})
        self.assertIn(extra, other)

    def test_soft_recheck_requires_twice_and_wakes_for_changes(self):
        mem = {}
        for t in (T-70, T):
            remember(mem, refusal(coin(t=t), t, "route"), t)
            self.assertEqual(mem[self.key].penalty(coin(t=t), t), int(t==T))
        for changed in (dict(price=1.07), dict(volume_5m=30000), dict(liquidity_usd=160000)):
            self.assertEqual(mem[self.key].penalty(replace(self.first, **changed), T+30), 0)
        self.assertEqual(mem[self.key].penalty(coin(t=T+SOFT_SECONDS+1), T+SOFT_SECONDS+1), 0)
        self.assertEqual(mem[self.key].penalty(coin(t=T), T-2), 0)

    def test_never_reuse_an_approval_unknown_vote_or_fault_to_delay_an_entry(self):
        for override in (dict(approved=True), dict(entered=True), dict(votes=[]),
                         dict(yes=12), dict(faults=["worker error"]), dict(event="other")):
            m = {}
            remember(m, refusal(self.first), T)
            remember(m, dict(refusal(coin(t=T+5), T+5), **override), T+5)
            self.assertFalse(m)

    def test_restart_sees_valid_recent_records_across_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp)/"decisions.jsonl"
            log.with_suffix(".1.jsonl").write_text(json.dumps(refusal(coin(t=T-90),T-90,"route"))+"\n")
            log.write_text("\n".join(["{", "null", json.dumps(refusal(self.first,T,"route")), "truncated"]))
            self.assertEqual(load_history(log, T)[self.key].penalty(self.first, T), 1)
            self.assertEqual(load_history(log, T+700), {})

    def test_all_delayed_retains_one_live_recheck_and_doesnt_pad_the_scan(self):
        for i,c in enumerate(self.pool):
            remember(self.history, refusal(c), T)
        remain,n = _rotate(self.pool, 3, self.history, (), T)
        self.assertEqual(n, 5)
        self.assertEqual(len(remain), 1)

    def test_unstable_route_alone_never_delays_a_candidate(self):
        m = {}
        for t in (T-65,T):
            row = refusal(coin(t=t), t, "route")
            row["votes"][0]["vote"] = "YES"
            row["yes"] += 1
            remember(m, row, t)
        self.assertFalse(m)

    def test_no_substitution_by_an_unsupported_exchange_or_base_token(self):
        for changes in (dict(quote_mint="foreign"), dict(dex_id="other")):
            pool = self.pool[:3] + [replace(self.pool[4], **changes)]
            self.assertEqual(_rotate(pool, 3, self.history, (), T), (pool[1:3],1))

    def test_mixed_history_always_returns_some_current_research_without_duplicates(self):
        import random
        rng = random.Random(6173)
        for _ in range(250):
            size = rng.randrange(1, 18)
            n = rng.randrange(1, 7)
            pool = [coin(i, age_minutes=rng.choice([50,100,10000])) for i in range(size)]
            h = {}
            for c in pool:
                if rng.random() < .7:
                    remember(h, refusal(c), T)
            remaining, _ = _rotate(pool, n, h, (), T+10)
            selected = _shortlist(remaining, n, 9, {})
            self.assertTrue(1 <= len(selected) <= n)
            self.assertEqual(len(selected), len({c.mint for c in selected}))
            self.assertTrue(all(any(c is original for original in pool) for c in selected))


class QuoteBudgetTests(IsolatedAsyncioTestCase):
    async def test_upper_bound_matches_real_immutable_voters_across_boundaries(self):
        for dev, wallets, multiplier, buyer, share in product((None,0,1),(None,2,3),
                                                              (1.49,1.5),(9,13),(51.9,52)):
            token = coin(dev_prior_launches=dev, whale_wallets=wallets,
                         buys_5m=buyer, sells_5m=9, buy_share_pct=share,
                         volume_5m=8000*multiplier)
            d, _ = await VotingEngine().evaluate(token, BOOK, T)
            self.assertEqual(len(d.votes), 12)
            self.assertFalse(d.faults)
            if unreachable(token):
                nos = {v["agent"] for v in d.votes if v["vote"] == "NO"}
                self.assertTrue({"DEV_WATCHER","VOLUME_ANALYST","WHALE_TRACKER"} <= nos)
                self.assertLess(d.yes,10)
                self.assertFalse(d.approved)
            if d.approved:
                self.assertEqual(deferred_quotes([token],BOOK,1,T),set())

    def test_skip_only_guaranteed_failures_and_keep_a_bounded_diagnostic(self):
        poor = coin(whale_wallets=0, dev_prior_launches=None, volume_windows=0)
        self.assertEqual(deferred_quotes([poor]*3,BOOK,1,T),{0,1,2})
        self.assertEqual(deferred_quotes([poor]*3,BOOK,5,T),{1,2})
        self.assertEqual(deferred_quotes([poor]*3,BOOK,10,T),{0,2})
        self.assertEqual(deferred_quotes([poor,coin()],BOOK,5,T),{0})
        self.assertFalse(deferred_quotes([poor],{**BOOK,"reference_only":True},1,T))
        self.assertFalse(deferred_quotes([poor],{**BOOK,"armed":False},1,T))

    def test_automatic_x_ignores_funded_vetoes_and_impossible_quorums(self):
        good = replace(strong(T), source="live")
        for changed in (dict(impact_pct=2.32),dict(seller_wallets=0), dict(sale_at=T-121),
                        dict(dev_prior_launches=0, volume_windows=None, whale_net_usd=0)):
            bad = replace(good, **changed)
            self.assertIsNone(x_priority([bad],BOOK,T))
            self.assertEqual(x_priority([bad,good],BOOK,T),1)
        self.assertEqual(x_priority([replace(good,impact_pct=2.32)],
                                    {**BOOK,"armed":False},T),0)

    async def test_no_quote_no_network_no_stale_route_but_all_voters_respond(self):
        with tempfile.TemporaryDirectory() as tmp:
            account = SimpleNamespace(snapshot=lambda:dict(BOOK,history=[]),
                                      voting_snapshot=lambda:dict(BOOK))
            pipe = Pipeline(Path(tmp),account)
            for i, c in enumerate((coin(sale_at=None),coin(dev_prior_launches=None,
                                       whale_wallets=1,volume_windows=0)),1):
                with (patch("core.pipeline.time",SimpleNamespace(time=lambda:T)),
                      patch.object(pipe,"_complete",AsyncMock(return_value=c)),
                      patch.object(pipe,"_social",side_effect=lambda client,t,selected=True:t),
                      patch("core.pipeline.enrich_quotes",new_callable=AsyncMock) as network):
                    await pipe.process(Batch(source="live",candidates=[c]),client=object(),now=T)
                    network.assert_not_awaited()
                scan=pipe.status["scans"][0]
                self.assertEqual(len(scan["votes"]),12)
                self.assertFalse(scan["approved"])
                self.assertFalse(scan["quote_coverage"])
                self.assertIn("MACRO_CHIEF",scan["vetoes"])
                self.assertIn("sale" if i==1 else "deferred",scan["quote_status"])
