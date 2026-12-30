"""Long public pages must never clear a vote based on a partial history."""
import asyncio
from dataclasses import replace
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agents.proof import dev_complete
from data import creator
from tests import test_creator_rotation as rotation


class LongHistory(unittest.IsolatedAsyncioTestCase):
    seed = rotation.Rotation.seed
    respond = rotation.Rotation.respond
    inspect = rotation.Rotation.inspect

    async def asyncSetUp(self):
        await rotation.Rotation.asyncSetUp(self)
        self.now = time.time()
        self.tick = time.monotonic()
        self.enterContext(patch.object(creator, "time", SimpleNamespace(
            time=lambda: self.now, monotonic=lambda: self.tick)))
        self.enterContext(patch.object(creator, "_WAIT", 5))
        creator.public_history(self.client, idle=True)
        self.state = creator._states[self.client]

    def fresh(self, c):
        return replace(c, observed_at=self.now, audit_at=self.now)

    async def background(self, candidates, selected=()):
        current = [self.fresh(c) for c in candidates]
        count = creator.continue_history(self.client, current, list(selected))
        await asyncio.gather(*self.state.jobs.values())
        await asyncio.sleep(0)
        self.assertLessEqual(sum(self.tick - t < 60 for t in self.state.calls["rpc"]), 18)
        return count

    async def complete(self, size):
        c = self.fresh(self.seed(1, size))
        key = (c.mint, c.pair)
        first = await self.inspect(c)
        self.assertIn(f"0/{size}", first.dev_status)
        self.assertIsNone(first.dev_at)
        self.assertFalse(self.details)
        self.assertIn(key, self.state.backlog)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        for _ in range((size+5)//6):
            if key not in self.state.backlog:
                break
            before = len(self.details)
            self.assertEqual(await self.background([c], [c]), 1)
            self.assertGreater(len(self.details), before)
            self.assertLessEqual(len(self.details)-before, 6)
            self.tick += 31
            self.now += 31
        self.assertNotIn(key, self.state.backlog)
        self.assertIn(key, creator.creator_rechecks(self.client, foreground=True))
        self.assertFalse(dev_complete(first, self.now))
        self.assertFalse((await self.inspect(c)).dev_at, "the old token audit is stale")
        self.assertLess(len(self.details), size)
        return self.fresh(c)

    async def test_246_refresh_page_and_finish_full_review(self):
        c = await self.complete(246)
        creator.claim_rechecks(self.client, [c])
        reviewed = await self.inspect(c)
        self.assertTrue(dev_complete(reviewed, self.now), reviewed.dev_status)
        self.assertEqual(len(self.details), 246)
        self.assertEqual(self.lookups.count(c.creator), 2)
        self.assertLessEqual(self.peak, 3)

    async def test_545_refresh_rejects_missing_oldest_record(self):
        c = await self.complete(545)
        self.pages[c.creator].pop()
        reviewed = await self.inspect(c)
        self.assertFalse(reviewed.dev_at)
        self.assertFalse(dev_complete(reviewed, self.now))
        self.assertLess(len(self.details), 545)

    async def test_public_idle_reader_queues_histories_beyond_the_old_limits(self):
        for i, size, success, pages in [(1, 601, 601, 1), (70, 1000, 300, 2)]:
            c = self.fresh(self.seed(i, size, successes=success))
            reviewed = await self.inspect(c)
            self.assertFalse(reviewed.dev_at)
            self.assertIn(f"0/{success}", reviewed.dev_status)
            self.assertEqual(self.lookups.count(c.creator), pages)
            self.assertEqual(len(self.state.backlog[(c.mint, c.pair)].events), success)
        self.assertFalse(self.details)

    async def test_disabled_and_custom_rpc(self):
        c = self.fresh(self.seed(1, 249))
        await self.inspect(c)
        creator.focus_review(self.client, c)
        self.assertTrue(self.state.focus)
        creator.public_history(self.client, idle=False)
        self.assertFalse(self.state.focus)
        self.assertEqual(await self.background([c]), 0)
        reviewed = await self.inspect(c)
        self.assertFalse(reviewed.dev_at)
        self.assertIn("paused", reviewed.dev_status)
        with patch.object(creator, "getenv", {"CREATOR_RPC_URL": "https://example.org"}.get):
            creator.public_history(self.client, idle=True)
            self.assertIsNone(self.state.long_reads)
            self.assertEqual(await self.background([c]), 0)
            self.assertFalse(creator._long_allowed(self.state))
        self.assertFalse(self.details)
        creator.public_history(self.client, idle=True)
        self.assertEqual(await self.background([c]), 1)
        self.assertEqual(len(self.details), 6)

    async def test_retry_on_ordinary_selection_still_collects_only_spare_reads(self):
        c = self.fresh(self.seed(1, 248))
        await self.inspect(c)
        self.assertEqual(await self.background([c], [c]), 1)
        creator.claim_rechecks(self.client, [c])
        reviewed = await self.inspect(c)
        self.assertIn("6/248", reviewed.dev_status)
        self.assertFalse(reviewed.dev_at)
        self.assertEqual(await self.background([c], [c]), 1)
        self.assertEqual(len(self.details), 12)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))

    async def test_four_reads_reserved_and_no_unseen_work(self):
        c = self.fresh(self.seed(1, 250))
        await self.inspect(c)
        self.assertEqual(await self.background([]), 0)
        self.state.calls["rpc"] = [self.tick]*13
        await self.background([c])
        self.assertEqual(len(self.details), 1)
        await self.background([c])
        self.assertEqual(len(self.details), 1)

    async def test_near_pass_wins_tie_but_never_delays_short_review(self):
        # Keep signature ranges disjoint for the mock transport.
        a = self.fresh(self.seed(1, 245))
        b = self.fresh(self.seed(10, 253))
        small = self.fresh(self.seed(19, 18))
        for c in (a, b):
            await self.inspect(c)
        creator.focus_review(self.client, replace(b, creator=a.creator))
        self.assertFalse(self.state.focus)
        creator.focus_review(self.client, b)
        self.assertEqual(await self.background([a,b]), 2)
        self.assertEqual(self.details, [b.creator]*6)
        self.tick += 62
        self.now += 62
        await self.inspect(self.fresh(small))
        self.assertEqual(await self.background([a,b,small]), 3)
        self.assertEqual(self.details[-6:], [small.creator]*6)

    async def test_focused_long_page_gets_one_in_three_contested_spare_turns(self):
        big = self.fresh(self.seed(1, 251))
        small = self.fresh(self.seed(15, 92))
        for c in (big, small):
            self.assertIsNone((await self.inspect(c)).dev_at)
        creator.focus_review(self.client, big)
        for expected in (small, small, big, small):
            self.tick += 31
            self.now += 31
            start = len(self.details)
            self.assertEqual(await self.background([big, small]), 2)
            self.assertEqual(self.details[start:], [expected.creator]*6)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        self.assertIsNone((await self.inspect(self.fresh(big))).dev_at)
        creator.public_history(self.client, idle=False)
        self.assertEqual(self.state.short_turns, 0)
        self.assertFalse(self.state.focus)

    async def test_quick_finish_and_public_pause_preempt_a_due_focused_turn(self):
        big = self.fresh(self.seed(1, 260))
        small = self.fresh(self.seed(15, 18))
        await self.inspect(big)
        await self.inspect(small)
        creator.focus_review(self.client, big)
        self.state.short_turns = 2
        self.tick += 62
        self.now += 62
        await self.background([big, small])
        self.assertEqual(self.details[-6:], [small.creator]*6)
        creator.public_history(self.client, idle=False)
        self.assertEqual(await self.background([big]), 0)
        self.assertEqual(self.state.short_turns, 0)
