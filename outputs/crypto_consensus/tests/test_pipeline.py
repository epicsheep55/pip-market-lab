"""Offline integration tests for concurrent discovery, voting and paper fills."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from core.models import AGENTS, MAX_AGE, Batch
from core.pipeline import Pipeline, count_fills
from core.portfolio import Portfolio
from data.feeds import MarketFeeds
from data.mock import demo_batch, strong


NOW = 1_800_000_000


def token(symbol, at=NOW, **changes):
    return strong(at, mint=symbol * 44, symbol=symbol, pair="pool-" + symbol, **changes)


def quotes(*candidates, held=()):
    """Held quotes contribute marks but do not trigger new ballots."""
    rows = (*candidates, *held)
    return Batch(candidates=list(candidates), source=rows[0].source,
                 marks={c.mint: c.price for c in rows},
                 depths={c.mint: c.liquidity_usd for c in rows},
                 marks_at=min(c.observed_at for c in rows),
                 quote_times={c.mint: c.observed_at for c in rows})


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.ledger = self.root / "paper.json"
        # Freeze the pipeline clock without changing asyncio's timeout clock.
        self.now = NOW
        self.enterContext(patch("core.pipeline.time", SimpleNamespace(time=lambda: self.now)))

    def pipeline(self, mode="mock", *, persist=False):
        return Pipeline(self.root, Portfolio(self.ledger if persist else None, mode))

    def journal(self):
        log = self.root / "decisions.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    async def test_three_parallel_candidates_resize_after_costs_and_fourth_is_blocked(self):
        pipe = self.pipeline(persist=True)
        candidates = [token(s) for s in "ABCD"]
        await pipe.process(quotes(*candidates))
        state = json.loads((self.root / "status.json").read_text(encoding="utf-8"))
        self.assertTrue(state["paper"])
        self.assertEqual(state["portfolio"], pipe.account.snapshot())
        self.assertEqual(state["totals"]["entries"], 3)
        self.assertEqual(state["totals"]["scans"], 4)
        self.assertEqual(set(state["agents"]), set(AGENTS))
        self.assertTrue(all(a["ok"] == 4 and not a["faults"] for a in state["agents"].values()))
        journal = self.journal()
        self.assertEqual([r["event"] for r in journal], ["buy", "buy", "buy", "skip"])
        self.assertEqual(pipe.account.held(), [c.mint for c in candidates[:3]])
        book = state["portfolio"]
        self.assertEqual(len(book["history"]), 3)
        # The first equity point is the initial mark, followed by one per buy.
        expected = [(Decimal(str(p["equity"])) / 10).quantize(Decimal(".01"), ROUND_DOWN)
                    for p in book["equity_curve"][:-1]]
        amounts = [Decimal(str(h["amount"])) for h in book["history"]]
        self.assertEqual(amounts, expected)
        # Cent rounding yields two equal tickets as equity edges lower.
        self.assertEqual(amounts, [Decimal("1"), Decimal(".99"), Decimal(".99")])
        self.assertEqual(Decimal(str(book["cash"])), 10 - sum(amounts))
        self.assertEqual([r["plan"]["amount"] for r in journal[:3]], list(map(float, amounts)))
        reloaded = Portfolio(self.ledger, "mock").snapshot()
        self.assertEqual(reloaded["history"], book["history"])
        self.assertEqual(reloaded["stale"], pipe.account.held())

    async def test_live_mode_requires_the_exact_authorized_token_and_plan(self):
        pipe = self.pipeline("live")
        a, b = (token(s, source="live") for s in "AB")
        pipe.mark(quotes(a, b), NOW)
        before = pipe.account.snapshot()
        decision, plan = await pipe.engine.evaluate(a, before, NOW)
        self.assertTrue(decision.approved)
        attempts = [
            (b, plan, decision),
            (replace(a, pair="different-pool"), plan, decision),
            (replace(a, mint_disabled=False), plan, decision),
            (a, replace(plan, amount=.95), decision),
            (a, plan, replace(decision, binding=None)),
        ]
        for candidate, order, approval in attempts:
            with self.subTest(candidate=candidate.symbol, order=order, bound=approval.binding is not None):
                self.assertFalse(pipe.account.enter(candidate, order, approval, NOW)[0])
                self.assertEqual(pipe.account.snapshot(), before)
        self.assertTrue(pipe.account.enter(a, plan, decision, NOW)[0])

    async def test_http_outage_previews_only_then_real_mode_recovers(self):
        pipe = self.pipeline("live")
        requests = []

        def offline(request):
            requests.append(request.url.host)
            return httpx.Response(503)

        async with MarketFeeds(httpx.MockTransport(offline)) as feeds:
            await pipe.live_cycle(feeds)
        self.assertTrue(requests)
        self.assertEqual(pipe.status["feed_outages"], 1)
        self.assertEqual(pipe.totals["previews"], 1)
        self.assertEqual(pipe.totals["scans"], 0)
        self.assertEqual(pipe.account.snapshot()["cash"], 10)
        self.assertFalse(pipe.account.snapshot()["history"])
        rows = self.journal()
        self.assertTrue(any(r["approved"] for r in rows))
        self.assertTrue(all(r["event"] == "preview" and r["source"] == "mock"
                            and not r["entered"] for r in rows))
        await pipe.process(quotes(token("A", source="live")))
        self.assertEqual(pipe.status["feed_outages"], 0)
        self.assertEqual(pipe.totals["entries"], 1)
        self.assertEqual(pipe.totals["scans"], 1)

    async def test_mixed_or_unknown_quotes_cannot_reprice_live_holdings(self):
        pipe = self.pipeline("live")
        a = token("A", NOW - 30, source="live")
        await pipe.process(quotes(a))
        before = pipe.account.snapshot()
        for source, candidates in (("unknown", []), ("mock", []), ("live", [token("B")])):
            bad = Batch(candidates=candidates, source=source, marks={a.mint: .01}, marks_at=NOW)
            with self.subTest(source=source), self.assertRaises(ValueError):
                await pipe.process(bad)
            self.assertEqual(pipe.account.snapshot(), before)

    async def test_preview_cannot_replace_real_exit_price_even_when_mints_collide(self):
        pipe = self.pipeline("live")
        a = strong(NOW - 30, source="live")  # Same mint as the demo's profitable candidate.
        await pipe.process(quotes(a))
        await pipe.process(quotes(held=[replace(a, observed_at=NOW, price=.77)]))
        self.assertFalse(pipe.account.held())
        self.assertEqual(pipe.totals["entries"], 1)
        fills = [r for r in self.journal() if r["event"] == "exit"]
        self.assertEqual([(r["action"], r["price"]) for r in fills], [("HARD_STOP", .77)])

    async def test_older_candidate_timestamp_does_not_suppress_fresh_stop(self):
        pipe = self.pipeline()
        await pipe.process(quotes(token("A", NOW - 30)))
        older = token("B", NOW - 90, mint_disabled=False)
        await pipe.process(quotes(older, held=[token("A", price=.8)]))
        self.assertFalse(pipe.account.held())
        self.assertEqual([r["event"] for r in self.journal()], ["buy", "exit", "skip"])
        self.assertEqual(self.journal()[1]["action"], "HARD_STOP")

    async def test_fresh_candidate_does_not_refresh_a_stale_holding(self):
        pipe = self.pipeline()
        await pipe.process(quotes(token("A", NOW - 30)))
        stale = token("A", NOW - MAX_AGE - 1, price=.3)
        batch = quotes(token("B"), held=[stale])
        batch.marks_at = NOW  # An aggregate time must not mask a stale per-mint quote.
        await pipe.process(batch)
        self.assertEqual(pipe.account.snapshot()["stale"], [stale.mint])
        self.assertEqual(pipe.account.held(), [stale.mint])
        self.assertEqual([r["event"] for r in self.journal()], ["buy", "skip"])

    async def test_late_discovery_cannot_rewind_a_newer_held_quote(self):
        pipe = self.pipeline()
        await pipe.process(quotes(token("A", NOW - 30)))
        pipe.mark(quotes(held=[token("A", NOW - 5, price=1.05)]), NOW, held_only=True)
        await pipe.process(quotes(token("B"), held=[token("A", NOW - 15, price=.50)]))
        held = pipe.account.snapshot()["positions"]
        self.assertEqual([(p["symbol"], p["price"]) for p in held], [("A", 1.05), ("B", 1)])
        self.assertFalse(pipe.account.snapshot()["stale"])

    async def reprice_during_ballot(self, pipe, new_prices):
        """Pause a completed first ballot, then let a held-only update win the race."""
        ready, release = asyncio.Event(), asyncio.Event()
        initial = []
        evaluate = pipe.engine.evaluate

        async def delayed(*args):
            result = await evaluate(*args)
            if not ready.is_set():
                initial.append(result)
                ready.set()
                await release.wait()
            return result

        originals = [token(c.symbol, NOW - 5) for c in new_prices]
        feeds = SimpleNamespace(reprice=AsyncMock(return_value=quotes(held=new_prices)))
        with patch.object(pipe.engine, "evaluate", delayed):
            scan = asyncio.create_task(pipe.process(quotes(token("C"), held=originals)))
            try:
                await asyncio.wait_for(ready.wait(), 3)
                await pipe.check_positions(feeds)
            finally:
                release.set()
                await asyncio.wait_for(scan, 3)
        self.assertTrue(initial[0][0].approved)
        return initial[0][1]

    async def test_stop_during_vote_preserves_pending_quote_and_resizes_entry(self):
        pipe = self.pipeline()
        await pipe.process(quotes(token("A", NOW - 30)))
        prior = await self.reprice_during_ballot(pipe, [token("A", price=.8)])
        self.assertEqual(pipe.account.held(), [token("C").mint])
        journal = self.journal()
        self.assertEqual([r["event"] for r in journal], ["buy", "exit", "buy"])
        self.assertEqual(journal[1]["action"], "HARD_STOP")
        self.assertLess(journal[-1]["amount"], prior.amount)

    async def test_breaker_during_vote_blocks_previously_approved_entry(self):
        pipe = self.pipeline()
        await pipe.process(quotes(token("A", NOW - 30), token("B", NOW - 30)))
        await self.reprice_during_ballot(pipe, [token(s, price=.1) for s in "AB"])
        book = pipe.account.snapshot()
        self.assertLess(book["equity"], 8.50)
        self.assertEqual(book["halt_until"], NOW + 86400)
        self.assertEqual([h["action"] for h in book["history"]], ["BUY", "BUY"])
        journal = self.journal()
        self.assertEqual([r["event"] for r in journal[-2:]], ["breaker", "skip"])
        self.assertIn("MACRO_CHIEF", journal[-1]["vetoes"])

    async def test_reprice_started_before_new_buy_still_stops_original_position(self):
        pipe = self.pipeline()
        await pipe.process(quotes(token("A", NOW - 30)))
        ready, release = asyncio.Event(), asyncio.Event()

        async def reprice(held):
            self.assertEqual(held, [token("A").mint])
            ready.set()
            await release.wait()
            return quotes(held=[token("A", price=.77)])

        check = asyncio.create_task(pipe.check_positions(SimpleNamespace(reprice=reprice)))
        try:
            await asyncio.wait_for(ready.wait(), 3)
            await pipe.process(quotes(token("B"), held=[token("A", NOW - 5)]))
        finally:
            release.set()
            await asyncio.wait_for(check, 3)
        self.assertEqual(pipe.account.held(), [token("B").mint])
        self.assertFalse(pipe.account.snapshot()["stale"])
        self.assertEqual(self.journal()[-1]["action"], "HARD_STOP")

    async def test_depth_collapse_uses_exit_proceeds_even_if_spot_price_doubles(self):
        pipe = self.pipeline()
        await pipe.process(quotes(token("A", NOW - 30)))
        thin = token("A", price=2, liquidity_usd=.10)
        feeds = SimpleNamespace(reprice=AsyncMock(return_value=quotes(held=[thin])))
        await pipe.check_positions(feeds)
        self.assertFalse(pipe.account.held())
        sale = self.journal()[-1]
        self.assertEqual(sale["action"], "HARD_STOP")
        self.assertLess(sale["amount"], .05)
        self.assertEqual(pipe.account.snapshot()["realized"], sale["pnl"])

    async def test_worker_exception_is_redacted_and_recovery_resets_fault_streak(self):
        pipe = self.pipeline()
        broken = AsyncMock(side_effect=RuntimeError("private exception contents"))
        with patch.dict(pipe.engine.voters, TG_SCANNER=broken):
            await pipe.process(quotes(token("A")))
        self.assertFalse(pipe.account.held())
        self.assertEqual(pipe.status["fault_streak"], 1)
        self.assertEqual(pipe.totals["errors"], 1)
        self.assertEqual(pipe.status["agents"]["TG_SCANNER"]["faults"], 1)
        self.assertNotIn("private exception contents", pipe.log.read_text(encoding="utf-8"))
        await pipe.process(quotes(token("A")))
        self.assertEqual(pipe.status["fault_streak"], 0)
        self.assertEqual(pipe.status["agents"]["TG_SCANNER"]["ok"], 1)
        self.assertEqual([r["event"] for r in self.journal()], ["skip", "buy"])

    async def test_stop_requested_during_resizing_prevents_second_fill(self):
        pipe = self.pipeline()
        evaluate = pipe.engine.evaluate
        stop = asyncio.Event()

        async def request_stop(candidate, book, now):
            result = await evaluate(candidate, book, now)
            if book["positions"]:
                stop.set()
            return result

        with patch.object(pipe.engine, "evaluate", request_stop):
            await pipe.process(quotes(token("A"), token("B")), stopped=stop.is_set)
        self.assertTrue(stop.is_set())
        self.assertEqual(pipe.account.held(), [token("A").mint])
        self.assertEqual(pipe.totals["entries"], 1)

    async def test_quote_expires_while_approved_ballot_is_in_flight(self):
        pipe = self.pipeline()
        evaluate = pipe.engine.evaluate

        async def slow_vote(*args):
            result = await evaluate(*args)
            self.assertTrue(result[0].approved)
            self.now += MAX_AGE + 1
            return result

        with patch.object(pipe.engine, "evaluate", slow_vote):
            await pipe.process(quotes(token("A")))
        self.assertEqual([r["event"] for r in self.journal()], ["skip"])
        self.assertEqual(pipe.account.snapshot()["cash"], 10)

    async def test_demo_reports_each_tier_and_trailing_exit_exactly_once(self):
        pipe = self.pipeline()
        for i in range(4):
            await pipe.process(demo_batch(i, NOW + 10 * i), now=NOW + 10 * i)
        exits = [r["action"] for r in self.journal() if r["event"] == "exit"]
        self.assertEqual(exits, ["TP1", "TP2", "TRAILING_STOP"])
        self.assertFalse(pipe.account.held())
        self.assertEqual(pipe.totals["entries"], 1)
        self.assertEqual(pipe.totals["vetoes"], 8)

    def test_rolling_history_emits_only_new_fills(self):
        rows = [{"at": i} for i in range(258)]
        self.assertEqual(count_fills(rows[:256], rows[2:]), rows[-2:])
        self.assertEqual(count_fills(rows[2:], rows[2:]), [])
