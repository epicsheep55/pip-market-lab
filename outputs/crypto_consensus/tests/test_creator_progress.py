"""Independent fixture clocks, mocked providers and no live network access."""
import asyncio
from dataclasses import replace
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx

from agents.proof import dev_complete
from data import creator
from tests import test_creator as fixtures, test_creator_rotation as rotation
from tests.test_creator import NEW, OLD, OWNER, report, sig


class Queue(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rotation.Rotation.asyncSetUp
    seed = rotation.Rotation.seed
    inspect = rotation.Rotation.inspect
    respond = rotation.Rotation.respond

    async def test_short_page_can_finish_under_a_shared_rpc_limit(self):
        # Two preflights and four transaction reads are left this minute.
        # The larger issuer has arrived first but cannot finish this minute.
        long, short = self.seed(1, 12), self.seed(2, 2)
        state = creator._states.setdefault(self.client, creator._State())
        state.calls["rpc"] = [time.monotonic()] * 12
        a, b = await asyncio.gather(*(creator._step(self.client, state, token, discover=True)
                                      for token in (long, short)))
        self.assertEqual(self.lookups, [long.creator, short.creator])
        self.assertEqual(self.details, [short.creator] * 2 + [long.creator] * 2)
        self.assertIn("2/12", a[1])
        self.assertFalse(a[0])
        self.assertEqual(len(b[0]), 2)
        self.assertEqual(self.simultaneous_issuers, 1)
        self.assertLessEqual(self.peak, 3)
        self.assertFalse(state.waiting)
        self.assertEqual(len(state.calls["rpc"]), 18)
        # All corroboration steps still have to run before Dev Check can vote.
        self.assertTrue(dev_complete(await self.inspect(short), time.time()))
        self.assertFalse(dev_complete(await self.inspect(long), time.time()))
        self.assertEqual(len(state.calls["rpc"]), 18)

    async def test_six_issuer_workload_with_eighteen_actual_rpc_reads(self):
        candidates = [self.seed(i, size) for i, size in enumerate((16, 14, 2, 2, 2, 2))]

        async def assess_batch():
            state = creator._states.setdefault(self.client, creator._State())
            pages = await asyncio.gather(*(creator._step(self.client, state, c, discover=True)
                                           for c in candidates))
            results = [await self.inspect(c) for c in candidates]
            self.assertEqual(len(state.calls["rpc"]), 18)
            self.assertLessEqual(len(state.calls.get("rug", [])), 9)
            self.assertEqual(len(self.lookups), 6)
            self.assertEqual(len(self.details), 12)
            self.assertEqual(self.simultaneous_issuers, 1)
            self.assertLessEqual(self.peak, 3)
            self.assertEqual(sum(bool(rows) for rows, _ in pages),
                             sum(dev_complete(c, time.time()) for c in results))
            return [dev_complete(c, time.time()) for c in results]

        # Reproduce the previous first-come transaction lock on the same fixtures.
        with patch.object(creator._State, "detail_turn", lambda state, n: state.transactions):
            self.assertEqual(await assess_batch(), [False] * 6)
        await creator.close_creator_reads(self.client)
        self.lookups.clear()
        self.details.clear()
        self.assertEqual(await assess_batch(), [False, False, True, True, True, True])
        self.assertEqual(self.details.count(candidates[1].creator), 4)

    async def test_equal_work_is_fifo_and_cancelled_tickets_cannot_stall(self):
        state = creator._State()
        entered, release, trace = asyncio.Event(), asyncio.Event(), []

        async def job(name, remaining):
            async with state.detail_turn(remaining):
                trace.append(name)
                entered.set()
                await release.wait()

        active = asyncio.create_task(job("active", 11))
        await asyncio.wait_for(entered.wait(), 1)
        tasks = [asyncio.create_task(job(name, cost)) for name, cost in
                 (("a", 6), ("b", 3), ("c", 3), ("d", 1))]
        await asyncio.sleep(0)
        self.assertEqual(trace, ["active"])
        tasks[-1].cancel()
        active.cancel()
        release.set()
        await asyncio.wait_for(asyncio.gather(active, *tasks, return_exceptions=True), 1)
        self.assertEqual(trace, ["active", "b", "c", "a"])
        self.assertFalse(state.waiting)
        self.assertFalse(state.transactions.locked())

    async def test_spare_reads_skip_a_busy_issuer_without_abandoning_its_page(self):
        a, b = self.seed(1, 14), self.seed(2, 15)
        await self.inspect(a)
        await self.inspect(b)
        state = creator._states[self.client]
        self.assertEqual(self.details.count(b.creator), 6)
        state.calls["rpc"].clear()
        state.jobs[a.creator] = asyncio.create_task(asyncio.sleep(0))
        count = creator.continue_history(self.client, [a, b], [])
        self.assertEqual(count, 2)
        self.assertIn(b.creator, state.jobs)
        await asyncio.gather(*state.jobs.values())
        self.assertEqual(self.details.count(a.creator), 6)
        self.assertEqual(self.details.count(b.creator), 12)
        self.assertIn((a.mint, a.pair), state.backlog)
        self.assertIn((b.mint, b.pair), creator.creator_rechecks(self.client, foreground=True))
        self.assertEqual(len(state.calls["rpc"]), 6)

    async def test_overflow_reuses_only_negative_facts_and_fails_closed_after_refresh(self):
        c = self.seed(1, 1000, successes=2)
        first = await self.inspect(c)
        self.assertIn("999 signatures", first.dev_status)
        self.assertFalse(self.details)
        state = creator._states[self.client]
        until = state.history_seen[c.creator][0]
        now, tick = time.time(), time.monotonic()
        self.pages[c.creator] = [fixtures.listing(34), fixtures.listing(33)]
        for delta in (905, 1850, 3600, 5400):
            clock = SimpleNamespace(time=lambda: now + delta, monotonic=lambda: tick + delta)
            with patch.object(creator, "time", clock):
                review = await self.inspect(replace(c, observed_at=now + delta, audit_at=now + delta))
                self.assertIn("999 signatures", review.dev_status)
                self.assertIsNone(review.dev_at)
                self.assertIsNone(review.dev_rugs)
                self.assertIsNone(review.dev_dumps)
        self.assertEqual(self.lookups, [c.creator])
        self.assertGreater(state.history_seen[c.creator][0], until)
        self.assertIsNone(state.history_seen[c.creator][1])
        self.assertLessEqual(state.summaries["history", c.creator][0], until)
        with patch.object(creator, "time", SimpleNamespace(time=lambda: now + 7210,
                                                           monotonic=lambda: tick + 7210)):
            checked = await self.inspect(replace(c, observed_at=now + 7210, audit_at=now + 7210))
        self.assertIn("missing records", checked.dev_status)
        self.assertIsNone(checked.dev_at)
        self.assertEqual(len(self.lookups), 2)
        self.assertFalse(self.details)

    async def test_previously_overflowing_successes_cannot_clear_on_a_later_short_page(self):
        c = self.seed(1, 241)
        result = await self.inspect(c)
        self.assertIn("240 successful", result.dev_status)
        self.seed(1, 2)
        now, tick = time.time(), time.monotonic()
        for delta in (950, 4000, 7600, 13800, 17500):
            clock = SimpleNamespace(time=lambda: now + delta, monotonic=lambda: tick + delta)
            with patch.object(creator, "time", clock):
                checked = await self.inspect(replace(c, observed_at=now + delta, audit_at=now + delta))
                self.assertIsNone(checked.dev_at)
                self.assertIsNone(checked.dev_rugs)
                self.assertIsNone(checked.dev_dumps)
                self.assertFalse(creator.creator_rechecks(self.client))
        self.assertEqual(len(self.lookups), 4)
        self.assertFalse(self.details)

    async def test_expired_records_never_count_toward_a_later_ballot(self):
        c = self.seed(1, 2)
        result = await self.inspect(c)
        self.assertTrue(dev_complete(result, time.time()))
        state = creator._states[self.client]
        event = (c.creator, sig(33), 33)
        state.evidence[event] = (0, state.evidence[event][1])
        self.assertEqual(creator._progress(state, c.creator), (1, 2))
        self.assertFalse(creator._complete_records(state, c.creator))
        rows, _ = await creator._records(self.client, state, c, discover=True)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(self.details), 3)
        state.summaries["history", c.creator] = (0, state.summaries["history", c.creator][1])
        self.assertEqual(creator._progress(state, c.creator), (0, 0))
        self.assertFalse(creator._complete_records(state, c.creator))


