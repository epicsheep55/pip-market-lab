"""Fictional markets and simulated latency. No client or wallet is used."""
from __future__ import annotations

import itertools
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from solders.pubkey import Pubkey

from agents.strength import MARKET, History, point
from core.market_history import save_index
from core.models import Batch
from core.opportunities import quote_order
from core.pipeline import Pipeline
from core.storage import read
from core.voting_engine import VotingEngine
from data import entry_quotes as quotes
from data.migration import _pump_pool
from data.mock import strong
from live.tokens import TOKEN_PROGRAM, USDC

NOW = 1_800_000_000
BOOK = dict(equity=10, cash=10, positions=(), sol_price=60)


def candidate(index, **changes):
    mint = Pubkey.from_bytes(bytes([index]) * 32)
    _, pool, _ = _pump_pool(mint, Pubkey.from_string(USDC))
    return strong(NOW, source="live", mint=str(mint), pair=str(pool), symbol=f"T{index}",
                  price=1.04, quote_mint=USDC, token_program=TOKEN_PROGRAM,
                  mint_decimals=6, mint_check="verified", **changes)


def examples():
    return [candidate(1, closes=()), candidate(2, migration_verified=None),
            candidate(3, dev_at=None, volume_windows=2)]


def history(c, at):
    prior = tuple(point(replace(c, price=price, observed_at=NOW-age, audit_at=NOW-age),
                        cycle, NOW-age)
                  for cycle, (age, price) in enumerate(((600, 1.), (300, 1.02)), 1))
    return History(point(c, 3, at), prior, flagged=False, verified=True)


async def simulate(tokens, order, duration):
    """Model one shared lock, a gap between request starts and two legs per pair."""
    elapsed = due = 0.
    routed = list(tokens)
    for i in order:
        start = max(elapsed, due)
        reverse = start + max(duration, quotes._GAP)
        due = reverse + quotes._GAP
        elapsed = reverse + duration
        if elapsed >= quotes._BATCH_SECONDS:
            routed[i] = quotes.clear_quote(tokens[i], "exit quote timed out")
        else:
            routed[i] = replace(tokens[i], quote_at=NOW+start, exit_quote_at=NOW+reverse)
    at = NOW + min(elapsed, quotes._BATCH_SECONDS)
    engine = VotingEngine()
    # As in Pipeline.process, restore original candidate order for all ballots.
    return [(await engine.evaluate(c, BOOK, at, market=history(c, at)))[0] for c in routed]


class MarketOrder(unittest.TestCase):
    def test_default_keeps_original_ranking_and_ignores_market_hints(self):
        tokens = examples()
        warnings = frozenset(c.mint for c in tokens[:2])
        self.assertEqual(quote_order(tokens, set(), NOW), [1, 0, 2])
        self.assertEqual(quote_order(tokens, set(), NOW, market=False,
                                    issuer_warnings=warnings), [1, 0, 2])
        self.assertEqual(quote_order(tokens, set(), NOW, market=True), [2, 1, 0])

    def test_stable_ties_do_not_reward_a_replaced_voter(self):
        first, second = candidate(1, dev_at=None), candidate(2)
        tokens = [first, second, first]
        self.assertEqual(quote_order(tokens, set(), NOW), [1, 0, 2])
        self.assertEqual(quote_order(tokens, set(), NOW, market=True), [0, 1, 2])
        self.assertEqual(quote_order([], set(), NOW, market=True), [])
        self.assertEqual(quote_order([first], set(), NOW, market=True), [0])

    def test_every_input_index_once_and_no_candidate_mutation(self):
        tokens = examples() + [candidate(4, contract_safe=False)]
        for permutation in itertools.permutations(tokens):
            source = list(permutation)
            order = quote_order(source, set(), NOW, market=True)
            self.assertEqual(sorted(order), list(range(len(tokens))))
            self.assertIs(source[order[0]], tokens[2])
            self.assertEqual(tuple(source), permutation)

    def test_missing_or_unsafe_proof_never_outranks_ready_market(self):
        first, ready = candidate(1), examples()[2]
        for change in (dict(closes=()), dict(migration_at=NOW-91), dict(migration_at=NOW+1),
                       dict(migration_mint=ready.mint), dict(migration_pool=ready.pair),
                       dict(migration_verified=None), dict(migration_verified=False),
                       dict(dev_status="issuer sale"), dict(dev_dumps=1), dict(source="mock"),
                       dict(sale_at=NOW-121), dict(contract_safe=False)):
            with self.subTest(change=change):
                tokens = [replace(first, **change), ready]
                self.assertEqual(quote_order(tokens, set(), NOW, market=True), [1, 0])
        self.assertEqual(quote_order([first, ready], {0}, NOW, market=True), [1, 0])
        self.assertEqual(quote_order([first, ready], set(), NOW, market=True,
                                    issuer_warnings=frozenset({first.mint})), [1, 0])


