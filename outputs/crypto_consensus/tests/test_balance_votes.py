"""Synthetic funding snapshots only. No account, network or signing operations."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from agents.common import Context
from agents.registry import VOTERS
from agents.trade import estimated_round_trip_ok, make_plan
from core.limits import BALANCE, FIXED, limits_for
from core.models import AGENTS, Plan
from core.voting_engine import VotingEngine, valid
from core.workers import VoterPool
from data.mock import strong


NOW = 1_800_000_000
D = Decimal


def _funded(capital="8.00", **changes):
    return {"risk_mode": BALANCE, "capital_exact": capital, "capital": float(capital),
            "budget": 10, "funded": True, "positions": [], "equity": float(capital),
            "cash": float(capital), "sol_price": 60, "halt_policy": "no_pause",
            "halt_until": 0} | changes


def _fixed(**changes):
    return {"positions": [], "equity": 8., "cash": 8., "sol_price": 60} | changes


def _token(*, ticket=.80, **variables):
    # Both legs must match the screening amount. Default to 10% of the $8 fixture.
    return strong(NOW, ticket=ticket, source="live", **variables)


class NetCapitalVotes(unittest.IsolatedAsyncioTestCase):
    async def test_only_explicit_funded_mode_removes_the_fixed_floor(self):
        engine = VotingEngine()
        token = _token(ticket=.50, liquidity_usd=30_000)
        for view in (_fixed(), _fixed(risk_mode=FIXED)):
            d, p = await engine.evaluate(token, view, NOW)
            self.assertEqual(p.amount, .50)
            self.assertEqual(d.vetoes, ("MACRO_CHIEF",))
            self.assertFalse(d.approved)
        view = _funded()
        token = _token(ticket=.40, liquidity_usd=30_000)
        d, p = await engine.evaluate(token, view, NOW)
        self.assertEqual(p.amount, .40)
        self.assertEqual((d.yes, d.faults, d.vetoes, d.approved), (12, (), (), True))
        ctx = Context(token, p, NOW, 8., 8., 0, limits=limits_for(view))
        sequential = tuple([await VOTERS[name](ctx) for name in AGENTS])
        self.assertEqual(sequential, d.votes)
        self.assertEqual(Context(token, p, NOW, 8., 8., 0).limits.mode, FIXED)

    def test_first_net_rounding_and_current_cash_equity_caps(self):
        view = _funded("8.01")
        limits = limits_for(view)
        self.assertEqual((limits.floor, limits.min_entry, limits.max_entry),
                         (D(0), D(".41"), D(".80")))
        for depth, amount in ((30_000, .41), (75_000, .60), (120_000, .80)):
            self.assertEqual(make_plan(_token(liquidity_usd=depth), view).amount, amount)
        for equity, cash, expected in ((100, 20, .80), (8.01, .613, .61), (7.99, 6, .79),
                                       (3.999, 3, .39), (8.01, 0, 0)):
            p = make_plan(_token(), view | {"cash": cash, "equity": equity})
            self.assertEqual(p.amount, expected)
            self.assertLessEqual(D(str(p.amount)), min(
                D(str(equity)) / 10, D(str(cash)), limits.max_entry))

    def test_every_cent_of_initial_funding_preserves_caps(self):
        token = _token()
        for cents in range(10, 1001):
            view = _funded(f"{cents / 100:.2f}")
            limits = limits_for(view)
            # Integer cents provide an independent check on Decimal rounding.
            self.assertEqual(limits.min_entry * 100, (cents + 19) // 20)
            self.assertEqual(limits.max_entry * 100, cents // 10)
            target = make_plan(token, view | {"equity": 15., "cash": 15.})
            self.assertEqual(D(str(target.amount)), limits.max_entry)
        # The exact principal can differ despite an identical displayed float.
        precise = _funded("8.000000000000000001")
        self.assertEqual(precise["capital"], 8.)
        self.assertEqual(make_plan(_token(liquidity_usd=30_000), precise).amount, .41)

    async def test_market_vetoes_and_ten_vote_rule_are_still_binding(self):
        engine = VotingEngine()
        for fields, yes, vetoes, ok in (
            ({"btc_change_pct": -10, "ticket": .40}, 11, ("MACRO_CHIEF",), False),
            ({"top10_pct": 41.}, 11, ("RUG_GUARD",), False),
            ({"freeze_disabled": False}, 10, ("RUG_GUARD",), False),
            ({"mint_disabled": False, "sol_change_pct": -15, "ticket": .40}, 9,
             ("RUG_GUARD", "MACRO_CHIEF"), False),
            ({"dev_rugs": None, "x_mentions": None}, 10, (), True),
            ({"x_mentions": None, "tg_mentions": None}, 10, (), True),
            ({"dev_rugs": None, "x_mentions": None, "whale_net_usd": 0}, 9, (), False),
            ({"migration_verified": None}, 11, (), True),
            ({"migration_pool": "wrong-pool"}, 10, ("MACRO_CHIEF",), False),
        ):
            with self.subTest(fields=fields):
                d, _ = await engine.evaluate(_token(**fields), _funded(), NOW)
                self.assertEqual((d.yes, d.vetoes, d.approved), (yes, vetoes, ok))
                self.assertEqual(d.faults, ())
                if "freeze_disabled" in fields or "mint_disabled" in fields:
                    self.assertEqual(d.votes[AGENTS.index("DEV_WATCHER")]["vote"], "NO")

    async def test_risk_gate_uses_exact_ten_percent_without_a_float_tolerance(self):
        engine = VotingEngine()
        for capital in ("5.60", "6.80", "8.10", "8.70", "9.10", "9.20"):
            with self.subTest(capital=capital):
                view = _funded(capital)
                amount = float(D(capital) / 10)
                token = _token(ticket=amount)
                decision, plan = await engine.evaluate(token, view, NOW)
                self.assertEqual(plan.amount, amount)
                self.assertEqual((decision.yes, decision.vetoes, decision.approved), (12, (), True))
                # A new quote must be requested if the old size becomes too large.
                context = Context(token, plan, NOW, float(D(capital) - D(".000001")),
                                  float(capital), 0, limits=limits_for(view))
                vote = await VOTERS["MACRO_CHIEF"](context)
                self.assertEqual(vote["vote"], "NO")

    async def test_wallet_constraints_and_reference_only_votes(self):
        engine = VotingEngine()
        for view in (_funded(positions=[{}, {}, {}]), _funded(stale=["test"])):
            d, _ = await engine.evaluate(_token(), view, NOW)
            self.assertEqual(d.votes[AGENTS.index("POSITION_SIZER")]["vote"], "NO")
            self.assertEqual((d.yes, d.vetoes, d.approved), (10, ("MACRO_CHIEF",), False))
        for view, ticket in ((_funded(cash=.39), .39), (_funded(equity=3.99), .39),
                             (_fixed(reference_only=True), .80)):
            d, _ = await engine.evaluate(_token(ticket=ticket), view, NOW)
            self.assertFalse(d.approved)
            self.assertEqual(d.vetoes, ("MACRO_CHIEF",))
            self.assertEqual({v["agent"] for v in d.votes if v["vote"] == "NO"},
                             {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF"})

    async def test_two_leg_evidence_and_exact_five_percent_boundary(self):
        engine = VotingEngine()
        # $60/SOL makes the fee ceiling $0.003 each way. An $0.80 purchase
        # therefore needs $0.766 back to preserve $0.76 after both fees.
        control, plan = await engine.evaluate(_token(return_quote_raw=766_000), _funded(), NOW)
        self.assertEqual((plan.amount, plan.gas_usd), (.80, .003))
        self.assertEqual((control.yes, control.approved), (12, True))
        for fields, liquidity_ok in (
            ({"return_quote_raw": 765_999}, True),
            ({"quote_at": NOW - 61, "exit_quote_at": NOW - 61}, False),
            ({"exit_quote_at": NOW - 61}, False),
            ({"quote_pool": "wrong-pool"}, False),
            ({"ticket": .79}, False),
            ({"quote_full": False}, False),
        ):
            with self.subTest(fields=fields):
                decision, _ = await engine.evaluate(_token(**fields), _funded(), NOW)
                rejected = {"SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF"}
                if not liquidity_ok:
                    rejected.add("LIQUIDITY_WARDEN")
                self.assertEqual({v["agent"] for v in decision.votes if v["vote"] == "NO"}, rejected)
                self.assertEqual((decision.vetoes, decision.faults, decision.approved),
                                 (("MACRO_CHIEF",), (), False))

    async def test_bad_limits_fail_closed_without_a_default_or_a_worker_fault(self):
        engine = VotingEngine()
        base = _funded()
        invalid = [{k: v for k, v in base.items() if k != name} for name in
                   ("capital_exact", "capital", "budget", "funded", "positions")]
        invalid.extend(base | changes for changes in (
            {"risk_mode": "unknown"}, {"capital_exact": "8e0"}, {"capital_exact": 8.0},
            {"capital": 7.99}, {"capital": True}, {"budget": 11}, {"funded": False},
            {"capital": 10.01, "capital_exact": "10.01"},
            {"capital": 0.01, "capital_exact": "0.01"},
            {"halt_until": NOW + 180}, {"halt_policy": "protective_stops"},
            {"cash": -1}, {"cash": float("inf")}, {"equity": True}, {"equity": float("nan")},
        ))
        for i, view in enumerate(invalid):
            with self.subTest(index=i):
                d, p = await engine.evaluate(_token(), view, NOW)
                self.assertEqual((p.amount, d.yes, d.approved), (0, 0, False))
                self.assertEqual(d.vetoes, ("RUG_GUARD", "MACRO_CHIEF"))
                self.assertTrue(d.faults)
                self.assertEqual(len(d.votes), 12)
                self.assertTrue(all(valid(v, name) and v["vote"] == "NO"
                                    for v, name in zip(d.votes, AGENTS, strict=True)))
        with self.assertRaises(ValueError):
            make_plan(_token(), _funded(funded=False))

    def test_estimated_cost_boundary_and_invalid_overrides(self):
        limits = limits_for(_funded())
        bounds = {"min_entry": limits.min_entry, "max_entry": limits.max_entry}
        exact = Plan(.40, 0, .01, 0)
        self.assertFalse(estimated_round_trip_ok(exact))
        self.assertTrue(estimated_round_trip_ok(exact, **bounds))
        self.assertFalse(estimated_round_trip_ok(replace(exact, gas_usd=.010000001), **bounds))
        for amount in (.39, .81, 0, True, float("nan")):
            self.assertFalse(estimated_round_trip_ok(Plan(amount, 0, 0, 0), **bounds))
        for low, high in ((D(".81"), D(".80")), (D(0), D(".80")), (D(".40"), D("1.01")),
                          (D("NaN"), D(".80")), (D(".40"), D("Infinity")), (None, D(".80"))):
            self.assertFalse(estimated_round_trip_ok(exact, min_entry=low, max_entry=high))

    async def test_twelve_processes_keep_profiles_separate_across_concurrent_votes(self):
        asyncio.get_running_loop().slow_callback_duration = 2
        inputs = [
            (_token(ticket=.40, liquidity_usd=30_000), _funded()),
            (_token(ticket=.50, liquidity_usd=30_000), _fixed()),
            (_token(ticket=.41, sol_change_pct=-11), _funded("8.01")),
            (_token(ticket=.76), _funded("7.69", equity=13, cash=11)),
            (_token(), _funded(funded=False)),
        ]
        direct = VotingEngine()
        expected = [await direct.evaluate(token, view, NOW) for token, view in inputs]
        with tempfile.TemporaryDirectory(prefix="pip-profile-votes-") as tmp:
            async with VoterPool(Path(tmp), "profiles") as pool:
                processes = VotingEngine(pool.voters, timeout=8)
                results = await asyncio.gather(*(
                    processes.evaluate(token, view, NOW) for token, view in inputs))
                self.assertEqual(results, expected)
                self.assertEqual([p.amount for _, p in results], [.40, .50, .41, .76, 0])
                self.assertEqual([d.approved for d, _ in results], [True, False, False, True, False])
                records = pool.snapshot()
                self.assertEqual(len({r["pid"] for r in records.values()}), 12)
                # A malformed view produces diagnostics only. It never adds to
                # the count of ballots actually returned by current workers.
                self.assertTrue(all(r["last_pid"] == r["pid"] and r["ballots"] == 4
                                    for r in records.values()))