class Corroboration(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.CreatorTest.asyncSetUp
    handle = fixtures.CreatorTest.handle

    async def test_concurrent_readers_share_report_market_and_signature_reads(self):
        async def provider(request):
            await asyncio.sleep(.01)
            return self.handle(request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            results = await asyncio.gather(*(
                creator.verify_history(client, self.c, [OLD], complete=True) for _ in range(5)))
            self.assertTrue(all(dev_complete(r, time.time()) for r in results))
            self.assertEqual(sum(r.method == "GET" for r in self.logs), 2)
            self.assertEqual(sum(r.method == "POST" for r in self.logs), 3)
            self.assertEqual(len(set(v.dev_at for v in results)), 1)
            self.assertFalse(creator._states[client].lookups)
            await creator.close_creator_reads(client)

    async def test_concurrent_warning_reaches_every_caller_even_during_slow_index(self):
        self.reports[OLD] = report(OLD, flagged=True)
        started, release = asyncio.Event(), asyncio.Event()

        async def persist(*_args, **_kwargs):
            started.set()
            await release.wait()

        state = creator._State()
        warnings = [creator.CreatorWarnings() for _ in range(3)]
        with patch.object(creator.asyncio, "to_thread", new=persist):
            first = asyncio.create_task(creator._report(self.client, state, OWNER, OLD, warnings[0]))
            await asyncio.wait_for(started.wait(), 1)
            try:
                peers = await asyncio.wait_for(asyncio.gather(*(
                    creator._report(self.client, state, OWNER, OLD, alert)
                    for alert in warnings[1:])), 1)
                self.assertTrue(all(r.rugged for r in peers))
                self.assertEqual([entry.rugs for entry in warnings], [1, 1, 1])
                self.assertEqual(len(self.logs), 1)
            finally:
                release.set()
                await first

    async def test_expired_issuer_report_does_not_get_reissued_with_a_new_timestamp(self):
        state = creator._State()
        first = await creator._report(self.client, state, OWNER, OLD)
        self.assertFalse(first.rugged)
        key = ("rug", OWNER, OLD)
        state.summaries[key] = (0, first)
        self.reports[OLD] = report(OLD, flagged=True)
        second = await creator._report(self.client, state, OWNER, OLD)
        self.assertTrue(second.rugged)
        self.assertEqual(len(self.logs), 2)

    async def test_replaced_history_or_report_during_market_probe_cannot_clear(self):
        for source in ("history", "rug"):
            async def interleaved(request):
                if request.url.host == "api.dexscreener.com":
                    state = creator._states[client]
                    if source == "history":
                        key = ("history", OWNER)
                        old = state.summaries[key][1]
                        state.summaries[key] = time.monotonic() + 90, [(sig(3), 3), *old]
                    else:
                        key = ("rug", OWNER, OLD)
                        state.summaries[key] = time.monotonic() + 60, creator._Prior(False, False, "issue")
                    state.sampled[key] = time.time()
                return self.handle(request)

            async with httpx.AsyncClient(transport=httpx.MockTransport(interleaved)) as client:
                result = await creator.observe_launch(client, self.c, report(NEW))
                self.assertIsNone(result.dev_at)
                self.assertIsNone(result.dev_rugs)
                self.assertIsNone(result.dev_dumps)
                self.assertFalse(dev_complete(result, time.time()))
                self.assertIn("fresh review needed", result.dev_status)

    async def test_newly_flagged_report_during_market_probe_stays_a_warning(self):
        async def interleaved(request):
            if request.url.host == "api.dexscreener.com":
                state = creator._states[client]
                key = ("rug", OWNER, OLD)
                state.summaries[key] = time.monotonic() + 300, creator._Prior(True, True)
                state.sampled[key] = time.time()
            return self.handle(request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(interleaved)) as client:
            warnings = creator.CreatorWarnings()
            result = await creator.observe_launch(client, self.c, report(NEW), warnings=warnings)
            self.assertIsNone(result.dev_at)
            self.assertEqual((result.dev_rugs, result.dev_dumps), (1, 1))
            self.assertEqual((warnings.rugs, warnings.sales), (1, 1))
            self.assertFalse(creator.creator_rechecks(client))

    async def test_temporary_issuer_or_market_interruption_gets_one_earned_recheck(self):
        for host in ("api.rugcheck.xyz", "api.dexscreener.com"):
            attempts = 0

            async def timeout(request):
                nonlocal attempts
                if request.url.host == host:
                    attempts += 1
                    if attempts <= 2:
                        raise httpx.ReadTimeout("private endpoint data")
                return self.handle(request)

            async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as client:
                result = await creator.observe_launch(client, self.c, report(NEW))
                self.assertIsNone(result.dev_at)
                self.assertNotIn("private endpoint", result.dev_status)
                self.assertEqual(creator.creator_rechecks(client), ((NEW, self.c.pair),))
                creator.claim_rechecks(client, [self.c])
                again = await creator.observe_launch(client, self.c, report(NEW))
                self.assertIsNone(again.dev_at)
                self.assertFalse(creator.creator_rechecks(client))
                # The next natural review still checks all of the actual evidence.
                ready = await creator.observe_launch(client, self.c, report(NEW))
                self.assertTrue(dev_complete(ready, time.time()))
                self.assertEqual(attempts, 3)

    async def test_confirmed_problem_or_inactivity_has_no_reserved_retry(self):
        for status in ("inactive", "unresolved", "flagged"):
            self.markets = [] if status == "inactive" else [fixtures.market()]
            self.reports[OLD] = report(OLD, flagged=status == "flagged")
            if status == "unresolved":
                self.reports[OLD]["risks"] = [{"level": "danger", "name": "Unresolved"}]
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
                result = await creator.observe_launch(client, self.c, report(NEW))
                self.assertIsNone(result.dev_at)
                self.assertFalse(creator.creator_rechecks(client))
                if status == "flagged":
                    self.assertEqual(result.dev_rugs, 1)
