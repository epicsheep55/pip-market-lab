"""Offline checks for creator history integrity and bounded public retries."""
import asyncio
from dataclasses import replace
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agents.proof import dev_complete
from data import creator
from tests import test_creator_rotation as rotation
from tests.test_creator import OLD, OWNER, address, balance, event, listing, report, sig


class Deadlines:
    """Expose creator deadlines so a mock provider can expire one deterministically."""

    def __init__(self):
        self.timers = []

    def timeout(self, seconds):
        timer = asyncio.timeout(seconds)
        self.timers.append(timer)
        return timer

    def __getattr__(self, name):
        return getattr(asyncio, name)


class WireFormat(unittest.TestCase):
    def test_known_failures_accept_only_their_wire_payloads(self):
        for error in ("AccountNotFound", "BlockhashNotFound", "InsufficientFundsForFee",
                      {"InstructionError": [0, "ComputationalBudgetExceeded"]},
                      {"InstructionError": [255, {"Custom": 2**32 - 1}]},
                      {"InstructionError": [1, {"Custom": 0}]},
                      {"InstructionError": [2, "BorshIoError"]},
                      {"InstructionError": [2, {"BorshIoError": "legacy"}]},
                      {"DuplicateInstruction": 0}, {"InsufficientFundsForRent": {"account_index": 2}},
                      {"ProgramExecutionTemporarilyRestricted": {"account_index": 255}}):
            with self.subTest(error=error):
                rows = [dict(listing(2), err=error), listing(1)]
                self.assertEqual(creator._history(rows), [(sig(1), 1)])

    def test_unknown_malformed_or_untyped_errors_cannot_hide_transactions(self):
        for error in ("None", "Success", "InstructionError", "Custom", "Unknown", False,
                      {"AccountNotFound": 1}, {"Unknown": 2}, {"DuplicateInstruction": 256},
                      {"DuplicateInstruction": True}, {"InsufficientFundsForRent": {"account_index": -1}},
                      {"ProgramExecutionTemporarilyRestricted": {"account_index": 1, "extra": 1}},
                      {"InstructionError": [None]}, {"InstructionError": [0, None]},
                      {"InstructionError": [0, "Success"]}, {"InstructionError": [0, "Custom"]},
                      {"InstructionError": [True, "InvalidArgument"]},
                      {"InstructionError": [256, "InvalidArgument"]},
                      {"InstructionError": [0, {"Custom": True}]},
                      {"InstructionError": [0, {"Custom": 2**32}]},
                      {"InstructionError": [0, {"BorshIoError": False}]}):
            with self.subTest(error=error), self.assertRaises(ValueError):
                creator._history([dict(listing(2), err=error), listing(1)])

    def test_creator_cosigner_needs_a_distinct_signature_and_contiguous_signer_keys(self):
        tx = event(2, OLD, launch=True, after=5)
        keys = tx["transaction"]["message"]["accountKeys"]
        keys.insert(0, {"pubkey": address(18), "signer": True})
        tx["meta"]["postTokenBalances"][0]["accountIndex"] = 3
        signatures = tx["transaction"]["signatures"]
        signatures.append(sig(3))
        valid = creator._parse(tx, sig(2), 2, OWNER)
        self.assertEqual((valid.launches, valid.acquired), ((OLD,), (OLD,)))
        for malformed in (None, "", sig(0), sig(2), "!" * 88):
            signatures[1] = malformed
            with self.subTest(signature=malformed), self.assertRaises(ValueError):
                creator._parse(tx, sig(2), 2, OWNER)
        signatures[1] = sig(3)
        keys[1], keys[2] = keys[2], keys[1]
        with self.assertRaises(ValueError):
            creator._parse(tx, sig(2), 2, OWNER)
        with self.assertRaises(ValueError):
            creator._history([dict(listing(1), signature=sig(0))])

    def test_loaded_accounts_can_only_be_trailing_v0_nonsigners(self):
        tx = event(2, OLD, launch=True, after=5)
        keys = tx["transaction"]["message"]["accountKeys"]
        keys.append({"pubkey": address(0), "signer": False, "source": "lookupTable"})
        tx["version"] = 0
        self.assertEqual(creator._parse(tx, sig(2), 2, OWNER).launches, (OLD,))
        for index in (0, 1):
            keys[index]["source"] = "lookupTable"
            with self.assertRaises(ValueError):
                creator._parse(tx, sig(2), 2, OWNER)
            keys[index]["source"] = "transaction"
        tx["version"] = "legacy"
        with self.assertRaises(ValueError):
            creator._parse(tx, sig(2), 2, OWNER)
        tx["version"] = 1
        tx["transaction"]["message"]["transactionConfig"] = {
            "computeUnitLimit": None, "heapSize": None,
            "loadedAccountsDataSizeLimit": None, "priorityFee": None}
        with self.assertRaises(ValueError):
            creator._parse(tx, sig(2), 2, OWNER)


