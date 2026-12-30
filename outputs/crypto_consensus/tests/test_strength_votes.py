"""Synthetic pool history and votes only. Spawned workers use an isolated temporary folder."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from agents.common import Context, missing
from agents.registry import VOTERS
from agents.strength import History, holders, point, qualified, stability, strength
from agents.trade import make_plan
from core.limits import BALANCE
from core.models import AGENTS
from core.voting_engine import VotingEngine, valid
from core.workers import VoterPool
from data.mock import strong


NOW = 1_800_000_000
BOOK = dict(equity=10, cash=10, positions=(), sol_price=60)
ROLES = {"X_SENTIMENT": strength, "TG_SCANNER": stability, "DEV_WATCHER": holders}


def token(**changes):
    # The live label exercises the admission rules on entirely fictional data.
    fields = dict(source="live", price=1.04, token_program="test-program", quote_mint="test-quote",
                  x_at=None, x_mentions=None, tg_at=None, tg_mentions=None,
                  dev_at=None, dev_prior_launches=None, dev_rugs=None, dev_dumps=None,
                  dev_status="Incomplete history")
    return strong(NOW, **(fields | changes))


def history(c, *, prices=(1., 1.02), offsets=(600, 300)):
    previous = tuple(point(replace(c, observed_at=NOW - age, audit_at=NOW - age, price=price),
                           i, NOW - age)
                     for i, (age, price) in enumerate(zip(offsets, prices, strict=True), 1))
    return History(point(c, 10, NOW), previous, flagged=False, verified=True)


def context(c, h=None, **options):
    return Context(c, make_plan(c, BOOK), NOW, 10, 10, 0,
                   market=history(c) if h is None else h, **options)


class MarketReadings(unittest.TestCase):
    def test_price_requires_two_rises_with_inclusive_total_and_step_limits(self):
        for middle, last, expected in (
                (1.005, 1.01, "YES"), (1.05, 1.12, "YES"), (1.005, 1.009999, "NO"),
                (1.05, 1.120001, "NO"), (1., 1.04, "NO"), (1.05, 1.04, "NO"),
                (1.04, 1.04, "NO"), (True, 1.04, "NO"), (float("nan"), 1.04, "NO")):
            with self.subTest(middle=middle, last=last):
                c = token(price=last)
                self.assertEqual(strength(context(c, history(c, prices=(1., middle))))["vote"], expected)
        c = token()
        for offsets, expected in (((600, 300), "YES"), ((1200, 600), "YES"),
                                  ((600, 299), "NO"), ((901, 300), "NO"), ((1201, 601), "NO")):
            with self.subTest(offsets=offsets):
                self.assertEqual(strength(context(c, history(c, offsets=offsets)))["vote"], expected)

    def test_pool_depth_accounts_for_price_and_every_intervening_sample(self):
        for last, depth, expected in ((1., 114000, "YES"), (1., 113999.99, "NO"),
                                      (1.1025, 118800, "NO"), (1.1025, 120000, "YES")):
            with self.subTest(last=last, depth=depth):
                c = token(price=last, liquidity_usd=depth)
                h = history(c, prices=(1., 1.))
                h = replace(h, previous=tuple(replace(x, depth=120000) for x in h.previous))
                self.assertEqual(stability(context(c, h))["vote"], expected)
        c = token()
        h = history(c)
        first, mid = h.previous
        for depth in (90000, None, 0, True, float("inf")):
            with self.subTest(depth=depth):
                changed = replace(h, previous=(first, replace(mid, depth=depth)))
                self.assertEqual(stability(context(c, changed))["vote"], "NO")

    def test_holder_percentage_points_and_historical_authority_checks(self):
        c = token(top10_pct=28., largest_pct=5.5)
        h = history(c)
        first, mid = h.previous
        for top, largest, expected in ((27.5, 5.25, "YES"), (27.49999, 5.25, "NO"),
                                       (27.5, 5.24999, "NO"), (29., 6., "YES")):
            with self.subTest(top=top, largest=largest):
                prior = replace(first, top=top, largest=largest)
                view = context(c, replace(h, previous=(prior, mid)))
                self.assertEqual(holders(view)["vote"], expected)
        for fields in (dict(safe=False), dict(mint_disabled=False), dict(freeze_disabled=None),
                       dict(top=None), dict(largest=True), dict(largest=31.), dict(top=float("nan"))):
            with self.subTest(fields=fields):
                changed = replace(h, previous=(first, replace(mid, **fields)))
                self.assertEqual(holders(context(c, changed))["vote"], "NO")

    def test_missing_stale_or_mismatched_market_proof_never_scores(self):
        c = token()
        h = history(c)
        a, b = h.previous
        contexts = [context(c, replace(h, previous=(b,))), context(c, replace(h, verified=False)),
                    context(c, h, reference_only=True), context(replace(c, source="mock"), h),
                    context(replace(c, price=1.05), h),
                    context(c, replace(h, current=replace(h.current, at=NOW - 30.01))),
                    context(c, replace(h, current=replace(h.current, at=NOW + 1))),
                    context(token(observed_at=NOW - 90.01)), context(token(audit_at=NOW - 120.01)),
                    context(c, replace(h, previous=(a, replace(b, cycle=a.cycle)))),
                    context(c, replace(h, previous=(a, replace(b, at=a.at)))),
                    context(c, replace(h, previous=(b, a))),
                    context(c, replace(h, previous=(replace(a, at=NOW - 3601), b)))]
        for field in ("mint", "pair", "quote_mint", "dex_id", "token_program"):
            other = point(replace(c, **{field: "other"}), a.cycle, a.at)
            contexts.append(context(c, replace(h, previous=(replace(a, pool=other.pool), b))))
        for i, ctx in enumerate(contexts):
            for name, rule in ROLES.items():
                with self.subTest(case=i, name=name):
                    ballot = rule(ctx)
                    self.assertTrue(valid(ballot, name))
                    self.assertEqual(ballot["vote"], "NO")

    def test_repeated_source_stamps_cannot_supply_new_or_conflicting_evidence(self):
        c = token()
        h = history(c)
        a, b = h.previous
        copy = replace(b, at=b.at + 1, cycle=3)
        # Two unique samples that span ten minutes still cannot count as three.
        duplicate = replace(a, at=a.at + 1, cycle=2)
        for rule in ROLES.values():
            self.assertEqual(rule(context(c, replace(h, previous=(a, duplicate))))["vote"], "NO")
            self.assertEqual(rule(context(c, replace(h, previous=(a, b, copy))))["vote"], "YES")
        for fields, rejected in ((dict(price=1.03), {strength, stability}),
                                 (dict(top=30.), {holders}), (dict(safe=1), {holders})):
            with self.subTest(fields=fields):
                ctx = context(c, replace(h, previous=(a, b, replace(copy, **fields))))
                self.assertEqual({f for f in ROLES.values() if f(ctx)["vote"] == "NO"}, rejected)

    def test_source_freshness_is_independent_of_when_the_record_was_saved(self):
        c = token()
        h = history(c)
        a, b = h.previous
        for field, rejected in (("observed_at", {strength, stability}), ("audit_at", {holders})):
            for age, expected in ((120, set()), (120.01, rejected), (-1, rejected)):
                with self.subTest(source=field, age=age):
                    prior = replace(a, **{field: a.at - age})
                    ctx = context(c, replace(h, previous=(prior, b)))
                    self.assertEqual({f for f in ROLES.values() if f(ctx)["vote"] == "NO"}, expected)
        for age, expected in ((30, "YES"), (30.01, "NO")):
            ctx = replace(context(c), now=NOW + age)
            self.assertEqual([rule(ctx)["vote"] for rule in ROLES.values()], [expected] * 3)


class MarketBallots(unittest.IsolatedAsyncioTestCase):
    async def test_strategy_is_explicit_and_only_replaces_three_votes(self):
        engine = VotingEngine()
        c = token()
        original, plan = await engine.evaluate(c, BOOK, NOW)
        new, target = await engine.evaluate(c, BOOK, NOW, market=history(c))
        self.assertEqual(plan, target)
        self.assertEqual(new.binding, (c, target))
        self.assertEqual((original.yes, original.approved), (9, False))
        self.assertEqual((new.yes, new.approved, new.faults, new.vetoes), (12, True, (), ()))
        self.assertEqual(tuple(v["agent"] for v in new.votes), AGENTS)
        self.assertEqual({v["agent"] for v, old in zip(new.votes, original.votes, strict=True)
                          if v != old}, set(ROLES))
        self.assertEqual(await engine.evaluate(c, BOOK, NOW), (original, plan))
        # A complete social sample must never substitute for missing market history.
        c = strong(NOW, source="live", price=1.04, token_program="test-program", quote_mint="test-quote")
        good, _ = await engine.evaluate(c, BOOK, NOW)
        empty, _ = await engine.evaluate(c, BOOK, NOW, market=replace(history(c), previous=()))
        self.assertEqual((good.yes, good.approved, empty.yes, empty.approved), (12, True, 9, False))

    async def test_ten_votes_and_all_mandatory_roles_are_required(self):
        c = token(whale_net_usd=100, volume_median_5m=16000)
        engine = VotingEngine()
        ten, _ = await engine.evaluate(c, BOOK, NOW, market=history(c))
        nine, _ = await engine.evaluate(c, BOOK, NOW, market=history(c, prices=(1., 1.05)))
        self.assertEqual((ten.yes, ten.approved, nine.yes, nine.approved), (10, True, 9, False))
        c = token()
        for name in ("RUG_GUARD", "MACRO_CHIEF", "MIGRATION", "LIQUIDITY_WARDEN",
                     "SNIPER_EXEC", "POSITION_SIZER", "EXIT_MANAGER", "DEV_WATCHER"):
            with self.subTest(role=name):
                async def reject(ctx):
                    return missing(name, "Synthetic dissent")

                test_engine = VotingEngine({**VOTERS, name: reject})
                d, _ = await test_engine.evaluate(c, BOOK, NOW, market=history(c))
                self.assertEqual((d.yes, d.approved, d.faults), (11, False, ()))
                self.assertEqual(d.vetoes, (name,) if name in ("RUG_GUARD", "MACRO_CHIEF") else ())
                self.assertFalse(qualified(d))

    async def test_issuer_flags_and_retained_warnings_block_even_without_history(self):
        for fields in (dict(dev_rugs=1), dict(dev_dumps=1), dict(dev_dumps=True),
                       dict(dev_rugs=-1), dict(dev_rugs="0"), dict(dev_status=None),
                       dict(dev_status="ADVERSE observation on a prior mint"),
                       dict(dev_status="Creator sold on this mint"), dict(dev_status="high risk"), {}):
            with self.subTest(fields=fields):
                c = token(**fields)
                h = replace(history(c), flagged=not fields)
                d, _ = await VotingEngine().evaluate(c, BOOK, NOW, market=h)
                self.assertFalse(d.approved)
                self.assertFalse(d.faults)
                self.assertGreaterEqual(d.yes, 10)
                self.assertIn("DEV_WATCHER", {v["agent"] for v in d.votes if v["vote"] == "NO"})
                if any(type(v) is int and v > 0 for v in (c.dev_rugs, c.dev_dumps)):
                    self.assertIn("RUG_GUARD", d.vetoes)

    async def test_issuer_warnings_survive_an_incorrect_affirmative_holder_vote(self):
        async def mistaken(ctx):
            return dict(agent="DEV_WATCHER", vote="YES", confidence=99, reason="Synthetic mistake")

        engine = VotingEngine({**VOTERS, "DEV_WATCHER": mistaken})
        for c, flag in ((token(dev_status="Creator sold on this mint"), False), (token(), True)):
            with self.subTest(retained=flag):
                d, _ = await engine.evaluate(c, BOOK, NOW, market=replace(history(c), flagged=flag))
                self.assertEqual((d.yes, d.faults, d.approved), (12, (), False))

    async def test_wallet_profiles_and_account_protections_are_unchanged(self):
        engine = VotingEngine()
        funded = BOOK | dict(risk_mode=BALANCE, capital_exact="8.00", capital=8., budget=10,
                             funded=True, equity=8., cash=8., halt_policy="no_pause")
        c = token(ticket=.80)
        d, plan = await engine.evaluate(c, funded, NOW, market=history(c))
        self.assertEqual((d.approved, plan.amount), (True, .80))
        for changes in (dict(capital=7.), dict(capital_exact=""), dict(halt_until=1)):
            with self.subTest(invalid_profile=changes):
                d, plan = await engine.evaluate(c, funded | changes, NOW, market=history(c))
                self.assertEqual((d.approved, d.yes, plan.amount), (False, 0, 0))
                self.assertTrue(d.faults)
        for changes in (dict(positions=({}, {}, {})), dict(stale=True), dict(halt_until=NOW + 30),
                        dict(equity=8.), dict(cash=.20)):
            with self.subTest(blocked_book=changes):
                c = token()
                d, _ = await engine.evaluate(c, BOOK | changes, NOW, market=history(c))
                self.assertIn("MACRO_CHIEF", d.vetoes)
                self.assertFalse(d.approved)

    async def test_optional_voter_fault_or_wrong_identity_blocks_otherwise_valid_ballot(self):
        async def crash(ctx):
            raise RuntimeError("fixture")

        async def wrong(ctx):
            return stability(ctx)

        c = token()
        for voter in (crash, wrong):
            with self.subTest(failure=voter.__name__):
                engine = VotingEngine({**VOTERS, "X_SENTIMENT": voter})
                d, _ = await engine.evaluate(c, BOOK, NOW, market=history(c))
                self.assertEqual((d.yes, d.approved, d.vetoes), (11, False, ()))
                self.assertTrue(any(f.startswith("X_SENTIMENT:") for f in d.faults))

    async def test_real_worker_pool_matches_local_for_interleaved_strategies(self):
        c = token()
        cases = ((None, 9, False), (history(c), 12, True),
                 (replace(history(c), flagged=True), 11, False),
                 (replace(history(c), verified=False), 9, False),
                 (history(c, prices=(1., 1.05)), 11, True), (None, 9, False))

        async def evaluate_all(engine):
            return await asyncio.gather(*(engine.evaluate(c, BOOK, NOW, market=h) for h, _, _ in cases))

        local = await evaluate_all(VotingEngine())
        with tempfile.TemporaryDirectory(prefix="strength-voters-") as folder:
            async with VoterPool(Path(folder), "strength-offline") as pool:
                remote = await evaluate_all(VotingEngine(pool.voters, timeout=4))
                self.assertEqual(remote, local)
                rows = pool.snapshot()
                self.assertEqual(len({row["pid"] for row in rows.values()}), 12)
                for row in rows.values():
                    self.assertEqual((row["ballots"], row["errors"]), (len(cases), 0))
            self.assertTrue(all(row["state"] == "stopped" for row in pool.snapshot().values()))
        for (d, _), (_, yes, approved) in zip(remote, cases, strict=True):
            self.assertEqual((d.yes, d.approved, d.faults), (yes, approved, ()))