class MarketBudget(unittest.IsolatedAsyncioTestCase):
    async def test_pipeline_uses_prior_warnings_then_restores_ballot_and_signal_order(self):
        state = Path(self.enterContext(TemporaryDirectory()))
        tokens = [candidate(1), candidate(2, closes=()), examples()[2]]
        save_index(state, {tokens[0].mint})
        book = BOOK | dict(mode="live", authorized=True, funded=True, armed=True, pending=False,
                           entry_strategy=MARKET, positions=[], history=[], stale=[])
        pipe = Pipeline(state, SimpleNamespace(snapshot=book.copy, voting_snapshot=book.copy))
        await pipe.process(Batch(source="live"), now=NOW-1)
        self.assertEqual(pipe.issuer_warnings, {tokens[0].mint})
        requested = []

        async def quote(client, token, book, *, defer):
            self.assertIsNone(client)
            self.assertFalse(defer)
            requested.append(token.symbol)
            return token

        with patch.object(pipe, "_routes", quote):
            await pipe.process(Batch(source="live", candidates=tokens), now=NOW)
        self.assertEqual(requested, ["T3", "T1", "T2"])
        scans = pipe.status["scans"]
        signals = read(state / "signals.json")
        self.assertEqual(signals["roster"], MARKET)
        for rows in (scans, signals["candidates"]):
            self.assertEqual([row["symbol"] for row in rows], ["T1", "T2", "T3"])
        # No historical holder readings, so even the front pair stays blocked.
        self.assertTrue(all(len(row["votes"]) == 12 and not row["approved"] for row in scans))

    async def test_slow_sixth_leg_expires_and_original_ballot_checks_still_apply(self):
        tokens = examples()
        old = quote_order(tokens, set(), NOW)
        new = quote_order(tokens, set(), NOW, market=True)
        duration = 3.5
        self.assertLess(duration, quotes._LEG_SECONDS)
        self.assertLess(4 * duration, quotes._BATCH_SECONDS)
        self.assertGreater(6 * duration, quotes._BATCH_SECONDS)
        before = await simulate(tokens, old, duration)
        after = await simulate(tokens, new, duration)
        for i, role in enumerate(("SNIPER_EXEC", "MIGRATION")):
            self.assertGreaterEqual(before[i].yes, 10)
            self.assertIn(role, {v["agent"] for v in before[i].votes if v["vote"] == "NO"})
        self.assertEqual([d.approved for d in before], [False, False, False])
        self.assertEqual([d.approved for d in after], [False, False, True])
        self.assertIn("MACRO_CHIEF", before[2].vetoes)
        self.assertIn("MACRO_CHIEF", after[0].vetoes)
        for decisions in (before, after):
            self.assertEqual([d.binding[0].mint for d in decisions], [c.mint for c in tokens])
            self.assertTrue(all(len(d.votes) == 12 and not d.faults for d in decisions))

    async def test_fast_requests_preserve_every_vote_and_size(self):
        tokens = examples()
        before = await simulate(tokens, quote_order(tokens, set(), NOW), .4)
        after = await simulate(tokens, quote_order(tokens, set(), NOW, market=True), .4)
        self.assertEqual([d.approved for d in before], [False, False, True])
        for a, b in zip(before, after, strict=True):
            self.assertEqual(a.binding[1], b.binding[1])
            self.assertEqual((a.approved, a.vetoes, a.faults), (b.approved, b.vetoes, b.faults))
            # The Sniper's reason includes its real quote age, which changes with order.
            self.assertEqual([(v["agent"], v["vote"], v["confidence"]) for v in a.votes],
                             [(v["agent"], v["vote"], v["confidence"]) for v in b.votes])
