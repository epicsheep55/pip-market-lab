"""Offline creator-job deadlines, rotation, and fresh-quote selection."""
import asyncio
import json
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from solders.keypair import Keypair

from agents.proof import dev_complete
from core.models import Candidate, MAX_AGE
from data import creator
from data.feeds import MarketFeeds, _shortlist
from tests.test_creator import address, balance, event, listing, market, report, sig


def candidate(i, **changes):
    now = time.time()
    # Only creator fixtures assert an external signer. Arbitrary repeated
    # bytes can represent off-curve addresses and cannot model that claim.
    owner = str(Keypair.from_seed(bytes([10 + i]) * 32).pubkey())
    c = Candidate(address(30 + i), "TEST", .001, now, creator=owner,
                  pair=address(60 + i), audit_at=now, contract_safe=True,
                  mint_disabled=True, freeze_disabled=True, liquidity_usd=30000,
                  volume_5m=20000 - i*1000, age_minutes=60-i)
    return replace(c, **changes)


class Rotation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(creator, "_index", return_value=[]))
        self.enterContext(patch.object(creator, "getenv", new={}.get))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.MockTransport(self.respond)))
        self.addAsyncCleanup(creator.close_creator_reads, self.client)
        self.gate = asyncio.Event()
        self.gate.set()
        self.started = asyncio.Event()
        self.hold_signatures = False
        self.pages = {}
        self.issuers = {}
        self.transactions = {}
        self.lookups = []
        self.details = []
        self.active = {}
        self.requests = self.peak = self.signatures = self.peak_signatures = 0
        self.simultaneous_issuers = 0

    def seed(self, i, count, *, successes=None):
        c = candidate(i)
        prior = address(100+i)
        self.issuers[prior] = c.creator
        if successes is None:
            valid = set(range(1, count+1))
        else:
            # Keep the two signed launches at the oldest end and interleave
            # failed rows throughout the remaining finalized history.
            self.assertTrue(2 <= successes <= count)
            valid = {1, 2}
            valid.update(2 + j*(count-2)//(successes-2) for j in range(1, successes-1))
            self.assertEqual(len(valid), successes)
        self.pages[c.creator] = [
            dict(listing(i*32+j), err=None if j in valid else "AccountNotFound")
            for j in range(count, 0, -1)]
        for j in valid:
            num = i*32 + j
            row = event(num, prior if j == 1 else c.mint, launch=j <= 2, after=20 if j <= 2 else 0)
            row["transaction"]["message"]["accountKeys"][0]["pubkey"] = c.creator
            for held in row["meta"]["postTokenBalances"]:
                held["owner"] = c.creator
            self.transactions[sig(num)] = c.creator, row
        return c

    async def respond(self, request):
        if request.method == "GET":
            if request.url.host == "api.rugcheck.xyz":
                mint = request.url.path.split("/")[-2]
                return httpx.Response(200, json=report(mint, owner=self.issuers[mint]))
            self.assertEqual(request.url.host, "api.dexscreener.com")
            return httpx.Response(200, json=[market(request.url.path.split("/")[-1])])
        self.assertEqual(request.url.host, "api.mainnet-beta.solana.com")
        doc = json.loads(request.content)
        key = doc["params"][0]
        self.requests += 1
        self.peak = max(self.peak, self.requests)
        try:
            if doc["method"] == "getSignaturesForAddress":
                params = doc["params"][1].copy()
                cursor = params.pop("before", None)
                self.assertEqual(params, {"commitment": "finalized", "limit": 1000})
                self.lookups.append(key)
                self.signatures += 1
                self.peak_signatures = max(self.peak_signatures, self.signatures)
                try:
                    if self.hold_signatures:
                        await self.gate.wait()
                    rows = self.pages[key]
                    start = 0 if cursor is None else next(
                        n + 1 for n, row in enumerate(rows) if row["signature"] == cursor)
                    result = rows[start:start + 1000]
                finally:
                    self.signatures -= 1
            else:
                self.assertEqual(doc["method"], "getTransaction")
                owner, result = self.transactions[key]
                self.details.append(owner)
                self.active[owner] = self.active.get(owner, 0) + 1
                self.simultaneous_issuers = max(self.simultaneous_issuers,
                                                sum(n > 0 for n in self.active.values()))
                try:
                    self.started.set()
                    await self.gate.wait()
                    await asyncio.sleep(0)
                finally:
                    self.active[owner] -= 1
        finally:
            self.requests -= 1
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": doc["id"], "result": result})

    async def inspect(self, c):
        payload = dict(report(c.mint, owner=c.creator), creatorTokens=None)
        return await creator.observe_launch(self.client, c, payload)

    async def test_slow_issuer_retains_second_check_and_fast_truncation(self):
        first, full, last = self.seed(1, 5), self.seed(3, 1000, successes=2), self.seed(2, 2)
        self.gate.clear()
        with patch.object(creator, "_WAIT", .25):
            work = asyncio.create_task(self.inspect(first))
            await asyncio.wait_for(self.started.wait(), 1)
            a, b, c = await asyncio.gather(work, self.inspect(full), self.inspect(last))
        self.assertIn("pending", a.dev_status)
        self.assertIn("999 signatures", b.dev_status)
        self.assertIn("pending", c.dev_status)
        self.assertFalse(any(x.dev_at for x in (a, b, c)))
        self.gate.set()
        state = creator._states[self.client]
        await asyncio.wait_for(asyncio.gather(*state.jobs.values()), 2)
        await asyncio.sleep(0)
        self.assertEqual(self.details.count(first.creator), 5)
        self.assertEqual(self.details.count(last.creator), 2)
        self.assertNotIn(full.creator, self.details)
        self.assertEqual(self.simultaneous_issuers, 1)
        self.assertLessEqual(self.peak, 3)
        self.assertEqual(creator.creator_rechecks(self.client),
                         ((first.mint, first.pair), (last.mint, last.pair)))
        self.assertFalse(dev_complete(c, time.time()))
        blocked = await self.inspect(replace(last, freeze_disabled=False))
        self.assertFalse(dev_complete(blocked, time.time()))
        fresh = await self.inspect(replace(last, audit_at=time.time(), observed_at=time.time()))
        self.assertTrue(dev_complete(fresh, time.time()))
        self.assertFalse(dev_complete(c, time.time()))
        self.assertEqual(self.lookups.count(last.creator), 1)

    async def test_signature_preflight_limits_and_shutdown(self):
        candidates = [self.seed(i, 2) for i in range(7)]
        self.gate.clear()
        self.hold_signatures = True
        with patch.object(creator, "_WAIT", .25):
            results = await asyncio.gather(*[self.inspect(c) for c in candidates])
        state = creator._states[self.client]
        pending = list(state.jobs.values())
        self.assertEqual(len(pending), 6)
        self.assertEqual(self.peak_signatures, 2)
        self.assertEqual(sum("queue full" in c.dev_status for c in results), 1)
        await creator.close_creator_reads(self.client)
        self.assertTrue(all(task.cancelled() for task in pending))
        self.assertEqual(self.requests, 0)
        self.assertNotIn(self.client, creator._states)
        self.assertEqual(creator.creator_rechecks(self.client), ())

    async def test_short_or_truncated_pages_use_no_transaction_reads(self):
        one, same_slot, full = self.seed(0, 1), self.seed(1, 2), self.seed(2, 1000, successes=2)
        self.pages[same_slot.creator][0]["slot"] = self.pages[same_slot.creator][1]["slot"]
        a, b, c = await asyncio.gather(*(self.inspect(x) for x in (one, same_slot, full)))
        for result in (a, b):
            self.assertIn("fewer than two", result.dev_status)
            self.assertIsNone(result.dev_prior_launches)
        self.assertIn("999 signatures", c.dev_status)
        self.assertIsNone((await self.inspect(full)).dev_at)
        state = creator._states[self.client]
        self.assertGreater(state.summaries[("history", full.creator)][0], time.monotonic() + 890)
        self.assertFalse(self.details)
        self.assertEqual(len(self.lookups), 3)
        self.assertFalse(creator.creator_rechecks(self.client))

    async def test_simultaneous_candidates_share_existing_call_limits(self):
        results = await asyncio.gather(*(self.inspect(self.seed(i, 6)) for i in range(3)))
        self.assertEqual(len(self.details) + len(self.lookups), 18)
        self.assertTrue(any(c.dev_at is None for c in results))
        self.assertEqual(creator.creator_rechecks(self.client),
                         tuple((c.mint, c.pair) for c in results if c.dev_at is None))
        self.assertLessEqual(self.peak, 3)
        self.assertEqual(self.simultaneous_issuers, 1)

    async def test_incremental_rechecks_are_limited_and_cannot_reuse_a_stale_list(self):
        c = self.seed(1, 13)
        first = await self.inspect(c)
        self.assertIn("6/13", first.dev_status)
        self.assertEqual(creator.creator_rechecks(self.client), ((c.mint, c.pair),))
        creator.claim_rechecks(self.client, [c])
        second = await self.inspect(c)
        self.assertIn("12/13", second.dev_status)
        self.assertEqual(creator.creator_rechecks(self.client), ((c.mint, c.pair),))
        state = creator._states[self.client]
        creator.claim_rechecks(self.client, [c])
        self.assertGreater(state.retried[(c.mint, c.pair)][0], time.monotonic() + 290)
        self.seed(1, 1000, successes=2)
        state.summaries[("history", c.creator)] = 0, self.pages[c.creator]
        third = await self.inspect(c)
        self.assertIn("999 signatures", third.dev_status)
        self.assertIsNone(third.dev_at)
        self.assertEqual(len(self.details), 12)

    async def walk_history(self, c, count, *, supplied=False):
        # Realistic 65-second scan cadence. Change the creator clock only, so
        # asyncio still enforces its actual deadlines. Let the RPC budget and
        # list caches expire naturally, with a fresh market report each time.
        start, tick = time.time(), time.monotonic()
        step = 3 if supplied else 6
        for index, seen in enumerate(range(0, count, step)):
            now = start + 65 * index
            clock = SimpleNamespace(time=lambda: now, monotonic=lambda: tick + 65 * index)
            with patch.object(creator, "time", clock):
                c = replace(c, audit_at=now, observed_at=now)
                if index:
                    self.assertEqual(creator.creator_rechecks(self.client), ((c.mint, c.pair),))
                    creator.claim_rechecks(self.client, [c])
                if supplied:
                    data = dict(report(c.mint, owner=c.creator), creatorTokens=[{"mint": address(101)}])
                    result = await creator.observe_launch(self.client, c, data)
                else:
                    result = await self.inspect(c)
                self.assertEqual(len(self.details), min(seen + step, count))
                state = creator._states[self.client]
                self.assertLessEqual(len(state.calls["rpc"]), 18)
                if seen + step < count:
                    self.assertIsNone(result.dev_at)
                    self.assertIsNone(result.dev_dumps)
                    self.assertIsNone(result.dev_rugs)
                    self.assertFalse(dev_complete(result, now))
        self.assertFalse(creator.creator_rechecks(self.client))
        return result, now

    async def test_64_successes_need_every_record_and_refresh_signature_page(self):
        c = self.seed(1, 64)
        result, now = await self.walk_history(c, 64)
        self.assertTrue(dev_complete(result, now))
        self.assertEqual((result.dev_prior_launches, result.dev_rugs, result.dev_dumps), (1, 0, 0))
        self.assertEqual(len(self.lookups), 6)
        self.assertIn("64 finalized", result.dev_status)

    async def test_long_review_continues_without_reserving_the_same_screen_slot(self):
        c = self.seed(1, 20)
        head, tick = time.time(), time.monotonic()
        first = await self.inspect(c)
        key = (c.mint,c.pair)
        self.assertIsNone(first.dev_at)
        self.assertEqual(len(self.details),6)
        state = creator._states[self.client]
        self.assertFalse(creator.creator_rechecks(self.client,foreground=True))
        for i in (1, 2):
            now = head + 65*i
            clock = SimpleNamespace(time=lambda: now, monotonic=lambda: tick + 65*i)
            with patch.object(creator, "time", clock):
                # Discovery quotes contain no issuer. Match the actual mint and pool.
                raw = replace(c, creator="", observed_at=now)
                self.assertEqual(creator.continue_history(self.client,[raw],[]),1)
                task = state.jobs[c.creator]
                self.assertEqual((await task)[0],[])
                await asyncio.sleep(0)
                self.assertEqual(len(self.details), 6*(i+1))
                self.assertLessEqual(len(state.calls["rpc"]), 14)
                self.assertIsNone(first.dev_at)
        self.assertEqual(creator.creator_rechecks(self.client,foreground=True),(key,))
        self.assertEqual(len(self.lookups),1)
        # Only a fresh inspection may use those immutable transaction details.
        with patch.object(creator,"time",SimpleNamespace(time=lambda: head+195,monotonic=lambda: tick+195)):
            c = replace(c, observed_at=head+195, audit_at=head+195)
            creator.claim_rechecks(self.client, [c])
            result = await self.inspect(c)
            self.assertEqual(len(self.lookups),2)
            self.assertEqual(len(self.details),20)
            self.assertTrue(dev_complete(result,head+195))
            self.assertFalse(state.backlog)

    async def test_background_reads_obey_quota_identity_cooldown_and_custom_rpc(self):
        c = self.seed(1, 40)
        await self.inspect(c)
        state = creator._states[self.client]
        for other in [replace(c,pair=address(92)),replace(c,source="mock"),
                      replace(c,observed_at=time.time()-121),replace(c,mint=address(93))]:
            self.assertEqual(creator.continue_history(self.client,[other],[]),0)
        self.assertEqual(creator.continue_history(self.client,[c],[c]),0)
        with patch.object(creator,"getenv",{"CREATOR_RPC_URL":"https://example.test/"}.get):
            self.assertEqual(creator.continue_history(self.client,[c],[]),0)
        self.assertFalse(state.jobs)
        for freeze in ("busy", "cooldown"):
            state.calls["rpc"] = [time.monotonic()] * (14 if freeze=="busy" else 1)
            state.resume["rpc"] = time.monotonic() + (60 if freeze=="cooldown" else -1)
            creator.continue_history(self.client,[c],[])
            await state.jobs[c.creator]
            await asyncio.sleep(0)
            self.assertEqual(len(self.details),6)
        state.resume.clear()
        state.calls["rpc"] = [time.monotonic()] * 13
        creator.continue_history(self.client,[c],[])
        await state.jobs[c.creator]
        self.assertEqual(len(self.details),7)
        self.assertEqual(len(state.calls["rpc"]),14)

    async def test_prefetched_rows_never_approve_after_changed_finalized_signature_list(self):
        c = self.seed(1, 16)
        await self.inspect(c)
        state = creator._states[self.client]
        creator.continue_history(self.client,[c],[])
        task = state.jobs[c.creator]
        await task
        await asyncio.sleep(0)
        self.assertEqual(len(self.details),12)
        state.summaries.clear()
        self.pages[c.creator].pop()
        creator.claim_rechecks(self.client,[c])
        result=await self.inspect(c)
        self.assertIsNone(result.dev_at)
        self.assertIn("missing records",result.dev_status)

    async def test_preload_can_be_cancelled_and_never_returns_live_evidence(self):
        c = self.seed(1, 20)
        await self.inspect(c)
        self.started.clear()
        self.gate.clear()
        state = creator._states[self.client]
        creator.continue_history(self.client,[c],[])
        task = state.jobs[c.creator]
        await asyncio.wait_for(self.started.wait(),1)
        await creator.close_creator_reads(self.client)
        self.assertTrue(task.cancelled())
        self.assertFalse(creator.creator_rechecks(self.client))
        self.assertFalse(state.jobs)

    async def test_long_history_completes_in_bounded_scans_with_fresh_lists(self):
        c = self.seed(1, 645, successes=182)
        result, now = await self.walk_history(c, 182)
        self.assertTrue(dev_complete(result, now))
        self.assertEqual((result.dev_prior_launches, result.dev_rugs, result.dev_dumps), (1, 0, 0))
        self.assertIn("182 finalized", result.dev_status)
        # 31 discovery scans, one signature call every second scan, and
        # exactly one detail read for every successful transaction.
        self.assertEqual((len(self.lookups), len(self.details)), (16, 182))

    async def test_old_outflow_blocks_long_history_after_an_hour_of_bounded_work(self):
        c = self.seed(1, 645, successes=182)
        good = [r for r in self.pages[c.creator] if r["err"] is None]
        _, old = self.transactions[good[-3]["signature"]]
        old["meta"]["preTokenBalances"] = [dict(balance(address(101), 20), owner=c.creator)]
        result, now = await self.walk_history(c, 182, supplied=True)
        self.assertFalse(dev_complete(result, now))
        self.assertIsNone(result.dev_dumps)
        self.assertIn("unexplained creator token outflow", result.dev_status)
        self.assertEqual((len(self.lookups), len(self.details)), (31, 182))

    async def test_full_success_budget_is_usable_in_a_short_page(self):
        c = self.seed(1, 999, successes=240)
        result, now = await self.walk_history(c, 240, supplied=True)
        self.assertTrue(dev_complete(result, now))
        self.assertEqual((len(self.lookups), len(self.details)), (40, 240))

    async def test_one_too_many_successes_cannot_be_sampled_or_repolled(self):
        c = self.seed(1, 645, successes=241)
        for _ in range(2):
            result = await self.inspect(c)
            self.assertIn("240 successful transactions", result.dev_status)
            self.assertIsNone(result.dev_at)
        self.assertEqual(len(self.lookups), 1)
        self.assertFalse(self.details)
        self.assertFalse(creator.creator_rechecks(self.client))

    async def test_refresh_accepts_new_head_but_cannot_lose_or_reclassify_failed_row(self):
        c = self.seed(1, 645, successes=182)
        rows = self.pages[c.creator]
        first = await self.inspect(c)
        self.assertIn("6/182", first.dev_status)
        creator.claim_rechecks(self.client, [c])
        state = creator._states[self.client]
        state.summaries.clear()
        # Legitimate new rows do not invalidate earlier immutable progress.
        rows.insert(0, dict(listing(700), err={"InstructionError": [0, {"Custom": 42}]}))
        second = await self.inspect(c)
        self.assertIn("12/182", second.dev_status)
        creator.claim_rechecks(self.client, [c])
        index = next(i for i in range(600, 645) if rows[i]["err"] is not None)
        failed = rows.pop(index)
        for replacement in ([], [dict(failed, err=None)]):
            self.pages[c.creator] = rows[:index] + replacement + rows[index:]
            state.summaries.clear()
            blocked = await self.inspect(c)
            self.assertIn("history changed or is missing records", blocked.dev_status)
            self.assertIsNone(blocked.dev_at)
        self.assertEqual(len(self.details), 12)
        self.assertFalse(creator.creator_rechecks(self.client))

    async def test_bad_failed_record_near_end_prevents_any_transaction_reads(self):
        c = self.seed(1, 645, successes=182)
        rows = self.pages[c.creator]
        index = next(i for i in range(600, 645) if rows[i]["err"] is not None)
        good = rows[index]
        for change in (dict(err=" "), dict(err={"InstructionError": None}),
                       dict(err={"InstructionError": []}), dict(confirmationStatus="confirmed"),
                       dict(signature=rows[0]["signature"]), dict(slot=2**64)):
            with self.subTest(fields=list(change)):
                rows[index] = dict(good, **change)
                result = await self.inspect(c)
                self.assertIn("unavailable or truncated", result.dev_status)
                self.assertIsNone(result.dev_at)
                self.assertFalse(self.details)
        self.assertFalse(creator.creator_rechecks(self.client))

    async def test_current_outflow_preserves_full_discovery_without_a_dump_claim(self):
        c = self.seed(1, 645, successes=182)
        good = [r for r in self.pages[c.creator] if r["err"] is None]
        _, row = self.transactions[good[6]["signature"]]
        row["meta"]["preTokenBalances"] = [dict(balance(c.mint, 20), owner=c.creator)]
        result, now = await self.walk_history(c, 182)
        self.assertFalse(dev_complete(result, now))
        self.assertIsNone(result.dev_dumps)
        self.assertIsNone(result.dev_rugs)
        self.assertIn("unexplained creator token outflow", result.dev_status)
        self.assertEqual(len(self.details), 182)

    async def test_five_later_signed_launches_preserve_full_discovery(self):
        c = self.seed(1, 645, successes=182)
        good = [r for r in self.pages[c.creator] if r["err"] is None]
        for index, entry in enumerate(good[:5]):
            row = event(entry["slot"], address(120 + index), launch=True)
            row["transaction"]["message"]["accountKeys"][0]["pubkey"] = c.creator
            self.transactions[entry["signature"]] = c.creator, row
        result, now = await self.walk_history(c, 182)
        self.assertFalse(dev_complete(result, now))
        self.assertIn("signed mint creations do not match the exact launch list", result.dev_status)
        self.assertIsNone(result.dev_dumps)
        self.assertIsNone(result.dev_rugs)
        self.assertEqual(len(self.details), 182)

    async def test_known_prior_does_not_skip_outflow_beyond_first_32_records(self):
        c = self.seed(1, 36)
        # Record 34 in newest-first order, before both launch records are read.
        _, old = self.transactions[sig(35)]
        old["meta"]["preTokenBalances"] = [dict(balance(address(101), 20), owner=c.creator)]
        result, now = await self.walk_history(c, 36, supplied=True)
        self.assertFalse(dev_complete(result, now))
        self.assertIsNone(result.dev_dumps)
        self.assertIn("unexplained creator token outflow", result.dev_status)

    async def test_retry_with_no_progress_cannot_keep_the_reserved_slot(self):
        c = self.seed(1, 13)
        await self.inspect(c)
        creator.claim_rechecks(self.client, [c])
        state = creator._states[self.client]
        state.calls["rpc"] = [time.monotonic()] * 18
        result = await self.inspect(c)
        self.assertIn("cooling down", result.dev_status)
        self.assertIsNone(result.dev_at)
        self.assertEqual(len(self.details), 6)
        self.assertEqual(creator.creator_rechecks(self.client), ())

    async def test_interrupted_batch_keeps_only_completed_work_for_another_scan(self):
        c = self.seed(1, 5)
        state = creator._states.setdefault(self.client, creator._State())
        read = creator._activity
        waiting = asyncio.Event()

        async def interrupt(client, state, endpoint, owner, key):
            if key[1] <= 35:
                waiting.set()
                await asyncio.Event().wait()
            return await read(client, state, endpoint, owner, key)

        with patch.object(creator, "_activity", interrupt):
            work = asyncio.create_task(creator._records(self.client, state, c, discover=True))
            await asyncio.wait_for(waiting.wait(), 1)
            work.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await work
        self.assertFalse(state.active)
        self.assertEqual(len(state.evidence), 2)
        self.assertEqual(creator.creator_rechecks(self.client), ((c.mint, c.pair),))
        creator.claim_rechecks(self.client, [c])
        self.assertTrue(dev_complete(await self.inspect(c), time.time()))
        self.assertEqual(len(self.details), 5)

    async def test_rechecks_prioritize_shortest_remaining_work_and_expire(self):
        a, b = self.seed(0, 12), self.seed(1, 7)
        await self.inspect(a)
        await self.inspect(b)
        keys = creator.creator_rechecks(self.client)
        self.assertEqual(keys, ((b.mint, b.pair), (a.mint, a.pair)))
        state = creator._states[self.client]
        state.rechecks[keys[0]] = time.monotonic() - 1, 1
        self.assertEqual(creator.creator_rechecks(self.client), (keys[1],))

    async def test_scan_finishes_pending_issuer_with_fresh_data_and_no_extra_candidate(self):
        c = self.seed(4, 7)
        async with MarketFeeds(transport=httpx.MockTransport(self.respond)) as feed:
            async def inspect(quote):
                if quote.mint != c.mint:
                    return quote
                return await creator.observe_launch(feed.client, quote, report(c.mint, owner=c.creator))

            previous = await inspect(c)
            self.assertIn("6/7", previous.dev_status)
            self.assertFalse(dev_complete(previous, time.time()))
            pool = [candidate(i) for i in range(6)]
            pool[4] = replace(pool[4], price=.003)
            feed._market = AsyncMock(return_value=({item.mint: item for item in pool}, "test"))
            feed._quotes = AsyncMock(return_value=({}, "none"))
            feed._macros = AsyncMock(return_value=[(None, "test", [])] * 2)
            feed._inspect = inspect
            feed.reviewed[c.mint] = 0
            batch = await feed.scan([], limit=3)
            self.assertEqual(len(batch.candidates), 3)
            self.assertEqual(batch.candidates[0].mint, pool[0].mint)
            current = batch.candidates[1]
            self.assertEqual((current.mint, current.pair, current.price), (c.mint, c.pair, .003))
            self.assertTrue(dev_complete(current, time.time()))
            self.assertFalse(dev_complete(previous, time.time()))
            self.assertEqual(len(self.details), 7)
            self.assertEqual(len(self.lookups), 1)
            self.assertFalse(creator.creator_rechecks(feed.client))


class FreshSelection(unittest.TestCase):
    def test_retry_uses_current_quote_and_preserves_leader_and_rotation(self):
        pool = [candidate(i) for i in range(6)]
        target, other = pool[4], pool[3]
        pool[4] = replace(target, price=.0025)
        keys = ((target.mint, target.pair), (other.mint, other.pair))
        seen = {target.mint: 9, other.mint: 9}
        picks = _shortlist(pool, 3, 10, seen, rechecks=keys)
        self.assertEqual(picks, [pool[0], pool[4], pool[1]])
        self.assertIs(picks[1], pool[4])
        self.assertIsNone(picks[1].dev_at)
        for n in (1, 2):
            self.assertEqual(_shortlist(pool, n, 10, {}, rechecks=keys), _shortlist(pool, n, 10, {}))

    def test_retry_never_injects_missing_inactive_mock_or_stale_quotes(self):
        pool = [candidate(i) for i in range(6)]
        c = pool[-1]
        for changes in (dict(pair=address(141)), dict(mint=address(151)), dict(source="mock"),
                        dict(observed_at=time.time()-MAX_AGE-1), dict(observed_at=time.time()+10),
                        dict(liquidity_usd=99), dict(volume_5m=0)):
            live = [*pool[:-1], replace(c, **changes)]
            seen = {c.mint: 9}
            normal = _shortlist(live, 3, 10, seen.copy())
            retried = _shortlist(live, 3, 10, seen.copy(), rechecks=((c.mint, c.pair),))
            self.assertEqual(retried, normal)
