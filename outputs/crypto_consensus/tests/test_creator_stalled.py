"""Public issuer retries use only spare calls and never change a prior ballot."""
import asyncio
from dataclasses import replace
import json
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey

from agents.proof import dev_complete
from data import creator
from tests import test_creator as fixtures
from tests import test_creator_rotation as rotation
from tests.test_creator import address, balance, sig


class InterruptedPages(unittest.IsolatedAsyncioTestCase):
    seed = rotation.Rotation.seed
    inspect = rotation.Rotation.inspect

    async def asyncSetUp(self):
        await rotation.Rotation.asyncSetUp(self)
        self.now, self.tick = time.time(), time.monotonic()
        self.enterContext(patch.object(creator, "time", SimpleNamespace(
            time=lambda: self.now, monotonic=lambda: self.tick)))
        self.timeouts = []
        creator.public_history(self.client, idle=True)
        self.state = creator._states[self.client]

    async def respond(self, request):
        if request.method == "POST":
            self.timeouts.append((json.loads(request.content)["method"],
                                  request.extensions["timeout"]["read"]))
        return await rotation.Rotation.respond(self, request)

    def advance(self, seconds, c):
        self.now += seconds
        self.tick += seconds
        return replace(c, observed_at=self.now, audit_at=self.now)

    async def background(self, candidates, selected=()):
        n = creator.continue_history(self.client, candidates, list(selected))
        await asyncio.gather(*self.state.jobs.values())
        await asyncio.sleep(0)
        return n

    async def stall(self, count):
        c = self.advance(0, self.seed(1, count))
        self.state.calls["rpc"] = [self.tick] * 17
        review = await self.inspect(c)
        self.assertIsNone(review.dev_at)
        self.assertIn(f"0/{count}", review.dev_status)
        self.assertEqual(self.details, [])
        self.assertFalse(creator.creator_rechecks(self.client))
        self.assertTrue(self.state.backlog[c.mint, c.pair].stalled)
        return c

    async def test_first_batch_can_resume_without_a_foreground_slot(self):
        c = await self.stall(12)
        key = c.mint, c.pair
        self.assertEqual(self.lookups, [c.creator])
        self.assertEqual(await self.background([c], [c]), 0)
        self.assertEqual(await self.background([c]), 1)
        self.assertFalse(self.details)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        c = self.advance(61, c)
        self.assertEqual(await self.background([replace(c, creator="")]), 1)
        self.assertEqual(self.details, [c.creator] * 6)
        self.assertEqual(creator.creator_rechecks(self.client, foreground=True), (key,))
        creator.claim_rechecks(self.client, [c])
        review = await self.inspect(c)
        self.assertEqual(len(self.details), 12)
        self.assertTrue(dev_complete(review, self.now), review.dev_status)
        self.assertEqual(self.lookups, [c.creator])

    async def test_final_retry_stalled_at_quota_checks_the_last_outflow(self):
        c = self.advance(0, self.seed(1, 7))
        _, last = self.transactions[sig(33)]
        last["meta"]["preTokenBalances"] = [dict(balance(address(101), 40), owner=c.creator)]
        first = await self.inspect(c)
        self.assertIn("6/7", first.dev_status)
        creator.claim_rechecks(self.client, [c])
        self.state.calls["rpc"] = [self.tick] * 18
        limited = await self.inspect(c)
        self.assertIsNone(limited.dev_at)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        self.assertEqual(await self.background([c]), 1)
        self.assertFalse(creator.creator_rechecks(self.client))
        c = self.advance(61, c)
        self.assertEqual(await self.background([c]), 1)
        self.assertEqual(len(self.details), 7)
        self.assertEqual(creator.creator_rechecks(self.client, foreground=True), ((c.mint, c.pair),))
        creator.claim_rechecks(self.client, [c])
        checked = await self.inspect(c)
        self.assertIn("outflow", checked.dev_status)
        self.assertIsNone(checked.dev_at)
        self.assertIsNone(limited.dev_at)
        self.assertIsNone(first.dev_at)

    async def test_first_stall_does_not_renew_expiry_or_grant_a_slot(self):
        c = await self.stall(2)
        key = c.mint, c.pair
        expiry = self.state.rechecks[key]
        self.assertEqual(expiry, (self.tick + 90, 2))
        c = self.advance(15, c)
        creator.claim_rechecks(self.client, [c])
        await self.inspect(c)
        self.assertEqual(self.state.rechecks[key], expiry)
        self.assertEqual(await self.background([c], [c]), 0)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))
        c = self.advance(76, c)
        self.assertEqual(await self.background([c]), 0)
        self.assertFalse(self.state.rechecks)
        self.assertFalse(self.details)

    async def test_first_stall_rechecks_identity_pause_and_spare_reserve(self):
        c = self.advance(61, await self.stall(41))
        for other in (replace(c, creator=address(50)), replace(c, pair=address(108)),
                      replace(c, source="mock"), replace(c, observed_at=self.now - 125)):
            self.assertEqual(await self.background([other]), 0)
        creator.public_history(self.client, idle=False)
        self.assertEqual(await self.background([c]), 0)
        creator.public_history(self.client, idle=True)
        self.state.calls["rpc"] = [self.tick] * 13
        self.assertEqual(await self.background([c]), 1)
        self.assertEqual(len(self.state.calls["rpc"]), 14)
        self.assertEqual(len(self.details), 1)
        self.assertEqual(self.state.rechecks[c.mint, c.pair][1], 40)
        self.assertFalse(creator.creator_rechecks(self.client, foreground=True))

    async def test_new_work_never_overrides_changed_list_or_missing_transaction(self):
        c = self.advance(61, await self.stall(2))
        self.assertEqual(await self.background([c]), 1)
        self.assertEqual(len(self.details), 2)
        self.pages[c.creator].pop()
        creator.claim_rechecks(self.client, [c])
        review = await self.inspect(self.advance(31, c))
        self.assertIsNone(review.dev_at)
        self.assertIn("missing records", review.dev_status)

    async def test_malformed_detail_suppresses_retry_even_with_a_timeout(self):
        c = self.advance(0, self.seed(1, 2))
        async def broken(client, state, endpoint, owner, key):
            return "malformed" if key[1] == 33 else creator._Backoff("provider cooling down")
        with patch.object(creator, "_activity", broken):
            result = await self.inspect(c)
        self.assertIsNone(result.dev_at)
        self.assertIn("malformed", result.dev_status)
        self.assertFalse(self.state.rechecks)
        self.assertFalse(self.state.backlog)

    async def test_only_public_signature_read_is_extended(self):
        c = self.advance(0, self.seed(1, 2))
        review = await self.inspect(c)
        self.assertTrue(dev_complete(review, self.now), review.dev_status)
        self.assertEqual(self.timeouts, [("getSignaturesForAddress", 12.0),
                                         ("getTransaction", 7.0), ("getTransaction", 7.0)])
        creator.public_history(self.client, idle=False)
        await self.inspect(self.advance(0, self.seed(2, 2)))
        self.assertEqual(self.timeouts[3], ("getSignaturesForAddress", 7.0))
        with patch.object(creator, "getenv", {"CREATOR_RPC_URL": creator._RPC}.get):
            creator.public_history(self.client, idle=True)
            await self.inspect(self.advance(0, self.seed(3, 2)))
            self.assertEqual(self.timeouts[6], ("getSignaturesForAddress", 7.0))

    async def test_http_timeout_keeps_the_validated_signature_page_only(self):
        c = self.advance(0, self.seed(1, 3))
        async def timeout(*args, **kwargs):
            if args[4] == "getTransaction":
                raise httpx.ReadTimeout("sensitive supplier detail")
            return await request(*args, **kwargs)
        request = creator._request
        with patch.object(creator, "_request", timeout):
            first = await self.inspect(c)
        self.assertIsNone(first.dev_at)
        self.assertNotIn("sensitive", first.dev_status)
        self.assertFalse(creator.creator_rechecks(self.client))
        c = self.advance(31, c)
        self.assertEqual(await self.background([c]), 1)
        self.assertEqual(len(self.details), 3)
        self.assertEqual(self.lookups, [c.creator])
        creator.claim_rechecks(self.client, [c])
        self.assertTrue(dev_complete(await self.inspect(c), self.now))
        self.assertIsNone(first.dev_at)


