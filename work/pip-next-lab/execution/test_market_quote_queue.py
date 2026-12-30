"""Offline counterexample for the market roster's shared quote queue.

Run with python -I -S -B test_market_quote_queue.py. Only pure voter and
fixture code is imported. No runtime files, wallet or HTTP client are used.
Latency is synthetic, so this is a scheduling test and no return estimate.
"""
from __future__ import annotations

import itertools
import sys
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pip-night-ship"))

from agents.market import ENTRY_READY
from agents.proof import migration_problem, recent_sale
from agents.risk import rug_issues
from agents.strength import History, point, warning
from core.opportunities import quote_order, trigger
from core.voting_engine import VotingEngine
from data.mock import strong

NOW = 1_800_000_000
BALLOT_AT = NOW + 20
BOOK = dict(equity=10, cash=10, positions=(), sol_price=60)


def fixture(name, **changes):
    # All token identifiers and observations are fictional. A live source
    # flag selects the existing ranking and voting code in offline tests.
    return strong(NOW, source="live", mint=name, pair="pool-" + name,
                  symbol=name, price=1.04, token_program="fixture-program",
                  quote_mint="fixture-currency", **changes)


def history(c):
    points = tuple(point(replace(c, price=price, observed_at=NOW-age, audit_at=NOW-age),
                         cycle, NOW-age)
                   for cycle, (age, price) in enumerate(((600, 1.), (300, 1.02)), 1))
    return History(point(c, 3, BALLOT_AT), points, flagged=False, verified=True)


def market_first(tokens, deferred=frozenset(), flagged=frozenset()):
    # Isolated diagnostic. This affects request order only. The second
    # group remains eligible for normal processing, including full ballots.
    def first(i):
        c = tokens[i]
        return (i not in deferred and c.source == "live"
                and not rug_issues(c, NOW) and recent_sale(c, NOW)
                and not migration_problem(c, NOW) and trigger(c) == ENTRY_READY
                and not warning(c) and c.mint not in flagged)

    return sorted(quote_order(tokens, set(deferred), NOW), key=first, reverse=True)


def complete_indices(order, seconds="3.5"):
    # Model three simultaneous pairs, two successful calls per pair, no
    # alternate route, no initial cooldown. Each call is shorter than 4.5s.
    # The existing public gap is 2.1s and the batch limit is 20s.
    duration = Decimal(seconds)
    clock = due = Decimal(0)
    completed = set()
    for index in order:
        for _ in range(2):
            start = max(clock, due)
            due = start + Decimal("2.1")
            clock = start + duration
        if clock < 20:
            completed.add(index)
    return completed


async def ballots(tokens, completed):
    results = []
    for i, c in enumerate(tokens):
        if i not in completed:
            c = replace(c, quote_at=None, exit_quote_at=None, entry_quote_raw=None,
                        tokens_quote_raw=None, return_quote_raw=None, impact_pct=None,
                        quote_pool="", quote_mint_in_scope="", quote_full=False,
                        quote_usdc_price=None, quote_status="exit quote timed out")
        decision, _ = await VotingEngine().evaluate(c, BOOK, BALLOT_AT, market=history(c))
        results.append(decision)
    return results


class MarketQueue(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tokens = [fixture("chart", closes=()),
                       fixture("migration", migration_verified=None),
                       fixture("ready", dev_at=None, volume_windows=2)]

    async def test_real_ballots_make_the_ordering_counterexample_explicit(self):
        original = quote_order(self.tokens, set(), NOW)
        prioritized = market_first(self.tokens)
        self.assertEqual(original, [1, 0, 2])
        self.assertEqual(prioritized, [2, 1, 0])
        fully_quoted = await ballots(self.tokens, {0, 1, 2})
        self.assertEqual([d.approved for d in fully_quoted], [False, False, True])
        for i, role in enumerate(("SNIPER_EXEC", "MIGRATION")):
            d = fully_quoted[i]
            self.assertGreaterEqual(d.yes, 10)
            self.assertIn(role, {v["agent"] for v in d.votes if v["vote"] == "NO"})
        before = await ballots(self.tokens, complete_indices(original))
        after = await ballots(self.tokens, complete_indices(prioritized))
        self.assertEqual([d.approved for d in before], [False] * 3)
        self.assertEqual([d.approved for d in after], [False, False, True])
        self.assertEqual(after[2], fully_quoted[2])
        self.assertTrue(all(len(d.votes) == 12 and not d.faults
                            for d in fully_quoted + before + after))
        self.assertIn("MACRO_CHIEF", before[2].vetoes)
        self.assertIn("MACRO_CHIEF", after[0].vetoes)

    async def test_fast_calls_leave_the_decisions_unchanged(self):
        a = complete_indices(quote_order(self.tokens, set(), NOW), "0.4")
        b = complete_indices(market_first(self.tokens), "0.4")
        self.assertEqual(a, {0, 1, 2})
        self.assertEqual(await ballots(self.tokens, a), await ballots(self.tokens, b))

    def test_no_drop_or_change_to_original_indices_and_warnings_still_count(self):
        for tokens in itertools.permutations(self.tokens):
            order = market_first(tokens)
            self.assertEqual(sorted(order), [0, 1, 2])
            self.assertEqual(tokens[order[0]].mint, "ready")
        for options in (dict(flagged={"ready"}), dict(deferred={2})):
            self.assertNotEqual(market_first(self.tokens, **options)[0], 2)

    def test_stale_or_unsafe_observations_never_receive_the_front_slot(self):
        candidate = self.tokens[2]
        for changes in (dict(migration_at=NOW-91), dict(sale_at=NOW-121),
                        dict(migration_pool="different"), dict(dev_status="issuer sale"),
                        dict(contract_safe=False), dict(source="mock")):
            with self.subTest(changes=changes):
                peer = replace(candidate, **changes)
                self.assertEqual(market_first([peer, candidate]), [1, 0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
