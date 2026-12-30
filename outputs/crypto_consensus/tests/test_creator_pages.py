"""End-to-end and adversarial checks for public creator-history pagination."""
import asyncio
import json
import unittest
from unittest.mock import patch

import httpx

from agents.proof import dev_complete
from data import creator
from tests import test_creator as fx
from tests import test_creator_long as long
from tests import test_creator_rotation as rot


class PagedHistory(unittest.IsolatedAsyncioTestCase):
    def seed(self, *args, **kwargs):
        return self.fresh(rot.Rotation.seed(self, *args, **kwargs))

    inspect = rot.Rotation.inspect
    fresh = long.LongHistory.fresh
    background = long.LongHistory.background
    complete = long.LongHistory.complete

    async def asyncSetUp(self):
        self.cursors = []
        self.intercept = None
        await long.LongHistory.asyncSetUp(self)

    async def respond(self, request):
        if request.method == "POST":
            body = json.loads(request.content)
            if body["method"] == "getSignaturesForAddress":
                before = body["params"][1].get("before")
                self.cursors.append(before)
                if self.intercept is not None:
                    r = self.intercept(before)
                    if r is not None:
                        return r
        return await rot.Rotation.respond(self, request)

    def advance(self, seconds):
        self.now += seconds
        self.tick += seconds
        self.state.prune()

    async def get(self, c):
        return await creator._signatures(self.client, self.state, c.creator, creator._RPC)

    async def test_over_one_thousand_complete_refresh_no_partial_clearance(self):
        c = await self.complete(1002)
        creator.claim_rechecks(self.client, [c])
        final = await self.inspect(c)
        self.assertTrue(dev_complete(final, self.now), final.dev_status)
        self.assertEqual(len(self.details), 1002)
        self.assertEqual(self.cursors, [None, fx.sig(35)] * 2)
        self.assertLessEqual(self.peak, 3)
        self.assertEqual(final.dev_prior_launches, 1)

    async def test_exact_multiple_needs_empty_page_after_failed_cursor(self):
        c = self.seed(1, 2000, successes=2)
        reviewed = await self.inspect(c)
        self.assertTrue(dev_complete(reviewed, self.now), reviewed.dev_status)
        self.assertEqual(self.cursors, [None, fx.sig(1033), fx.sig(33)])
        self.assertEqual(len(self.details), 2)
        self.assertEqual(self.state.history_seen[c.creator][1][0], 2000)
        self.assertFalse(self.state.walks or self.state.prefixes)

    async def test_old_outflow_on_third_page_remains_a_refusal(self):
        c = self.seed(1, 2004, successes=4)
        good = [r for r in self.pages[c.creator] if r["err"] is None]
        _, old = self.transactions[good[-2]["signature"]]
        old["meta"]["preTokenBalances"] = [dict(fx.balance(fx.address(101), 20), owner=c.creator)]
        final = await self.inspect(c)
        self.assertFalse(dev_complete(final, self.now))
        self.assertIn("outflow", final.dev_status)
        self.assertEqual(len(self.cursors), 3)
        self.assertEqual(len(self.details), 4)

    async def test_second_page_corruption_is_not_a_vote(self):
        for i, changes in enumerate(({"signature": fx.sig(32+1001)}, {"slot": 100_000},
                                     {"err": "unknown failure"}, {"confirmationStatus": "confirmed"},
                                     {"slot": True}), start=1):
            c = self.seed(i, 1001, successes=2)
            if "signature" in changes:
                changes["signature"] = self.pages[c.creator][0]["signature"]
            self.pages[c.creator][-1].update(changes)
            final = await self.inspect(c)
            self.assertFalse(dev_complete(final, self.now), changes)
            self.assertIsNone(self.state.cached(("history", c.creator)))
        self.assertFalse(self.details)

    async def test_interrupted_walk_keeps_first_sample_time_without_details(self):
        c = self.seed(1, 1020, successes=3)
        self.intercept = lambda before: httpx.Response(429, headers={"retry-after": "1"}) if before else None
        at = self.now
        final = await self.inspect(c)
        self.assertFalse(dev_complete(final, self.now))
        self.assertFalse(self.details or self.state.backlog)
        self.assertIn(c.creator, self.state.walks)
        self.assertIsNone(self.state.cached(("history", c.creator)))
        self.intercept = None
        self.advance(61)
        final = await self.inspect(self.fresh(c))
        self.assertTrue(dev_complete(final, self.now), final.dev_status)
        self.assertEqual(self.cursors, [None, fx.sig(53), fx.sig(53)])
        self.assertEqual(final.dev_at, at)
        self.assertEqual(len(self.details), 3)

    async def test_expired_walk_cannot_restart_from_a_truncated_new_head(self):
        c = self.seed(1, 1020, successes=2)
        with patch.object(creator, "_PAGES_PER_TURN", 1):
            with self.assertRaises(creator._Backoff):
                await self.get(c)
        self.advance(91)
        self.pages[c.creator] = self.pages[c.creator][-2:]
        with self.assertRaisesRegex(creator._Incomplete, "missing records"):
            await self.get(c)
        self.assertEqual(self.cursors, [None, None])
        self.assertFalse(self.details or self.state.walks)

    async def test_expired_prefix_with_valid_prepend_and_exact_history_suffix(self):
        c = self.seed(1, 1001, successes=2)
        with patch.object(creator, "_PAGES_PER_TURN", 1):
            with self.assertRaises(creator._Backoff):
                await self.get(c)
        self.advance(91)
        page = self.pages[c.creator]
        page.insert(0, dict(fx.listing(1034), err="AccountNotFound"))
        self.assertEqual(len(await self.get(c)), 2)
        self.advance(91)
        page.insert(0, fx.listing(1035))
        self.assertEqual(len(await self.get(c)), 3)
        self.advance(91)
        page[-3]["err"] = None
        with self.assertRaisesRegex(creator._Incomplete, "missing records"):
            await self.get(c)
        self.assertFalse(self.details)

    async def test_new_activity_must_survive_two_interrupted_refreshes(self):
        c = self.seed(1, 1003, successes=3)
        page = self.pages[c.creator]
        with patch.object(creator, "_PAGES_PER_TURN", 1):
            with self.assertRaises(creator._Backoff):
                await self.get(c)
            self.advance(91)
            page.insert(0, fx.listing(1036))
            with self.assertRaises(creator._Backoff):
                await self.get(c)
        self.advance(91)
        self.assertEqual(len(self.state.prefixes[c.creator][1]), 2)
        newer = page.pop(0)
        with self.assertRaisesRegex(creator._Incomplete, "missing records"):
            await self.get(c)
        self.advance(91)
        page.insert(0, newer)
        self.assertEqual(len(await self.get(c)), 4)
        self.assertFalse(self.state.prefixes or self.details)

    async def test_terminal_observation_after_deadline_can_only_prevent_clearance(self):
        c = self.seed(1, 1004, successes=3)

        def late(before):
            if before:
                self.now += 91
                self.tick += 91

        self.intercept = late
        with self.assertRaises(creator._Backoff):
            await self.get(c)
        self.assertFalse(self.state.history_seen or self.state.walks or self.details)
        self.assertIsNone(self.state.cached(("history", c.creator)))
        self.intercept = None
        self.pages[c.creator].pop()
        with self.assertRaisesRegex(creator._Incomplete, "missing records"):
            await self.get(c)
        self.assertFalse(self.state.history_seen or self.details)

    async def test_confirmed_prepend_rebinds_existing_work_without_renewing_it(self):
        c = self.seed(1, 1002, successes=280)
        await self.inspect(c)
        key = (c.mint, c.pair)
        original = self.state.rechecks[key]
        prior = self.state.backlog[key]
        creator.claim_rechecks(self.client, [c])
        self.advance(91)
        self.pages[c.creator].insert(0, fx.listing(1035))
        with patch.object(creator, "_PAGES_PER_TURN", 1):
            final = await self.inspect(self.fresh(c))
            await asyncio.gather(*self.state.jobs.values())
            await asyncio.sleep(0)
        self.assertFalse(final.dev_at)
        self.assertEqual(self.state.rechecks[key], original)
        job = self.state.backlog[key]
        self.assertTrue(creator._queued(self.state, key, job))
        self.assertEqual(job.events[1:], prior.events)
        self.assertEqual(job.page[0], 1003)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))

    async def test_unfinished_details_can_resume_after_a_fresh_paginated_list(self):
        c = self.seed(1, 1002, successes=24)
        await self.inspect(c)
        self.assertEqual(len(self.details), 6)
        key = (c.mint, c.pair)
        self.state.backlog.clear()
        self.state.rechecks.clear()
        self.advance(91)
        with patch.object(creator, "_PAGES_PER_TURN", 1):
            await self.inspect(self.fresh(c))
            await asyncio.gather(*self.state.jobs.values())
            await asyncio.sleep(0)
        self.assertEqual(self.state.rechecks[key][1], 18)
        self.assertEqual(await self.background([c]), 1)
        self.assertEqual(len(self.details), 12)

    async def test_cancelled_second_request_has_no_vote_and_can_resume(self):
        c = self.seed(1, 1010, successes=2)

        def interrupt(before):
            if before:
                raise asyncio.CancelledError

        self.intercept = interrupt
        with self.assertRaises(asyncio.CancelledError):
            await self.get(c)
        self.assertFalse(self.details or self.state.history_seen)
        self.intercept = None
        self.assertEqual(len(await self.get(c)), 2)
        self.assertEqual(self.cursors, [None, fx.sig(43), fx.sig(43)])

    async def test_idle_only_and_pause_in_flight(self):
        c = self.seed(1, 1020, successes=2)

        def pause(before):
            if before:
                creator.public_history(self.client, idle=False)

        self.intercept = pause
        result = await self.inspect(c)
        self.assertFalse(dev_complete(result, self.now))
        self.assertFalse(self.details or self.state.walks or self.state.history_seen)
        self.intercept = None
        self.assertFalse((await self.inspect(c)).dev_at)
        self.assertEqual(self.cursors, [None, fx.sig(53), None])
        creator.public_history(self.client, idle=True)
        self.assertEqual(len(await self.get(c)), 2)
        self.assertEqual(self.cursors[-2:], [None, fx.sig(53)])

    async def test_no_paging_if_four_reserved_requests_are_all_that_remain(self):
        c = self.seed(1, 1001, successes=2)
        self.state.calls["rpc"] = [self.tick] * 13
        with self.assertRaises(creator._Backoff):
            await self.get(c)
        self.assertEqual(self.cursors, [None])
        self.assertEqual(len(self.state.calls["rpc"]), 14)
        self.advance(61)
        self.assertEqual(len(await self.get(c)), 2)
        self.assertEqual(self.cursors, [None, fx.sig(34)])

    async def test_page_work_bound_can_resume_without_starting_another_vote(self):
        c = self.seed(1, 5001, successes=2)
        with self.assertRaises(creator._Backoff):
            await self.get(c)
        self.assertEqual(len(self.cursors), 5)
        self.assertFalse(self.details or self.state.history_seen)
        self.assertEqual(len(await self.get(c)), 2)
        self.assertEqual(self.cursors[-1], fx.sig(34))

    async def test_background_finishes_but_never_supplies_a_late_vote(self):
        c = self.seed(1, 2001, successes=311)
        with patch.object(creator, "_PAGES_PER_TURN", 1):
            result = await self.inspect(c)
            await asyncio.gather(*self.state.jobs.values())
            await asyncio.sleep(0)
        self.assertIn("paging in progress", result.dev_status)
        self.assertIsNone(result.dev_at)
        self.assertEqual(self.cursors, [None, fx.sig(1034), fx.sig(34)])
        self.assertFalse(self.details or self.state.jobs or self.state.prefetching)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        self.assertEqual(len(self.state.backlog[(c.mint, c.pair)].events), 311)
        self.assertEqual(await self.background([c]), 1)
        self.assertEqual(len(self.details), 6)

    async def test_background_stops_when_the_wallet_needs_priority(self):
        c = self.seed(1, 2002, successes=4)

        def pause(before):
            if before:
                creator.public_history(self.client, idle=False)

        with patch.object(creator, "_PAGES_PER_TURN", 1):
            self.intercept = pause
            result = await self.inspect(c)
            await asyncio.gather(*self.state.jobs.values())
            await asyncio.sleep(0)
        self.assertEqual(len(self.cursors), 2)
        self.assertFalse(result.dev_at or self.state.jobs or self.state.backlog)
        self.assertFalse(self.state.history_seen or self.state.walks or self.details)

    async def test_background_without_progress_never_retries_in_a_loop(self):
        c = self.seed(1, 2002, successes=4)

        def stall(before):
            if before:
                raise httpx.ReadTimeout("fixture")

        self.intercept = stall
        result = await self.inspect(c)
        await asyncio.gather(*self.state.jobs.values())
        await asyncio.sleep(0)
        self.assertFalse(result.dev_at or self.state.jobs or self.state.backlog)
        self.assertEqual(self.cursors, [None, fx.sig(1035), fx.sig(1035)])
        self.assertFalse(self.state.history_seen or self.details)
        prior = self.state.walks[c.creator]
        self.advance(91)
        with self.assertRaises(creator._Backoff):
            await creator._signatures(self.client, self.state, c.creator, creator._RPC, resume=prior)
        self.assertEqual(len(self.cursors), 3)

    async def test_successful_page_continuation_cannot_consume_reserved_calls(self):
        c = self.seed(1, 3001, successes=2)
        self.state.calls["rpc"] = [self.tick] * 12
        with patch.object(creator, "_PAGES_PER_TURN", 1):
            result = await self.inspect(c)
            await asyncio.gather(*self.state.jobs.values())
            await asyncio.sleep(0)
        self.assertEqual(len(self.cursors), 2)
        self.assertEqual(len(self.state.calls["rpc"]), 14)
        self.assertFalse(result.dev_at or self.state.jobs or self.details or self.state.history_seen)

    async def test_very_large_history_enters_only_the_background_queue(self):
        c = self.seed(1, 7750, successes=7410)
        reviewed = await self.inspect(c)
        await asyncio.gather(*self.state.jobs.values())
        await asyncio.sleep(0)
        self.assertEqual(len(self.cursors), 8)
        self.assertEqual(len(self.state.backlog[(c.mint, c.pair)].events), 7410)
        self.assertEqual(self.state.history_seen[c.creator][1][0], 7750)
        self.assertFalse(reviewed.dev_at or self.details or creator.creator_rechecks(
            self.client, foreground=True))

    async def test_raw_limit_requires_a_terminal_page_and_exactly_one_more_fails(self):
        original = creator.PUBLIC_SIGNATURES
        for idx, n in enumerate((original, original + 1), 1):
            self.advance(95)
            c = self.seed(idx, n, successes=2)
            for _ in range(2):
                with self.assertRaises(creator._Backoff):
                    await self.get(c)
            if n == original:
                self.assertEqual(len(await self.get(c)), 2)
                self.assertEqual(self.state.history_seen[c.creator][1][0], original)
            else:
                with self.assertRaisesRegex(creator._Incomplete, "earlier history unknown"):
                    await self.get(c)
                self.assertIsNone(self.state.history_seen[c.creator][1])
            self.assertEqual(len(self.state.calls["rpc"]), 13)
            self.assertFalse(self.details)

    async def test_hard_limits_do_not_accept_a_sample_or_shrunken_response(self):
        for i, cap, reason in ((1, "PUBLIC_SIGNATURES", creator.DEEP_SIGNATURE_LIMIT),
                               (2, "PUBLIC_DETAILS", creator.DEEP_DETAIL_LIMIT)):
            c = self.seed(i, 1002)
            with patch.object(creator, cap, 1001):
                with self.assertRaises(creator._Incomplete) as failure:
                    await self.get(c)
            self.assertEqual(str(failure.exception), reason)
            self.assertFalse(self.details or self.state.walks)
            self.advance(7500)
            self.pages[c.creator] = self.pages[c.creator][-2:]
            with self.assertRaises(creator._Incomplete):
                await self.get(c)
            self.assertIsNone(self.state.history_seen[c.creator][1])

    async def test_paged_but_few_successes_stop_background_when_wallet_busy(self):
        c = self.seed(1, 1002, successes=25)
        first = await self.inspect(c)
        self.assertIsNone(first.dev_at)
        self.assertEqual(len(self.details), 6)
        creator.public_history(self.client, idle=False)
        self.assertEqual(await self.background([c]), 0)
        self.assertEqual(len(self.details), 6)
        self.assertFalse(creator._complete_records(self.state, c.creator))
        creator.public_history(self.client, idle=True)
        self.assertEqual(await self.background([c]), 1)
        self.assertGreater(len(self.details), 6)

    async def test_details_do_not_outlive_the_complete_history_witness(self):
        c = self.seed(1, 1002, successes=610)
        await self.inspect(c)
        prior = self.state.history_seen[c.creator]
        self.advance(161)
        self.assertEqual(await self.background([c]), 1)
        self.assertTrue(self.details)
        last = max(v[0] for v in self.state.evidence.values())
        self.assertGreater(self.state.history_seen[c.creator][0], last)
        self.assertGreater(last, prior[0])
        self.assertEqual(self.state.history_seen[c.creator][1], prior[1])
        self.assertIsNone(self.state.cached(("history", c.creator)))
        self.assertFalse(creator._complete_records(self.state, c.creator))

    async def test_one_shot_public_and_custom_keep_the_original_request_budget(self):
        for i, provider in enumerate(("", "https://example.invalid"), 1):
            c = self.seed(i, 1001, successes=2)
            self.state.long_reads = None
            with patch.object(creator, "getenv", {"CREATOR_RPC_URL": provider}.get):
                with self.assertRaisesRegex(creator._Incomplete, "999 signatures"):
                    await self.get(c)
        self.assertEqual(self.cursors, [None, None])
        self.assertFalse(self.details or self.state.walks)
