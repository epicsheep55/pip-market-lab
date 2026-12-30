"""Resume only validated public creator work. No access to live providers."""
import asyncio
from dataclasses import replace
import time
import unittest
from unittest.mock import patch

from agents.proof import dev_complete
from data import creator
from tests import test_creator_rotation as rotation
from tests.test_creator import address, balance, sig


class Resume(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rotation.Rotation.asyncSetUp
    seed = rotation.Rotation.seed
    inspect = rotation.Rotation.inspect
    respond = rotation.Rotation.respond

    async def interrupt(self, c, *, preflight=False):
        first = await self.inspect(c)
        self.assertFalse(dev_complete(first, time.time()))
        state = creator._states[self.client]
        self.assertEqual(self.details.count(c.creator), 6)
        key = (c.mint, c.pair)
        expiry = state.rechecks[key][0]
        creator.claim_rechecks(self.client, [c])
        if preflight:
            state.summaries.pop(("history", c.creator))
        state.calls["rpc"] = [time.monotonic()] * 18
        blocked = await self.inspect(c)
        self.assertIn("cooling down", blocked.dev_status)
        self.assertIsNone(blocked.dev_at)
        self.assertFalse(creator.creator_rechecks(self.client))
        self.assertEqual(self.details.count(c.creator), 6)
        return state, expiry, blocked

    async def continue_one(self, state, c):
        raw = replace(c, creator="")
        self.assertEqual(creator.continue_history(self.client, [raw], []), 1)
        result = await state.jobs[c.creator]
        await asyncio.sleep(0)
        self.assertEqual(result[0], [])
        self.assertFalse(state.jobs)

    async def test_stalled_long_job_keeps_its_original_background_deadline(self):
        c = self.seed(1, 13)
        state, expiry, blocked = await self.interrupt(c)
        key = c.mint, c.pair
        self.assertEqual(state.rechecks[key], (expiry, 7))
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        self.assertEqual(creator.continue_history(self.client, [c], [c]), 0)
        await self.continue_one(state, c)
        self.assertEqual(len(self.details), 6)
        self.assertEqual(state.rechecks[key], (expiry, 7))
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        state.calls["rpc"].clear()
        await self.continue_one(state, c)
        self.assertEqual(len(self.details), 12)
        self.assertEqual(len(state.calls["rpc"]), 6)
        self.assertEqual(creator.creator_rechecks(self.client, foreground=True), (key,))
        self.assertIsNone(blocked.dev_at)
        creator.claim_rechecks(self.client, [c])
        cleared = await self.inspect(c)
        self.assertTrue(dev_complete(cleared, time.time()))
        self.assertEqual(len(self.details), 13)
        self.assertIsNone(blocked.dev_at)

    async def test_expired_preflight_resumes_only_details_then_requires_fresh_page(self):
        c = self.seed(1, 13)
        state, _, blocked = await self.interrupt(c, preflight=True)
        state.calls["rpc"].clear()
        await self.continue_one(state, c)
        self.assertEqual(len(self.lookups), 1)
        self.assertEqual(len(self.details), 12)
        self.pages[c.creator].pop()
        creator.claim_rechecks(self.client, [c])
        refreshed = await self.inspect(c)
        self.assertEqual(len(self.lookups), 2)
        self.assertIn("missing records", refreshed.dev_status)
        self.assertIsNone(refreshed.dev_at)
        self.assertIsNone(blocked.dev_at)

    async def test_one_unexplained_outflow_blocks_recovered_history(self):
        c = self.seed(1, 13)
        _, tx = self.transactions[sig(35)]
        tx["meta"]["preTokenBalances"] = [dict(balance(address(101), 1), owner=c.creator)]
        state, _, _ = await self.interrupt(c)
        state.calls["rpc"].clear()
        await self.continue_one(state, c)
        creator.claim_rechecks(self.client, [c])
        reviewed = await self.inspect(c)
        self.assertIn("outflow", reviewed.dev_status)
        self.assertIsNone(reviewed.dev_at)
        self.assertIsNone(reviewed.dev_dumps)
        self.assertEqual(len(self.details), 13)

    async def test_invalidated_first_page_does_not_waste_the_only_background_turn(self):
        a, b = self.seed(1, 13), self.seed(2, 15)
        await self.inspect(a)
        await self.inspect(b)
        state = creator._states[self.client]
        state.calls["rpc"].clear()
        state.history_seen[a.creator] = time.monotonic() + 300, None
        creator.continue_history(self.client, [a, b], [])
        await asyncio.gather(*state.jobs.values())
        self.assertEqual(self.details.count(a.creator), 6)
        self.assertEqual(self.details.count(b.creator), 12)
        self.assertEqual(len(state.calls["rpc"]), 6)
        self.assertNotIn((a.mint, a.pair), state.backlog)

    async def test_recovery_cannot_escape_deadline_pool_or_custom_endpoint(self):
        c = self.seed(1, 13)
        state, _, _ = await self.interrupt(c)
        state.calls["rpc"].clear()
        self.assertEqual(creator.continue_history(self.client, [replace(c, pair=address(125))], []), 0)
        with patch.object(creator, "getenv", {"CREATOR_RPC_URL": "https://example.test"}.get):
            self.assertEqual(creator.continue_history(self.client, [c], []), 0)
        state.rechecks[c.mint, c.pair] = time.monotonic() - 1, 7
        self.assertEqual(creator.continue_history(self.client, [c], []), 0)
        self.assertFalse(state.backlog)
        self.assertFalse(state.jobs)
        self.assertEqual(len(self.details), 6)

    async def test_no_retry_for_malformed_response_paired_with_provider_limit(self):
        c = self.seed(1, 13)
        await self.inspect(c)
        creator.claim_rechecks(self.client, [c])
        state = creator._states[self.client]

        async def unavailable(client, state, url, owner, key):
            if key[1] % 2:
                return creator._Backoff("provider cooling down")
            return "malformed record"

        with patch.object(creator, "_activity", unavailable):
            refusal = await self.inspect(c)
        self.assertIn("malformed record", refusal.dev_status)
        self.assertIsNone(refusal.dev_at)
        self.assertFalse(state.rechecks)
        self.assertFalse(state.backlog)
        self.assertFalse(state.claimed)

    async def test_expiry_during_reads_stops_following_pairs_and_late_promotion(self):
        c = self.seed(1, 13)
        state, _, _ = await self.interrupt(c)
        state.calls["rpc"].clear()
        self.gate.clear()
        self.started.clear()
        key = c.mint, c.pair
        creator.continue_history(self.client, [c], [])
        task = state.jobs[c.creator]
        await asyncio.wait_for(self.started.wait(), 1)
        state.rechecks[key] = time.monotonic() - 1, 7
        self.gate.set()
        await task
        self.assertLessEqual(len(self.details), 8)
        self.assertFalse(state.rechecks)
        self.assertFalse(state.backlog)

    async def test_append_only_growth_earns_no_extension_until_net_progress(self):
        c = self.seed(1, 13)
        await self.inspect(c)
        state = creator._states[self.client]
        key = c.mint, c.pair
        expiry = state.rechecks[key][0]
        creator.claim_rechecks(self.client, [c])
        # Seven new successful transactions prepend the original 13. The
        # six new finalized details are useful, but eight are still missing.
        self.seed(1, 20)
        state.summaries.pop(("history", c.creator))
        second = await self.inspect(c)
        self.assertIsNone(second.dev_at)
        self.assertIn("12/20", second.dev_status)
        self.assertFalse(creator.creator_rechecks(self.client))
        self.assertEqual(state.rechecks[key][0], expiry)
        # With one spare call the page still owes its original seven reads.
        state.calls["rpc"] = [time.monotonic()] * 13
        await self.continue_one(state, c)
        self.assertEqual(state.rechecks[key][0], expiry)
        self.assertFalse(creator.creator_rechecks(self.client))
        self.assertEqual(len(self.details), 13)
        state.calls["rpc"].clear()
        await self.continue_one(state, c)
        self.assertEqual(len(self.details), 19)
        self.assertEqual(creator.creator_rechecks(self.client, foreground=True), (key,))
        creator.claim_rechecks(self.client, [c])
        checked = await self.inspect(c)
        self.assertTrue(dev_complete(checked, time.time()))
        self.assertEqual(len(self.details), 20)

    async def test_new_page_cannot_drop_old_signature_or_revive_a_job(self):
        c = self.seed(1, 13)
        await self.inspect(c)
        state = creator._states[self.client]
        creator.claim_rechecks(self.client, [c])
        self.seed(1, 20)
        self.pages[c.creator].pop()
        state.summaries.pop(("history", c.creator))
        checked = await self.inspect(c)
        self.assertIn("missing records", checked.dev_status)
        self.assertFalse(state.backlog)
        self.assertFalse(state.claimed)
        self.assertEqual(creator.continue_history(self.client, [c], []), 0)
        self.assertEqual(len(self.details), 6)

    async def test_no_new_details_on_larger_page_cannot_restore_old_work(self):
        c = self.seed(1, 13)
        await self.inspect(c)
        state = creator._states[self.client]
        creator.claim_rechecks(self.client, [c])
        self.seed(1, 20)
        state.summaries.pop(("history", c.creator))
        state.calls["rpc"] = [time.monotonic()] * 17
        checked = await self.inspect(c)
        self.assertIn("6/20", checked.dev_status)
        self.assertEqual(len(self.details), 6)
        self.assertFalse(state.backlog)
        self.assertFalse(state.claimed)
        self.assertFalse(state.rechecks)

    async def test_recovered_job_cannot_claim_details_for_new_owner(self):
        c = self.seed(1, 13)
        await self.inspect(c)
        state = creator._states[self.client]
        creator.claim_rechecks(self.client, [c])
        state.calls["rpc"] = [time.monotonic()] * 18
        other = replace(c, creator=address(55))
        result = await self.inspect(other)
        self.assertIsNone(result.dev_at)
        self.assertFalse(state.claimed)
        self.assertFalse(state.backlog)
        self.assertFalse(state.rechecks)

    async def test_recovered_page_cannot_overrun_success_cap_on_refresh(self):
        c = self.seed(1, 13)
        state, _, _ = await self.interrupt(c)
        state.calls["rpc"].clear()
        await self.continue_one(state, c)
        self.seed(1, 241)
        creator.claim_rechecks(self.client, [c])
        state.summaries.pop(("history", c.creator))
        result = await self.inspect(c)
        self.assertIn("240 successful", result.dev_status)
        self.assertIsNone(result.dev_at)
        self.assertFalse(creator.creator_rechecks(self.client))
        self.assertEqual(len(self.details), 12)

    async def test_repeated_interruptions_cannot_extend_or_duplicate_a_job(self):
        c = self.seed(1, 36)
        state, until, _ = await self.interrupt(c)
        for _ in range(3):
            creator.claim_rechecks(self.client, [c])
            self.assertIsNone((await self.inspect(c)).dev_at)
            self.assertEqual(state.rechecks, {(c.mint, c.pair): (until, 30)})
            self.assertFalse(state.claimed)
            self.assertFalse(creator.creator_rechecks(self.client))
        state.calls["rpc"].clear()
        state.resume["rpc"] = time.monotonic() + 5
        await self.continue_one(state, c)
        self.assertEqual(len(self.details), 6)
        state.resume.clear()
        await self.continue_one(state, c)
        self.assertEqual(len(self.details), 12)
        self.assertEqual(state.rechecks[c.mint, c.pair][1], 24)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        self.assertEqual(len(state.backlog), 1)

    async def test_foreground_work_during_prefetch_keeps_the_four_call_reserve(self):
        c = self.seed(1, 36)
        state, _, _ = await self.interrupt(c)
        state.calls["rpc"] = [time.monotonic()] * 8
        self.gate.clear()
        self.started.clear()
        creator.continue_history(self.client, [c], [])
        task = state.jobs[c.creator]
        await asyncio.wait_for(self.started.wait(), 1)
        # New signature preflights can run while detail reads await a reply.
        for _ in range(3):
            state.take("rpc")
        self.gate.set()
        await task
        self.assertEqual(len(state.calls["rpc"]), 14)
        self.assertEqual(len(self.details), 9)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
