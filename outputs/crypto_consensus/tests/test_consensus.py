"""Exhaustive vote math and twenty named market scenarios, offline."""
from __future__ import annotations

import asyncio
import itertools
import json
import unittest
from dataclasses import replace

from agents.registry import VOTERS
from agents.trade import estimated_round_trip_ok, make_plan
from core.limits import BUDGET, FLOOR, MAX_ENTRY, MIN_ENTRY
from core.models import AGENTS, VETOES, Plan
from core.portfolio import Portfolio
from core.voting_engine import VotingEngine, tally
from data.mock import strong


NOW = 1_800_000_000
# name, overrides, exact YES count, expected vetoes
R = ("RUG_GUARD",)
M = ("MACRO_CHIEF",)
SCENARIOS = [
    ("strong launch", {}, 12, ()),
    ("two dissenters at threshold", {"dev_rugs": None, "x_mentions": None}, 10, ()),
    ("three dissenters", {"dev_rugs": None, "x_mentions": None, "whale_net_usd": 0}, 9, ()),
    ("active mint", {"mint_disabled": False}, 10, R),
    ("active freeze", {"freeze_disabled": False}, 10, R),
    ("rug flag", {"contract_safe": False}, 11, R),
    ("concentrated top ten", {"top10_pct": 45.0}, 11, R),
    ("single controlling holder", {"largest_pct": 12.0}, 11, R),
    ("unlocked pool", {"lp_locked_pct": 10.0}, 10, R),
    ("thin liquidity", {"liquidity_usd": 18000}, 7, R + M),
    ("creator dumping", {"dev_dumps": 1}, 10, R),
    ("bot-farmed social spike", {"x_bot_pct": 75}, 11, ()),
    ("wash trading proxy", {"wash_pct": 98}, 11, ()),
    ("falling micro trend", {"closes": (1.08, 1.04, 1.0)}, 11, ()),
    ("BTC crash", {"btc_change_pct": -6}, 9, M),
    ("SOL crash", {"sol_change_pct": -11}, 9, M),
    ("excessive volatility", {"volatility_pct": 20}, 9, M),
    ("missing contract report", {"audit_at": None}, 11, R),
    ("stale macro data", {"macro_at": NOW-601}, 11, M),
    ("simultaneous vetoes", {"freeze_disabled": False, "btc_change_pct": -9}, 7,
     ("RUG_GUARD", "MACRO_CHIEF")),
]


def scenario_test(case):
    name, fields, votes, vetoes = case

    async def test(self):
        token = strong(NOW, **fields)
        account = Portfolio(None, "mock")
        self.assertEqual(account.snapshot()["equity"], 10)
        account.mark({token.mint: token.price}, NOW, NOW)
        decision, plan = await VotingEngine().evaluate(token, account.snapshot(), NOW)
        expected = votes >= 10 and not vetoes
        self.assertEqual(decision.faults, ())
        self.assertEqual((decision.yes, decision.vetoes, decision.approved),
                         (votes, vetoes, expected), name)
        self.assertEqual(len(decision.votes), 12)
        self.assertEqual(tuple(v["agent"] for v in decision.votes), AGENTS)
        for v in json.loads(json.dumps(decision.votes, allow_nan=False)):
            self.assertEqual(set(v), {"agent", "vote", "confidence", "reason"})
            self.assertIn(v["vote"], ["YES", "NO"])
            self.assertIn(v["confidence"], range(101))
            self.assertTrue(v["reason"])
        entered, reason = account.enter(token, plan, decision, NOW)
        self.assertEqual(entered, expected, reason)
        if expected:
            self.assertGreaterEqual(plan.amount, MIN_ENTRY)
            self.assertLessEqual(plan.amount, MAX_ENTRY)
            self.assertTrue(estimated_round_trip_ok(plan))
        else:
            self.assertEqual(account.snapshot()["cash"], BUDGET)

    return test


class MarketScenarios(unittest.IsolatedAsyncioTestCase):
    """Each row exercises real voters, allocation, consensus, and the ledger."""


for i, case in enumerate(SCENARIOS, 1):
    setattr(MarketScenarios, f"test_{i:02}_{case[0].replace(' ', '_').replace('-', '_')}",
            scenario_test(case))


def yes_ballots():
    return [dict(agent=name, vote="YES", confidence=85, reason="fixture") for name in AGENTS]