class OffCurveIssuers(unittest.IsolatedAsyncioTestCase):
    handle = fixtures.CreatorTest.handle
    assert_creator_veto = fixtures.CreatorTest.assert_creator_veto

    async def asyncSetUp(self):
        await fixtures.CreatorTest.asyncSetUp(self)
        # A canonical program-owned authority is a possible provider label.
        # It cannot be the external signer on the mint-creation transaction.
        program = Pubkey.from_string("6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P")
        authority, _ = Pubkey.find_program_address(
            [b"pool-authority", bytes(Pubkey.from_string(self.c.mint))], program)
        self.assertFalse(authority.is_on_curve())
        self.c = replace(self.c, creator=str(authority), token_program=fixtures.PROGRAM)
        self.report = fixtures.report(self.c.mint, owner=self.c.creator)
        self.reports[fixtures.OLD] = fixtures.report(fixtures.OLD, owner=self.c.creator)
        creator.public_history(self.client, idle=True)
        self.state = creator._states[self.client]

    async def test_only_the_same_mint_fee_account_gets_a_specific_label(self):
        fees = Pubkey.from_string("pfeeUxB6jkeY1Hxd7CsFCAjcbHA9rWtchMGdZ6VojVZ")
        mint = Pubkey.from_string(self.c.mint)
        sharing = str(Pubkey.find_program_address([b"sharing-config", bytes(mint)], fees)[0])
        token = replace(self.c, creator=sharing, dev_rugs=0, dev_dumps=0, dev_at=time.time())
        payload = fixtures.report(token.mint, owner=sharing)
        result = await creator.observe_launch(self.client, token, payload)
        self.assertEqual(result.dev_status, creator.PUMP_SHARING)
        self.assertFalse(dev_complete(result, time.time()))
        self.assertEqual(creator._signer_problem(replace(token,mint=fixtures.OLD)), creator.OFF_CURVE)
        self.assertFalse(self.logs)
        self.assertFalse(self.state.calls)
        await self.assert_creator_veto(await creator.observe_launch(
            self.client, token, dict(payload, rugged=True)))

    async def test_no_history_reads_or_inherited_zeros_for_off_curve_issuer(self):
        inherited = replace(self.c, dev_at=time.time(), dev_prior_launches=1, dev_rugs=0, dev_dumps=0)
        for _ in range(3):
            result = await creator.observe_launch(self.client, inherited, self.report)
            self.assertIn("off-curve", result.dev_status)
            self.assertEqual((result.dev_at, result.dev_prior_launches,
                              result.dev_rugs, result.dev_dumps), (None, None, None, None))
        self.assertEqual(self.logs, [])
        self.assertFalse(self.state.jobs)
        self.assertFalse(self.state.rechecks)
        self.assertFalse(self.state.calls)

    async def test_rugcheck_flags_and_local_warning_still_veto(self):
        payload = dict(self.report, creatorTokens=[{"mint": fixtures.OLD}])
        self.reports[fixtures.OLD]["rugged"] = True
        warnings = creator.CreatorWarnings()
        result = await creator.observe_launch(self.client, self.c, payload, warnings=warnings)
        self.assertEqual(warnings.rugs, 1)
        await self.assert_creator_veto(result)
        self.assertEqual([req.method for req in self.logs], ["GET"])
        await self.assert_creator_veto(await creator.observe_launch(self.client, self.c, self.report))
        self.assertEqual([req.method for req in self.logs], ["GET"])

    async def test_external_list_keeps_adverse_flags_but_cannot_issue_clearance(self):
        clear_prior = await creator.verify_history(self.client, self.c, [fixtures.OLD], complete=True)
        self.assertIn("off-curve", clear_prior.dev_status)
        self.assertIsNone(clear_prior.dev_at)
        self.state.summaries.clear()
        self.reports[fixtures.OLD]["dumped"] = True
        rejected = await creator.verify_history(self.client, self.c, [fixtures.OLD], complete=True)
        self.assertEqual((rejected.dev_dumps, rejected.dev_at), (1, None))
        self.assertEqual([req.method for req in self.logs], ["GET", "GET"])

    async def test_current_tape_sale_and_rug_are_not_skipped(self):
        warnings = creator.CreatorWarnings()
        result = await creator.observe_launch(self.client, self.c, dict(self.report, rugged=True),
                                              current_sale=True, warnings=warnings)
        self.assertEqual((warnings.sales, warnings.rugs), (1, 1))
        self.assertEqual((result.dev_rugs, result.dev_dumps, result.dev_at), (1, 1, None))
        self.assertFalse(self.logs)

    async def test_invalidated_backlog_cannot_spend_spare_read_capacity(self):
        key = self.c.mint, self.c.pair
        events = tuple((sig(i), i) for i in range(16, 0, -1))
        page = creator._history_keys([fixtures.listing(i) for i in range(16, 0, -1)])
        until = time.monotonic() + 90
        self.state.rechecks[key] = until, len(events)
        self.state.backlog[key] = creator._Backlog(self.c.creator, events, page)
        self.state.history_seen[self.c.creator] = until, page
        self.state.summaries["history", self.c.creator] = until, list(events)
        self.state.focus[key] = until, self.c.creator
        self.assertEqual(creator.continue_history(self.client, [self.c], []), 0)
        creator._defer_stalled(self.state, self.c)
        self.assertFalse(self.state.jobs)
        self.assertFalse(self.state.rechecks)
        self.assertFalse(self.state.backlog)
        self.assertFalse(self.state.focus)
        self.assertFalse(self.logs)

    async def test_untrusted_signer_bit_cannot_prove_off_curve_issuer_signed(self):
        tx = fixtures.event(2, self.c.mint, launch=True)
        tx["transaction"]["message"]["accountKeys"][0]["pubkey"] = self.c.creator
        with self.assertRaises(ValueError):
            creator._parse(tx, sig(2), 2, self.c.creator)
