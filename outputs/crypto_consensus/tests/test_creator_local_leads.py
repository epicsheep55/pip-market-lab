"""Offline checks for a partially populated launch index and signed history."""
from dataclasses import replace
import time
import unittest

import httpx

from agents.proof import dev_complete
from data import creator
from tests import test_creator as fixtures
from tests.test_creator import NEW, OLD, OTHER, address, event, listing, market, report, sig


class LocalLeads(unittest.IsolatedAsyncioTestCase):
    handle = fixtures.CreatorTest.handle
    assert_creator_veto = fixtures.CreatorTest.assert_creator_veto

    async def asyncSetUp(self):
        await fixtures.CreatorTest.asyncSetUp(self)
        # Only OLD has previously appeared in this scanner. The independently
        # finalized creator history also contains OTHER before today's mint.
        await creator.observe_launch(
            self.client, replace(self.c, mint=OLD, contract_safe=None), report(OLD))
        self.assertEqual(self.logs, [])
        self.reports[OTHER] = report(OTHER)
        self.events[sig(2)] = event(2, OTHER, launch=True, after=3)
        self.events[sig(3)] = event(3, NEW, launch=True)
        self.signatures.insert(0, listing(3))
        self.markets.append(dict(market(OTHER), pairAddress=address(12)))

    async def screen(self, **fields):
        return await creator.observe_launch(self.client, self.c, dict(report(NEW), **fields))

    def prior_reports(self):
        return [r.url.path.split("/")[-2] for r in self.logs if r.url.host == "api.rugcheck.xyz"]

    async def test_partial_index_and_null_vendor_list_need_both_prior_launches(self):
        result = await self.screen(creatorTokens=None)
        self.assertTrue(dev_complete(result, time.time()), result.dev_status)
        self.assertEqual((result.dev_rugs, result.dev_dumps, result.dev_prior_launches), (0, 0, 2))
        self.assertCountEqual(self.prior_reports(), [OLD, OTHER])
        self.assertEqual(sum(r.method == "POST" for r in self.logs), 4)
        self.assertEqual(self.logs[-1].url.path, "/tokens/v1/solana/" + ",".join(sorted([OLD, OTHER])))

    async def test_a_missed_launch_with_a_rug_preserves_the_veto(self):
        self.reports[OTHER] = report(OTHER, flagged=True)
        await self.assert_creator_veto(await self.screen())
        self.assertCountEqual(self.prior_reports(), [OLD, OTHER])
        self.assertFalse(any(r.url.host == "api.dexscreener.com" for r in self.logs))

    async def test_current_outflow_does_not_mask_a_missed_prior_warning(self):
        self.signatures.insert(0, listing(4))
        self.events[sig(4)] = event(4, NEW, before=10, after=1)
        self.reports[OTHER] = dict(report(OTHER), dumped=True)
        self.assertIsNone((await self.screen()).dev_at)
        result = await self.screen()
        self.assertEqual((result.dev_dumps, result.dev_at), (1, None))

    async def test_explicit_vendor_list_mismatch_cannot_be_called_complete(self):
        for supplied in ([], [{"mint": OLD}], [{"mint": OLD}, {"mint": NEW}]):
            result = await self.screen(creatorTokens=supplied)
            self.assertIsNone(result.dev_at)
            self.assertIn("do not match", result.dev_status)
        direct = await creator.verify_history(self.client, self.c, [OLD], complete=True)
        self.assertIsNone(direct.dev_at)
        self.assertIn("do not match", direct.dev_status)

    async def test_signed_history_cannot_replace_a_missing_local_mint(self):
        self.events[sig(1)] = event(1, NEW)
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertIn("do not match", result.dev_status)

    async def test_incomplete_history_cannot_infer_additional_mints(self):
        self.events.pop(sig(1))
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertEqual(self.prior_reports(), [OLD])
        self.assertIn("2/3", result.dev_status)

    async def test_missing_prior_report_or_inactive_market_blocks_clearance(self):
        self.markets.pop()
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertIn("1/2 prior markets", result.dev_status)
        await creator.close_creator_reads(self.client)
        self.reports.pop(OTHER)
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertIn("1/2 prior RugCheck reports", result.dev_status)

    async def test_unexplained_outflow_on_a_discovered_mint_still_blocks(self):
        self.signatures.insert(0, listing(4))
        self.events[sig(4)] = event(4, OTHER, before=3, after=2)
        first = await self.screen()
        self.assertIsNone(first.dev_at)
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertIn("outflow", result.dev_status)

    async def test_supplement_never_exceeds_three_reports_or_clears_four_mints(self):
        prior = [OLD, OTHER, address(20), address(21)]
        self.reports = {m: report(m) for m in prior}
        self.events = {sig(i): event(i, m, launch=True, after=20)
                       for i, m in enumerate([*prior, NEW], 1)}
        self.signatures = [listing(i) for i in range(5, 0, -1)]
        first = await self.screen()
        self.assertIsNone(first.dev_at)
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertIn("more than 3", result.dev_status)
        self.assertEqual(len(self.prior_reports()), 3)
        self.assertIn(OLD, self.prior_reports())

    async def test_a_later_launch_is_never_a_prior_or_an_ignored_mismatch(self):
        self.events[sig(2)] = event(2, NEW, launch=True)
        self.events[sig(3)] = event(3, OTHER, launch=True, after=3)
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertIn("do not match", result.dev_status)
        self.assertEqual(self.prior_reports(), [OLD])

    async def test_no_additional_report_beyond_the_shared_limit(self):
        state = creator._states.setdefault(self.client, creator._State())
        state.calls["rug"] = [time.monotonic()] * 8
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertIn("report interrupted", result.dev_status)
        self.assertEqual(len(state.calls["rug"]), 9)
        self.assertEqual(self.prior_reports(), [OLD])
        self.assertEqual(creator.creator_rechecks(self.client), ((NEW, self.c.pair),))

    async def test_changed_finalized_page_during_added_report_never_clears(self):
        async def interleaved(request):
            if request.url.host == "api.rugcheck.xyz" and OTHER in request.url.path:
                state = creator._states[client]
                state.summaries.pop(("history", self.c.creator))
            return self.handle(request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(interleaved)) as client:
            result = await creator.observe_launch(client, self.c, report(NEW))
        self.assertIsNone(result.dev_at)
        self.assertIn("fresh review needed", result.dev_status)

    async def test_missing_creator_or_detached_prior_cannot_clear(self):
        self.reports[OTHER] = report(OTHER, owner=address(31))
        result = await self.screen()
        self.assertIsNone(result.dev_at)
        self.assertIn("prior mint or creator not verified", result.dev_status)
        self.assertFalse(any(r.url.host == "api.dexscreener.com" for r in self.logs))