class RuleTests(unittest.TestCase):
    def test_all_4096_possible_ballots(self):
        accepted = 0
        for choices in itertools.product(("YES", "NO"), repeat=12):
            votes = [dict(v, vote=choice) for v, choice in zip(yes_ballots(), choices)]
            expected = choices.count("YES") >= 10 and all(
                choices[AGENTS.index(a)] == "YES" for a in VETOES)
            self.assertEqual(tally(votes).approved, expected)
            accepted += expected
        self.assertEqual(accepted, 56)

    def test_bad_ballots_cannot_buy(self):
        votes = yes_ballots()
        for ballot in (None, {}, dict(votes[0], agent="WATCHDOG"), votes[2],
                       dict(votes[0], vote="yes"), dict(votes[0], reason=""),
                       dict(votes[0], confidence=True), dict(votes[0], confidence=101),
                       dict(votes[0], confidence=float("nan"))):
            self.assertFalse(tally([ballot, *votes[1:]]).approved)
        self.assertFalse(tally(votes[1:]).approved)
        self.assertFalse(tally([*votes, votes[0]]).approved)
        self.assertIn("RUG_GUARD", tally([v for v in votes if v["agent"] != "RUG_GUARD"]).vetoes)


class FailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_twelve_agents_run_concurrently(self):
        entered = set()
        barrier = asyncio.Event()
        def wrapped(name):
            async def run(ctx):
                entered.add(name)
                if len(entered) == 12:
                    barrier.set()
                await barrier.wait()
                return await VOTERS[name](ctx)
            return run
        engine = VotingEngine({name: wrapped(name) for name in AGENTS})
        d, _ = await engine.evaluate(strong(NOW), Portfolio(None).snapshot(), NOW)
        self.assertTrue(d.approved)
        self.assertEqual(entered, set(AGENTS))

    async def test_timeout_or_wrong_identity_does_not_lower_threshold(self):
        async def hung(ctx):
            await asyncio.Event().wait()
        async def wrong(ctx):
            return await VOTERS["TG_SCANNER"](ctx)
        async def crash(ctx):
            raise RuntimeError("test")
        for agent, fn in (("RUG_GUARD", hung), ("MACRO_CHIEF", crash),
                          ("MIGRATION", wrong), ("X_SENTIMENT", crash)):
            engine = VotingEngine({**VOTERS, agent: fn}, timeout=.05)
            d, _ = await engine.evaluate(strong(NOW), Portfolio(None).snapshot(), NOW)
            self.assertFalse(d.approved)
            self.assertEqual(d.yes, 11)
            self.assertTrue(d.faults)
            self.assertEqual(agent in d.vetoes, agent in VETOES)

    async def test_stale_pool_and_unknown_lock_fail_closed(self):
        for kwargs in ({"observed_at": NOW-121}, {"age_minutes": 9.999},
                       {"lp_locked_pct": None}, {"largest_pct": None}, {"top10_pct": float("nan")}):
            d, _ = await VotingEngine().evaluate(strong(NOW, **kwargs), Portfolio(None).snapshot(), NOW)
            self.assertIn("RUG_GUARD", d.vetoes)

    async def test_tiered_allocation(self):
        for fields, amount in [({}, 1), ({"liquidity_usd": 75000}, .75),
                               ({"volatility_pct": 14}, .50), ({"liquidity_usd": 30000}, .50)]:
            _, p = await VotingEngine().evaluate(strong(NOW, **fields), Portfolio(None).snapshot(), NOW)
            self.assertEqual(p.amount, amount)
        account = Portfolio(None).snapshot() | {"equity": 9.99}
        _, p = await VotingEngine().evaluate(strong(NOW), account, NOW)
        self.assertEqual(p.amount, .99)
        self.assertEqual(make_plan(strong(NOW), account | {"equity": 1000}).amount, 1)

    async def test_macro_equity_floor_and_conservative_sizing(self):
        self.assertEqual(FLOOR, 8.50)
        for equity, veto, size in ((8.50, (), .85), (8.49, M, .84)):
            account = Portfolio(None).snapshot() | {"equity": equity, "sol_price": 60.}
            d, p = await VotingEngine().evaluate(strong(NOW, source="live", ticket=size), account, NOW)
            self.assertEqual(d.vetoes, veto)
            self.assertEqual(p.amount, size)

    async def test_fixed_dollar_costs_block_small_paper_tickets_before_and_after_quorum(self):
        for fields, amount, gas in (({"liquidity_usd": 75000}, .75, .02),
                                    ({"liquidity_usd": 30000}, .50, .02),
                                    ({"volatility_pct": 14}, .50, .03)):
            account = Portfolio(None, "mock")
            token = strong(NOW, **fields)
            account.mark({token.mint: token.price}, NOW, NOW)
            d, p = await VotingEngine().evaluate(token, account.snapshot(), NOW)
            self.assertEqual((p.amount, p.gas_usd), (amount, gas))
            self.assertEqual((d.yes, d.vetoes, d.approved), (9, M, False))
            self.assertEqual({v["agent"] for v in d.votes if v["vote"] == "NO"},
                             {"EXIT_MANAGER", "SNIPER_EXEC", "MACRO_CHIEF"})
            self.assertFalse(estimated_round_trip_ok(p))
            self.assertFalse(account.enter(token, p, d, NOW)[0])
            # Even a forged unanimous decision cannot bypass the ledger cost guard.
            forged = replace(tally(yes_ballots()), binding=(token, p))
            entered, reason = account.enter(token, p, forged, NOW)
            self.assertFalse(entered)
            self.assertIn("5%", reason)

    def test_live_network_ceiling_rounded_up_and_fallback_never_scales_with_budget(self):
        live = strong(NOW, source="live", liquidity_usd=30000)
        base = {"equity": 10, "cash": 10}
        for price, gas in ((59.66, .0030), (60, .0030), (60.01, .0031),
                           (.01, .0001), (100000, 5.0)):
            p = make_plan(live, base | {"sol_price": price})
            self.assertEqual(p.gas_usd, gas)
        for price in (None, False, float("nan"), float("inf"), 0, .009, 100001, "60"):
            for vol, gas in ((5, .02), (14, .03)):
                self.assertEqual(make_plan(replace(live, volatility_pct=vol),
                                           base | {"sol_price": price}).gas_usd, gas)
        marked = base | {"sol_price": 59.66}
        self.assertEqual(make_plan(live, marked | {"reference_only": True}).gas_usd, .02)
        self.assertEqual(make_plan(strong(NOW), marked).gas_usd, .02)
        self.assertTrue(estimated_round_trip_ok(make_plan(live, marked)))
        self.assertFalse(estimated_round_trip_ok(make_plan(live, base)))

    def test_estimated_round_trip_exact_boundary(self):
        self.assertTrue(estimated_round_trip_ok(Plan(1, 0, .025, 0)))
        self.assertFalse(estimated_round_trip_ok(Plan(1, 0, .025000001, 0)))
        self.assertTrue(estimated_round_trip_ok(Plan(.95, .10167)))
        self.assertFalse(estimated_round_trip_ok(Plan(.94, .10167)))
        for plan in (Plan(.49, 0, 0, 0), Plan(1.01, 0, 0, 0), Plan(1, 0, float("nan")),
                     Plan(1, -.4, 0, 0), Plan(1, 0, -.1), Plan(1, 0, 0, -.01)):
            self.assertFalse(estimated_round_trip_ok(plan))

    async def test_live_mark_and_unverified_wallet_have_distinct_votes(self):
        token = strong(NOW, source="live", liquidity_usd=30000)
        marked = Portfolio(None).snapshot() | {"sol_price": 59.66}
        d, p = await VotingEngine().evaluate(token, marked, NOW)
        self.assertEqual((p.amount, p.gas_usd), (.50, .003))
        self.assertEqual(d.yes, 12)
        self.assertIn("$0.0030", d.votes[AGENTS.index("SNIPER_EXEC")]["reason"])
        self.assertIn("before rent", d.votes[AGENTS.index("EXIT_MANAGER")]["reason"])
        seen, watch = await VotingEngine().evaluate(token, marked | {"reference_only": True}, NOW)
        self.assertEqual(watch.gas_usd, .02)
        self.assertFalse(seen.approved)
        self.assertEqual({v["agent"] for v in seen.votes if v["vote"] == "NO"},
                         {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF"})
        self.assertIn("5% cap", seen.votes[AGENTS.index("EXIT_MANAGER")]["reason"])