class Integrity(unittest.IsolatedAsyncioTestCase):
    seed = rotation.Rotation.seed
    respond = rotation.Rotation.respond
    inspect = rotation.Rotation.inspect

    async def asyncSetUp(self):
        await rotation.Rotation.asyncSetUp(self)
        self.now, self.tick = time.time(), time.monotonic()
        self.enterContext(patch.object(creator, "time", SimpleNamespace(
            time=lambda: self.now, monotonic=lambda: self.tick)))
        creator.public_history(self.client, idle=True)
        self.state = creator._states[self.client]

    def fresh(self, c):
        return replace(c, observed_at=self.now, audit_at=self.now)

    async def spare(self, *candidates):
        size = creator.continue_history(self.client, list(candidates), [])
        await asyncio.gather(*self.state.jobs.values())
        await asyncio.sleep(0)
        return size

    async def test_malformed_failure_cannot_move_an_outflow_under_the_600_limit(self):
        c = self.fresh(self.seed(1, 601))
        row = self.pages[c.creator][0]
        _, tx = self.transactions[row["signature"]]
        tx["meta"]["preTokenBalances"] = [dict(balance(c.mint, 5), owner=c.creator)]
        for error in ("None", {"InstructionError": [None]}):
            row["err"] = error
            result = await self.inspect(c)
            self.assertIsNone(result.dev_at)
            self.assertIn("unavailable or truncated", result.dev_status)
            self.assertFalse(self.details)
            self.assertFalse(self.state.backlog)
            self.assertFalse(self.state.rechecks)

    async def test_system_program_is_never_indexed_as_the_issuer(self):
        c = self.fresh(self.seed(1, 2))
        placeholder = replace(c, creator="1" * 32)
        rejected = await self.inspect(placeholder)
        self.assertIsNone(rejected.dev_at)
        creator._index.assert_not_called()
        self.assertFalse(self.lookups)
        self.assertFalse(self.details)
        verified = await self.inspect(c)
        self.assertTrue(dev_complete(verified, self.now), verified.dev_status)
        self.assertEqual(creator._index.call_args.args[:2], (c.creator, c.mint))
        creator._index.reset_mock()
        before = len(self.details), len(self.lookups)
        for rugs in (0, 1):
            inherited = replace(verified, creator=placeholder.creator, dev_rugs=rugs)
            for checked in (await self.inspect(inherited), await creator.verify_history(
                    self.client, inherited, [address(101)], complete=True)):
                self.assertFalse(dev_complete(checked, self.now))
                self.assertEqual((checked.dev_rugs, checked.dev_dumps), (rugs or None, None))
                self.assertIsNone(checked.dev_at)
        creator._index.assert_not_called()
        self.assertEqual((len(self.details), len(self.lookups)), before)

    async def check_growth(self, *, size=241, failed=False, drop_oldest=False):
        c = self.fresh(self.seed(1, size))
        key = c.mint, c.pair
        await self.inspect(c)
        if size > 240:
            self.assertEqual(await self.spare(c), 1)
        expiry, outstanding = self.state.rechecks[key]
        self.assertEqual(outstanding, size - 6)
        self.now += 91
        self.tick += 91
        c = self.fresh(self.seed(1, size + 1))
        if failed:
            self.pages[c.creator][0]["err"] = "AccountNotFound"
        if drop_oldest:
            self.pages[c.creator].pop()
        creator.claim_rechecks(self.client, [c])
        checked = await self.inspect(c)
        self.assertIsNone(checked.dev_at)
        self.assertEqual(len(self.details), 6)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        self.assertFalse(self.state.claimed)
        if drop_oldest:
            self.assertIn("missing records", checked.dev_status)
            self.assertFalse(self.state.rechecks)
            self.assertEqual(await self.spare(c), 0)
            return
        self.assertEqual(self.state.rechecks[key], (expiry, outstanding))
        self.assertTrue(self.state.backlog[key].interrupted)
        self.assertFalse(creator.creator_rechecks(self.client))
        if not failed:
            # One spare read only offsets the new arrival. No extension yet.
            self.state.calls["rpc"] = [self.tick] * 13
            self.assertEqual(await self.spare(c), 1)
            self.assertEqual(self.state.rechecks[key], (expiry, outstanding))
            self.tick += 61
            self.now += 61
        self.assertEqual(await self.spare(self.fresh(c)), 1)
        self.assertEqual(self.state.rechecks[key][1], outstanding - 6)
        self.assertGreater(self.state.rechecks[key][0], expiry)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))

    async def test_long_retry_survives_a_new_finalized_success(self):
        await self.check_growth()

    async def test_transition_from_standard_to_long_is_deferred_with_original_deadline(self):
        await self.check_growth(size=240)

    async def test_long_retry_survives_failed_only_growth(self):
        await self.check_growth(failed=True)

    async def test_long_retry_cannot_revive_a_truncated_page(self):
        await self.check_growth(drop_oldest=True)

    async def test_growth_cannot_take_a_slot_reserved_by_an_outstanding_claim(self):
        ordinary = self.fresh(self.seed(1, 240))
        await self.inspect(ordinary)
        long = self.fresh(self.seed(10, 241))
        pools = [replace(long, pair=address(i)) for i in range(70, 76)]
        for pool in pools:
            await self.inspect(pool)
        self.assertEqual(len(self.state.backlog), 7)
        creator.claim_rechecks(self.client, [pools[0], ordinary])
        self.now += 91
        self.tick += 91
        grown = self.fresh(self.seed(1, 241))
        self.assertIsNone((await self.inspect(grown)).dev_at)
        self.assertNotIn((grown.mint, grown.pair), self.state.backlog)
        self.assertEqual(len(self.state.backlog) + len(self.state.claimed), 6)
        self.assertEqual(len(self.details), 6)

    async def test_ordinary_selection_during_spare_reads_cannot_orphan_a_job(self):
        for i, malformed in ((1, False), (10, True)):
            c = self.fresh(self.seed(i, 241))
            key = c.mint, c.pair
            await self.inspect(c)
            self.gate.clear()
            self.started.clear()
            if malformed:
                first = self.pages[c.creator][0]["signature"]
                self.transactions[first][1]["meta"]["err"] = "AccountNotFound"
            self.assertEqual(creator.continue_history(self.client, [c], []), 1)
            collector = self.state.jobs[c.creator]
            await asyncio.wait_for(self.started.wait(), 1)
            creator.claim_rechecks(self.client, [replace(c, creator="")])
            waiter = asyncio.create_task(creator._step(self.client, self.state, c, discover=True))
            await asyncio.sleep(0)
            waiter.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await waiter
            self.assertFalse(collector.cancelled())
            self.gate.set()
            await collector
            await asyncio.sleep(0)
            self.assertFalse(self.state.prefetching)
            self.assertNotIn(key, self.state.claimed)
            if malformed:
                self.assertNotIn(key, self.state.backlog)
                self.assertNotIn(key, self.state.rechecks)
            else:
                self.assertIn(key, self.state.backlog)
                self.assertEqual(self.state.rechecks[key][1], 235)
            self.now += 61
            self.tick += 61

    async def test_pausing_while_a_pair_is_in_flight_stops_further_spare_reads(self):
        c = self.fresh(self.seed(1, 241))
        await self.inspect(c)
        self.gate.clear()
        self.assertEqual(creator.continue_history(self.client, [c], []), 1)
        task = self.state.jobs[c.creator]
        await asyncio.wait_for(self.started.wait(), 1)
        creator.public_history(self.client, idle=False)
        self.gate.set()
        await task
        self.assertEqual(len(self.details), 2)
        self.assertEqual(creator._progress(self.state, c.creator), (2, 241))
        self.assertEqual(await self.spare(c), 0)
        self.assertFalse(creator._complete_records(self.state, c.creator))
        self.assertEqual(len(self.state.calls["rpc"]), 3)

    def preload(self, c, outstanding):
        key = c.mint, c.pair
        for signature, slot in self.state.backlog[key].events[:-outstanding]:
            owner, tx = self.transactions[signature]
            parsed = creator._parse(tx, signature, slot, owner)
            self.state.evidence[owner, signature, slot] = self.tick + 600, parsed
        self.state.rechecks[key] = self.tick + 600, outstanding

    async def test_pausing_during_final_foreground_reads_prevents_clearance(self):
        c = self.fresh(self.seed(1, 241))
        await self.inspect(c)
        self.preload(c, 6)
        self.assertEqual(await self.spare(c), 0)
        creator.claim_rechecks(self.client, [c])
        self.gate.clear()
        pending = asyncio.create_task(self.inspect(c))
        await asyncio.wait_for(self.started.wait(), 1)
        creator.public_history(self.client, idle=False)
        self.gate.set()
        reviewed = await pending
        self.assertIn("paused", reviewed.dev_status)
        self.assertIsNone(reviewed.dev_at)
        self.assertEqual(len(self.details), 2)
        creator.public_history(self.client, idle=True)
        self.assertTrue(dev_complete(await self.inspect(c), self.now))
        self.assertEqual(len(self.details), 6)

    async def test_nearly_finished_long_page_precedes_a_large_ordinary_backlog(self):
        long = self.fresh(self.seed(1, 241))
        normal = self.fresh(self.seed(10, 240))
        for c in (long, normal):
            await self.inspect(c)
        key = long.mint, long.pair
        self.preload(long, 7)
        creator.focus_review(self.client, normal)
        self.assertEqual(await self.spare(normal, long), 2)
        self.assertEqual(self.details, [normal.creator] * 6 + [long.creator] * 6)
        self.assertEqual(self.state.rechecks[key][1], 1)
        self.assertEqual(creator.creator_rechecks(self.client, foreground=True), (key,))
        self.assertEqual(len(self.state.calls["rpc"]), 14)

    async def test_equal_remaining_work_favors_the_earlier_deadline(self):
        long = self.fresh(self.seed(1, 241))
        normal = self.fresh(self.seed(10, 13))
        await self.inspect(long)
        self.preload(long, 7)
        self.now += 61
        self.tick += 61
        await self.inspect(self.fresh(normal))
        self.assertEqual(await self.spare(self.fresh(normal), self.fresh(long)), 2)
        self.assertEqual(self.details[-6:], [long.creator] * 6)

    async def test_sibling_timeout_preserves_only_completed_adverse_evidence(self):
        c = self.fresh(self.seed(1, 2))
        mints = address(101), address(102), address(103)
        deadlines = Deadlines()

        async def stall(*args):
            self.tick += 2
            deadlines.timers[-1].reschedule(asyncio.get_running_loop().time())
            await asyncio.Future()

        for flagged in (True, False):
            for mint, value in zip(mints, (creator._Prior(flagged, False), creator._Prior(False, flagged))):
                self.state.summaries["rug", c.creator, mint] = self.tick + 1, value
            with patch.object(creator, "_request", stall), patch.object(
                    creator, "asyncio", deadlines):
                result = await creator.verify_history(self.client, c, list(mints), complete=True)
            self.assertTrue(deadlines.timers[-1].expired())
            self.assertIsNone(result.dev_at)
            expected = 1 if flagged else None
            self.assertEqual((result.dev_rugs, result.dev_dumps), (expected, expected))
            self.assertFalse(self.details)
            self.assertFalse(self.state.rechecks)
            self.assertTrue(all(self.state.cached(("rug", c.creator, m)) is None for m in mints))

    async def test_outer_deadline_merges_replaced_warnings_once_per_mint(self):
        c = self.fresh(self.seed(1, 2))
        mints = address(101), address(102), address(103)
        self.state.summaries["rug", c.creator, mints[0]] = self.tick + 60, creator._Prior(False, False)
        key = "rug", c.creator, mints[1]
        self.state.summaries[key] = self.tick + 1, creator._Prior(True, False)
        deadlines = Deadlines()
        warnings = creator.CreatorWarnings()
        outer = None

        async def signed_records(*args):
            nonlocal outer
            outer = deadlines.timers[-1]
            return [creator._Activity(i, (m,), (m,), ()) for i, m in enumerate((*mints, c.mint), 1)], ""

        async def stall(*args):
            self.assertEqual(warnings.rugs, 1)
            self.tick += 2
            self.state.summaries[key] = self.tick + 60, creator._Prior(False, True)
            outer.reschedule(asyncio.get_running_loop().time())
            await asyncio.Future()

        with patch.object(creator, "_request", stall), patch.object(
                creator, "asyncio", deadlines), patch.object(creator, "_step", signed_records):
            result = await creator._review(self.client, c, [mints[0]], True,
                                           local_leads=True, warnings=warnings)
        self.assertTrue(outer.expired())
        self.assertEqual((result.dev_rugs, result.dev_dumps, result.dev_at), (1, 1, None))
        self.assertEqual((warnings.rugs, warnings.sales), (1, 1))
        self.assertFalse(self.state.rechecks)

    async def test_normal_completion_merges_an_overlapping_sale_with_an_earlier_rug(self):
        c = self.fresh(self.seed(1, 2))
        first, second = address(101), address(102)
        key = "rug", c.creator, first
        self.state.summaries[key] = self.tick + 1, creator._Prior(True, False)

        async def completed(*args):
            self.tick += 2
            self.state.summaries[key] = self.tick + 60, creator._Prior(False, True)
            return report(second, owner=c.creator), self.now

        with patch.object(creator, "_request", completed):
            result = await creator.verify_history(self.client, c, [first, second], complete=True)
        self.assertEqual((result.dev_rugs, result.dev_dumps, result.dev_at), (1, 1, None))
        self.assertFalse(self.lookups)
        self.assertFalse(self.details)
