"""Public-address fixtures for read-only creator checks. No chain access."""
import asyncio
import json
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature

from core.models import Candidate
from data import creator, evidence


def address(i):
    return str(Pubkey.from_bytes(bytes([i]) * 32))


def sig(i):
    raw = bytes([i]) * 64 if i < 256 else i.to_bytes(8, "little") * 8
    return str(Signature.from_bytes(raw))


NEW, OLD, OWNER, OTHER, ATA, POOL = map(address, range(1, 7))
PROGRAM = creator._SPL[0]


def report(mint, owner=OWNER, flagged=False):
    age = 3600 if mint == NEW else 7200
    dt = datetime.fromtimestamp(time.time() - age, UTC).isoformat()
    return {"mint": mint, "creator": owner, "tokenProgram": PROGRAM, "rugged": flagged,
            "detectedAt": dt, "events": [], "risks": [],
            "token": {"isInitialized": True, "mintAuthority": None, "freezeAuthority": None}}


def market(mint=OLD):
    return {"chainId": "solana", "pairAddress": address(8), "baseToken": {"address": mint},
            "quoteToken": {"address": address(9)}, "priceUsd": "0.001",
            "liquidity": {"usd": 5000}, "volume": {"h24": 1900},
            "txns": {"h24": {"buys": 52, "sells": 11}}}


def listing(i):
    return {"signature": sig(i), "slot": i, "err": None, "confirmationStatus": "finalized"}


def balance(mint, units):
    return {"accountIndex": 2, "owner": OWNER, "mint": mint, "programId": PROGRAM,
            "uiTokenAmount": {"amount": str(units)}}


def event(i, mint, *, launch=False, before=0, after=0):
    instructions = [{"programId": PROGRAM, "parsed": {"type": "initializeMint2",
                                                       "info": {"mint": mint}}}] if launch else []
    keys = [{"pubkey": a, "signer": a == OWNER} for a in (OWNER, mint, ATA, PROGRAM)]
    return {"slot": i, "transaction": {"signatures": [sig(i)], "message": {
                "accountKeys": keys, "instructions": []}},
            "meta": {"err": None, "preTokenBalances": [balance(mint, before)] if before else [],
                     "postTokenBalances": [balance(mint, after)] if after else [],
                     "innerInstructions": [{"index": 0, "instructions": instructions}]}}


class CreatorTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(creator, "_DB", folder / "test.sqlite3"))
        self.enterContext(patch.object(evidence, "OBSERVATIONS", folder / "missing.json"))
        self.enterContext(patch.object(creator, "getenv", {}.get))
        self.c = Candidate(NEW, "sample", .001, time.time(), creator=OWNER, pair=POOL,
                           contract_safe=True, mint_disabled=True, freeze_disabled=True,
                           audit_at=time.time(), notes=("pipeline",))
        self.markets = [market()]
        self.logs = []
        self.reports = {OLD: report(OLD)}
        self.signatures = [listing(2), listing(1)]
        self.events = {sig(1): event(1, OLD, launch=True, after=20),
                       sig(2): event(2, NEW, launch=True, after=1)}
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.MockTransport(self.handle), follow_redirects=True))

    def handle(self, req):
        self.logs.append(req)
        if req.url.host == "api.geckoterminal.com":
            return httpx.Response(200, json={"data": []})
        if req.url.host == "api.dexscreener.com":
            self.assertEqual(req.method, "GET")
            self.assertTrue(req.url.path.startswith("/tokens/v1/solana/"))
            self.assertNotIn("authorization", req.headers)
            return httpx.Response(200, json=self.markets)
        if req.url.host == "api.rugcheck.xyz":
            self.assertEqual(req.method, "GET")
            token = req.url.path.split("/")[-2]
            return httpx.Response(200, json=self.reports.get(token, {}))
        self.assertEqual(req.url.host, "api.mainnet-beta.solana.com")
        payload = json.loads(req.content)
        self.assertEqual(req.method, "POST")
        self.assertEqual(payload["params"][1]["commitment"], "finalized")
        self.assertNotIn("authorization", req.headers)
        if payload["method"] == "getSignaturesForAddress":
            self.assertIn(payload["params"][0], (OWNER, ATA))
            self.assertEqual(payload["params"][1], {"commitment": "finalized", "limit": 1000})
            result = self.signatures if payload["params"][0] == OWNER else []
        else:
            self.assertEqual(payload["method"], "getTransaction")
            self.assertEqual(payload["params"][1]["encoding"], "jsonParsed")
            self.assertIs(type(payload["params"][1]["maxSupportedTransactionVersion"]), int)
            self.assertEqual(payload["params"][1]["maxSupportedTransactionVersion"], 1)
            result = self.events.get(payload["params"][0])
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": payload["id"], "result": result})

    async def screen(self):
        return await creator.verify_history(self.client, self.c, [OLD], complete=True)

    async def test_v1_public_launch_and_legacy_activity_can_be_reviewed_together(self):
        self.events[sig(1)]["version"] = 1
        self.events[sig(1)]["transaction"]["message"]["transactionConfig"] = {
            "computeUnitLimit": 30000, "heapSize": None, "loadedAccountsDataSizeLimit": 200000,
            "priorityFee": None}
        self.events[sig(2)]["version"] = "legacy"
        current = await self.screen()
        self.assertEqual((current.dev_rugs, current.dev_dumps), (0, 0))
        self.assertIsNotNone(current.dev_at)

    def test_public_v1_preserves_sale_detection_and_rejects_unknown_formats(self):
        row = event(1, OLD, before=5, after=2)
        baseline = creator._parse(row, sig(1), 1, OWNER)
        row["version"] = 0
        self.assertEqual(creator._parse(row, sig(1), 1, OWNER), baseline)
        msg = row["transaction"]["message"]
        row["version"] = 1
        with self.assertRaises(ValueError):
            creator._parse(row, sig(1), 1, OWNER)
        config = msg["transactionConfig"] = dict(computeUnitLimit=30000, heapSize=None,
                                                  loadedAccountsDataSizeLimit=200000, priorityFee=50)
        self.assertEqual(creator._parse(row, sig(1), 1, OWNER), baseline)
        for version in (None, "1", 1.0, True, -1, 2, 0, "legacy"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                creator._parse(dict(row, version=version), sig(1), 1, OWNER)
        msg["addressTableLookups"] = []
        with self.assertRaises(ValueError):
            creator._parse(row, sig(1), 1, OWNER)
        del msg["addressTableLookups"]
        config["priorityFee"] = True
        with self.assertRaises(ValueError):
            creator._parse(row, sig(1), 1, OWNER)

    async def test_observed_launch_index_and_independent_finalized_checks(self):
        older = replace(self.c, mint=OLD, contract_safe=None)
        initial = await creator.observe_launch(self.client, older, report(OLD))
        self.assertIsNone(initial.dev_rugs)
        self.assertIsNone(initial.dev_dumps)
        self.assertEqual(self.logs, [])
        current = await evidence.enrich(self.client, self.c, report(NEW))
        self.assertEqual((current.dev_rugs, current.dev_dumps), (0, 0))
        self.assertEqual(current.creator, OWNER)
        self.assertTrue(any("finalized" in row for row in current.notes))
        self.assertEqual(len(self.logs), 6)
        again = await self.screen()
        self.assertEqual((again.dev_rugs, again.dev_dumps), (0, 0))
        self.assertEqual(len(self.logs), 6)

    async def test_rugcheck_prior_list_supplements_index(self):
        payload = dict(report(NEW), creatorTokens=[{"mint": OLD}, {"mint": NEW}])
        c = await evidence.enrich(self.client, self.c, payload)
        self.assertEqual((c.dev_rugs, c.dev_dumps), (0, 0))
        self.assertEqual(c.mint, NEW)
        self.assertEqual(c.notes[0], "pipeline")

    async def test_missing_time_still_checks_explicit_adverse_lead(self):
        self.reports[OLD] = report(OLD, flagged=True)
        payload = dict(report(NEW), creatorTokens=[{"mint": OLD}, {"mint": NEW}])
        payload.pop("detectedAt")
        c = await evidence.enrich(self.client, self.c, payload)
        self.assertEqual((c.dev_rugs, c.dev_dumps), (1, None))
        self.assertEqual([r.url.host for r in self.logs], ["api.geckoterminal.com",
                                                          "api.rugcheck.xyz"])
        self.assertTrue(all(r.method == "GET" for r in self.logs))

    async def test_broken_index_keeps_adverse_results_without_clearing_other_fields(self):
        creator._DB.write_text("not sqlite")
        self.reports[OLD] = report(OLD, flagged=True)
        payload = dict(report(NEW), creatorTokens=[{"mint": OLD, "creator": OWNER}])
        result = await creator.observe_launch(self.client, replace(self.c, dev_dumps=1), payload)
        self.assertEqual((result.dev_rugs, result.dev_dumps), (1, 1))
        self.assertEqual([r.method for r in self.logs], ["GET"])

    async def test_missing_index_or_bad_time_cannot_clear_or_trigger_issuance_discovery(self):
        c = replace(self.c, contract_safe=True, dev_rugs=0, dev_dumps=0)
        with patch.object(creator, "getenv", return_value=creator._RPC):
            for stamp in (None, "invalid", "2999-01-01T00:00:00Z"):
                payload = dict(report(NEW), detectedAt=stamp, creatorTokens=[{"mint": OLD}])
                result = await creator.observe_launch(self.client, c, payload)
                self.assertEqual((result.dev_rugs, result.dev_dumps), (None, None))
            creator._DB.write_text("not sqlite")
            result = await creator.observe_launch(self.client, c, report(NEW))
            self.assertEqual((result.dev_rugs, result.dev_dumps), (None, None))
        self.assertEqual([r.method for r in self.logs], ["GET"])

    async def test_conflicting_creator_identity_blocks_fallback(self):
        await creator.observe_launch(self.client, replace(self.c, contract_safe=None), report(NEW))
        self.reports[OLD] = report(OLD, owner=OTHER, flagged=True)
        payload = dict(report(NEW, owner=OTHER), creatorTokens=[{"mint": OLD}])
        conflict = replace(self.c, creator=OTHER, dev_rugs=0, dev_dumps=0)
        result = await creator.observe_launch(self.client, conflict, payload)
        self.assertEqual((result.dev_rugs, result.dev_dumps), (None, None))
        self.assertEqual(self.logs, [])
        # A mismatched lead or independent report cannot accuse the wrong owner.
        payload = dict(report(NEW), detectedAt=None, creatorTokens=[{"mint": OLD, "creator": OTHER}])
        result = await creator.observe_launch(self.client, self.c, payload)
        self.assertIsNone(result.dev_rugs)
        self.assertEqual(self.logs, [])
        payload["creatorTokens"] = [{"mint": OLD}]
        result = await creator.observe_launch(self.client, self.c, payload)
        self.assertIsNone(result.dev_rugs)
        self.assertEqual([r.method for r in self.logs], ["GET"])

    async def test_explicit_fallback_keeps_three_lead_and_shared_minute_caps(self):
        for n in range(4):
            leads = [{"mint": address(10 + 5 * n + i)} for i in range(5)]
            payload = dict(report(NEW), detectedAt=None, creatorTokens=leads)
            result = await creator.observe_launch(self.client, self.c, payload)
            self.assertEqual((result.dev_rugs, result.dev_dumps), (None, None))
            self.assertEqual(len(self.logs), min(9, (n + 1) * 3))
        self.assertTrue(all(r.method == "GET" for r in self.logs))

    async def test_adverse_signals_survive_restart_and_outage(self):
        older = replace(self.c, mint=OLD, contract_safe=None)
        await creator.observe_launch(self.client, older, report(OLD, flagged=True), current_sale=True)
        await creator.observe_launch(self.client, older, report(OLD))
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
            verified = await creator.observe_launch(client, replace(self.c, dev_rugs=0, dev_dumps=0),
                                                    report(NEW))
        self.assertEqual((verified.dev_rugs, verified.dev_dumps), (1, 1))
        self.assertEqual(self.logs, [])
        different = await creator.observe_launch(self.client, replace(self.c, mint=OTHER, creator=ATA),
                                                 report(OTHER, owner=ATA))
        self.assertIsNone(different.dev_dumps)

    async def test_partial_list_is_adverse_only_and_never_masks_existing_risk(self):
        self.reports[OLD]["rugged"] = True
        known = replace(self.c, dev_rugs=2, dev_dumps=1)
        result = await creator.verify_history(self.client, known, [OLD], complete=False)
        self.assertEqual((result.dev_rugs, result.dev_dumps), (2, 1))
        found = await creator.verify_history(self.client, self.c, [OTHER, OLD])
        self.assertEqual(found.dev_rugs, 1)
        self.assertIsNone(found.dev_dumps)
        self.assertTrue(all(r.url.host == "api.rugcheck.xyz" for r in self.logs))
        # The prior report outlives a missing GMGN lookup and a client restart.
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
            recalled = await creator.observe_launch(client, self.c, report(NEW))
            self.assertEqual(recalled.dev_rugs, 1)

    async def test_no_rpc_for_bad_or_incomplete_prior_reports(self):
        for change in ({"creator": OTHER}, {"mint": OTHER}, {"rugged": "false"},
                       {"tokenProgram": "wrong"}, {"rugged": None}):
            self.reports[OLD] = dict(report(OLD), **change)
            c = await self.screen()
            self.assertIsNone(c.dev_rugs)
            self.assertIsNone(c.dev_dumps)
        self.reports[OLD] = report(OLD)
        c = await creator.verify_history(self.client, self.c, [OLD])
        self.assertIsNone(c.dev_rugs)
        self.assertTrue(all(r.url.host == "api.rugcheck.xyz" for r in self.logs))

    async def test_invalid_identity_and_expiry_make_no_requests(self):
        for c in (replace(self.c, creator=""), replace(self.c, creator=NEW),
                  replace(self.c, source="mock"), replace(self.c, audit_at=None),
                  replace(self.c, observed_at=time.time() - 600),
                  replace(self.c, audit_at=time.time() - 650)):
            self.assertIs(c, await creator.verify_history(self.client, c, [OLD], complete=True))
        for mints in ([OLD, OLD], [OWNER], [NEW], ["unknown"], [None], []):
            result = await creator.verify_history(self.client, self.c, mints, complete=True)
            self.assertIsNone(result.dev_rugs)
        self.assertFalse(self.logs)

    async def test_outflows_are_ambiguous_and_never_turned_into_clean_history(self):
        self.events[sig(3)] = event(3, OLD, before=20, after=1)
        self.signatures.insert(0, listing(3))
        c = await self.screen()
        self.assertIsNone(c.dev_dumps)
        self.assertIn("outflow", c.notes[-1])
        self.assertNotIn(sig(3), repr(c))

    async def test_same_transaction_outflow_cannot_hide_in_unchanged_totals(self):
        tx = event(3, OLD, before=20, after=20)
        tx["transaction"]["message"]["instructions"].append(
            {"programId": PROGRAM, "parsed": {"type": "transferChecked",
             "info": {"source": ATA, "authority": OWNER, "mint": OLD}}})
        self.events[sig(3)] = tx
        self.signatures.insert(0, listing(3))
        self.assertIn("outflow", (await self.screen()).notes[-1])

    async def test_opted_in_issuance_discovery_reuses_finalized_records(self):
        with patch.object(creator, "getenv", return_value=creator._RPC):
            for status in (False, None):
                await creator.observe_launch(self.client, replace(self.c, contract_safe=status),
                                             report(NEW))
            self.assertFalse(self.logs)
            c = await creator.observe_launch(self.client, replace(self.c, contract_safe=True),
                                             report(NEW))
        self.assertEqual((c.dev_dumps, c.dev_rugs), (0, 0))
        # One signature lookup, two finalized transactions and a single
        # independent prior RugCheck plus one batch for active markets.
        self.assertEqual(len(self.logs), 5)
        self.assertEqual(self.logs[-2].url.host, "api.rugcheck.xyz")
        self.assertEqual(self.logs[-1].url.host, "api.dexscreener.com")

    async def test_one_active_creator_rpc_review_per_feed_client(self):
        state = creator._State(active=True)
        rows, detail = await creator._records(self.client, state, self.c)
        self.assertFalse(rows)
        self.assertIn("in progress", detail)
        self.assertFalse(self.logs)
        state.active = False
        rows, _ = await creator._records(self.client, state, self.c)
        self.assertEqual(len(rows), 2)
        self.assertFalse(state.active)

    async def test_slow_reads_can_finish_between_batches_without_changing_old_ballot(self):
        gate = asyncio.Event()

        async def slow(req):
            if req.method == "POST":
                await gate.wait()
            return self.handle(req)

        async with httpx.AsyncClient(transport=httpx.MockTransport(slow)) as client:
            with patch.object(creator, "_WAIT", .05):
                first = await creator.verify_history(client, self.c, [OLD], complete=True)
                self.assertIsNone(first.dev_dumps)
                self.assertIn("pending", first.notes[-1])
                pending = creator._states[client].jobs[OWNER]
                self.assertIsNotNone(pending)
                queued = await creator.verify_history(client, self.c, [OLD], complete=True)
                self.assertIn("pending", queued.notes[-1])
                self.assertIs(pending, creator._states[client].jobs[OWNER])
            gate.set()
            await asyncio.wait_for(pending, 2)
            self.assertIsNone(first.dev_dumps)
            latest = await creator.verify_history(client, self.c, [OLD], complete=True)
            self.assertEqual((latest.dev_rugs, latest.dev_dumps), (0, 0))
            self.assertEqual(len(self.logs), 5)
            await creator.close_creator_reads(client)

    async def test_shutdown_cancels_unfinished_reads(self):
        gate = asyncio.Event()

        async def slow(req):
            if req.method == "POST":
                await gate.wait()
            return self.handle(req)

        async with httpx.AsyncClient(transport=httpx.MockTransport(slow)) as client:
            with patch.object(creator, "_WAIT", .05):
                first = await creator.verify_history(client, self.c, [OLD], complete=True)
            self.assertIsNone(first.dev_dumps)
            pending = creator._states[client].jobs[OWNER]
            await creator.close_creator_reads(client)
            await creator.close_creator_reads(client)
            self.assertTrue(pending.cancelled())
            self.assertNotIn(client, creator._states)
            self.assertEqual(len(self.logs), 1)

    async def test_incomplete_or_ambiguous_transfers_never_supply_zero(self):
        for change in ("missing_tx", "wrong_sig", "wrong_slot", "dup_balance", "unsigned",
                       "missing_meta", "wrong_launch", "authority_change", "no_acquisition"):
            with self.subTest(change=change):
                tx = event(1, OLD, launch=True, after=20)
                if change == "missing_tx":
                    tx = None
                elif change == "wrong_sig":
                    tx["transaction"]["signatures"][0] = sig(6)
                elif change == "wrong_slot":
                    tx["slot"] = 6
                elif change == "dup_balance":
                    tx["meta"]["postTokenBalances"].append(balance(OLD, 10))
                elif change == "unsigned":
                    tx["transaction"]["message"]["accountKeys"][0]["signer"] = False
                elif change == "missing_meta":
                    tx["meta"].pop("preTokenBalances")
                elif change == "wrong_launch":
                    tx = event(1, OTHER, launch=True, after=10)
                elif change == "authority_change":
                    tx["transaction"]["message"]["instructions"].append({
                        "programId": PROGRAM, "parsed": {"type": "approve", "info": {"owner": OWNER}}})
                elif change == "no_acquisition":
                    tx = event(1, OLD, launch=True)
                self.events[sig(1)] = tx
                async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
                    c = await creator.verify_history(client, self.c, [OLD], complete=True)
                self.assertIsNone(c.dev_dumps)
                self.assertIsNone(c.dev_rugs)

    async def test_incremental_work_with_fresh_complete_signature_list(self):
        for i in range(3, 7):
            self.events[sig(i)] = event(i, OLD)
            self.signatures.insert(0, listing(i))
        partial = await self.screen()
        self.assertIsNone(partial.dev_dumps)
        self.assertIn("3/6", partial.notes[-1])
        checked = await self.screen()
        self.assertEqual((checked.dev_rugs, checked.dev_dumps), (0, 0))
        self.assertEqual(len(self.logs), 9)
        # A newly discovered signature forces another check after refresh.
        creator._states[self.client].summaries.clear()
        self.signatures.insert(0, listing(7))
        self.assertIsNone((await self.screen()).dev_dumps)

    async def test_refresh_cannot_drop_or_reclassify_a_finalized_record(self):
        self.signatures.insert(0, listing(3))
        self.events[sig(3)] = event(3, OLD, before=20)
        first = await self.screen()
        self.assertIn("unexplained creator token outflow", first.dev_status)
        for new in ([], [dict(listing(3), slot=4)], [dict(listing(3), err="AccountNotFound")]):
            with self.subTest(change=new):
                creator._states[self.client].summaries.clear()
                self.signatures = [*new, listing(2), listing(1)]
                refused = await self.screen()
                self.assertIsNone(refused.dev_at)
                self.assertIsNone(refused.dev_dumps)
                self.assertIn("history changed or is missing records", refused.dev_status)
        self.assertEqual(sum(b"getTransaction" in r.content for r in self.logs), 3)

    async def test_full_32_record_history_and_failed_rows_still_require_valid_proofs(self):
        # Every row counts against the signature limit, including failed ones.
        self.signatures = [dict(listing(i), err="AccountNotFound")
                           for i in range(32, 2, -1)] + self.signatures
        checked = await self.screen()
        self.assertEqual((checked.dev_prior_launches, checked.dev_rugs, checked.dev_dumps), (1, 0, 0))
        self.assertEqual(sum(b"getTransaction" in r.content for r in self.logs), 2)
        self.signatures = [dict(listing(i), err="AccountNotFound")
                           for i in range(1000, 32, -1)] + self.signatures
        creator._states[self.client].summaries.clear()
        blocked = await self.screen()
        self.assertIsNone(blocked.dev_at)
        self.assertIn("999 signatures", blocked.dev_status)

    async def test_truncated_duplicate_stale_or_unordered_signatures(self):
        cases = [[listing(n) for n in range(1000, 0, -1)],
                 [listing(n) for n in range(36, 0, -1)] + [listing(35)],
                 [listing(n) for n in range(36, 1, -1)] + [dict(listing(1), err={})],
                 [listing(1), listing(2)], [listing(1), listing(1)],
                 [dict(listing(2), confirmationStatus="confirmed"), listing(1)],
                 [dict(listing(2), signature="invalid"), listing(1)], []]
        for rows in cases:
            self.signatures = rows
            c = await self.screen()
            self.assertIsNone(c.dev_dumps)
            if len(rows) == 1000:
                self.assertIn("review limit reached at 999 signatures, earlier history unknown", c.notes[-1])
                self.assertNotIn("unavailable", c.notes[-1])
            else:
                self.assertIn("unavailable", c.notes[-1])
            creator._states[self.client].summaries.clear()
        self.assertFalse(any(b"getTransaction" in req.content for req in self.logs))

    async def test_rate_limits_response_size_and_private_url(self):
        calls = []
        def limited(req):
            calls.append(req.url.host)
            return httpx.Response(429, headers={"Retry-After": "200"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(limited)) as client:
            for _ in range(3):
                c = await creator.verify_history(client, self.c, [OLD], complete=True)
                self.assertIsNone(c.dev_rugs)
            self.assertEqual(len(calls), 1)
            self.assertGreater(creator._states[client].resume["rug"], time.monotonic() + 190)
        for response in (httpx.Response(200, content=b" " * (creator._MAX_BODY + 1)),
                         httpx.Response(302, headers={"Location": "https://example.net/key"}),
                         httpx.Response(200, headers={"Age": "61"}, json=report(OLD)),
                         httpx.Response(200, headers={"Date": "invalid"}, json=report(OLD)),
                         httpx.Response(200, content=b'{"rugged":true,"rugged":false}'),
                         httpx.Response(200, content=b"bogus")):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response),
                                         follow_redirects=True) as client:
                c = await creator.verify_history(client, self.c, [OLD], complete=True)
                self.assertIsNone(c.dev_dumps)
        with patch.object(creator, "getenv", return_value="http://bad.example/hidden"):
            c = await self.screen()
            self.assertNotIn("hidden", repr(c))
            self.assertIsNone(c.dev_dumps)
        self.assertTrue(all(r.method == "GET" for r in self.logs))

    async def test_rpc_error_is_redacted(self):
        def handler(req):
            if req.url.host == "node.example":
                raise httpx.ReadTimeout("https://node.example/dont-log-me")
            return self.handle(req)

        with patch.object(creator, "getenv", return_value="https://node.example/dont-log-me"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                c = await creator.verify_history(client, self.c, [OLD], complete=True)
        self.assertIsNone(c.dev_dumps)
        self.assertNotIn("dont-log-me", repr(c))

    async def test_corrupt_private_index_fails_closed(self):
        creator._DB.write_text("not sqlite")
        result = await creator.observe_launch(self.client, self.c, report(NEW))
        self.assertIsNone(result.dev_dumps)
        self.assertIn("unavailable", result.notes[-1])
        self.assertEqual(self.logs, [])

    async def test_multiple_concurrent_lookups_share_public_supplier_limit(self):
        results = await asyncio.gather(*(
            creator.verify_history(self.client, self.c, [address(i)]) for i in range(10, 23)))
        self.assertEqual(len(self.logs), 9)
        self.assertTrue(all(r.dev_dumps is None for r in results))

    async def test_public_discovery_uses_real_methods_and_oldest_required_timestamp(self):
        payload = dict(report(NEW), creatorTokens=None)
        c = replace(self.c, audit_at=time.time() - 18)
        for i in range(3, 7):
            self.events[sig(i)] = event(i, OLD)
            self.signatures.insert(0, listing(i))
        output = await creator.observe_launch(self.client, c, payload)
        self.assertEqual((output.dev_rugs, output.dev_dumps, output.dev_prior_launches), (0, 0, 1))
        self.assertEqual(output.dev_at, c.audit_at)
        self.assertIn("6 finalized", output.dev_status)
        self.assertEqual([req.url.host for req in self.logs], ["api.mainnet-beta.solana.com"] * 7
                         + ["api.rugcheck.xyz", "api.dexscreener.com"])
        self.assertEqual(self.logs[-1].url.path, f"/tokens/v1/solana/{OLD}")
        again = await creator.observe_launch(self.client, replace(c, audit_at=time.time()), payload)
        self.assertEqual(len(self.logs), 9)
        state = creator._states[self.client]
        self.assertEqual(again.dev_at, min(state.sampled.values()))
        state.sampled[("history", OWNER)] = time.time() - 121
        stale = await creator.observe_launch(self.client, c, payload)
        self.assertIsNone(stale.dev_at)
        self.assertIsNone(stale.dev_dumps)
        self.assertIn("expired", stale.dev_status)

    async def test_public_discovery_cannot_fill_in_a_missing_prior_launch(self):
        self.events[sig(3)] = event(3, NEW)
        self.signatures = [listing(3), listing(2)]
        c = replace(self.c, dev_rugs=0, dev_dumps=0)
        no_prior = await creator.observe_launch(self.client, c, report(NEW))
        self.assertEqual(no_prior.dev_prior_launches, 0)
        self.assertIsNone(no_prior.dev_at)
        self.assertEqual((no_prior.dev_rugs, no_prior.dev_dumps), (None, None))
        self.assertIn("no verified earlier launch", no_prior.dev_status)
        # A new independent fixture cannot replace an observed finalized record.
        await creator.close_creator_reads(self.client)
        self.signatures = [listing(3), listing(1)]
        missing = await creator.observe_launch(self.client, c, report(NEW))
        self.assertIsNone(missing.dev_prior_launches)
        self.assertIn("current signed mint", missing.dev_status)
        self.assertTrue(all(r.method == "POST" for r in self.logs))

    async def test_overflow_blocks_later_short_pages_without_retry_pressure(self):
        self.signatures = [listing(i) for i in range(1000, 0, -1)]
        for _ in range(2):
            c = await creator.observe_launch(self.client, self.c, report(NEW))
            self.assertIn("999 signatures", c.dev_status)
            self.assertIsNone(c.dev_rugs)
        self.assertEqual(len(self.logs), 1)
        creator._states[self.client].summaries.clear()
        self.signatures = [listing(2), listing(1)]
        changed = await creator.observe_launch(self.client, self.c, report(NEW))
        self.assertIsNone(changed.dev_at)
        self.assertIn("history changed or is missing records", changed.dev_status)
        self.assertEqual(len(self.logs), 2)

    async def test_partial_transaction_check_can_finish_within_the_budget(self):
        self.signatures = [listing(i) for i in range(7, 0, -1)]
        for i in range(3, 8):
            self.events[sig(i)] = event(i, OLD)
        c = await creator.observe_launch(self.client, self.c, report(NEW))
        self.assertIn("6/7", c.dev_status)
        self.assertIsNone(c.dev_at)
        self.assertEqual(len(self.logs), 7)
        done = await creator.observe_launch(self.client, self.c, report(NEW))
        self.assertEqual(done.dev_prior_launches, 1)
        self.assertEqual(len(self.logs), 10)

    async def test_bad_current_permissions_and_ownership_never_launch_positive_discovery(self):
        for changes in (dict(mint_disabled=None), dict(mint_disabled=False),
                        dict(freeze_disabled=False), dict(freeze_disabled=None),
                        dict(contract_safe=False), dict(contract_safe=None)):
            c = await creator.observe_launch(self.client, replace(self.c, **changes), report(NEW))
            self.assertTrue(c.dev_status)
            self.assertIsNone(c.dev_at)
        for changes in (dict(ownershipChanged=True), dict(abandoned=True), dict(events=None),
                        dict(events=[{"type": "ownership changed"}]), dict(risks=[{"level": "danger"}]),
                        dict(token={}), dict(freezeAuthority=OWNER), dict(mintAuthority=OWNER)):
            c = await creator.observe_launch(self.client, self.c, dict(report(NEW), **changes))
            self.assertIsNone(c.dev_rugs)
            self.assertIsNone(c.dev_at)
        self.assertFalse(self.logs)

    async def test_follow_up_provider_cannot_override_a_failed_current_review(self):
        for changes in (dict(ownershipChanged=True), dict(detectedAt="bad"), dict(events=None),
                        dict(creatorTokens=[{"mint": OLD, "abandoned": True}]),
                        dict(creatorTokens=[{"mint": OLD, "ownershipChanged": True}]),
                        dict(creatorTokens=[{"mint": OLD}, {"mint": OLD}])):
            c = await creator.observe_launch(self.client, self.c, dict(report(NEW), **changes))
            second = await creator.verify_history(self.client, c, [OLD], complete=True)
            self.assertIsNone(second.dev_at)
            self.assertIsNone(second.dev_rugs)
            self.assertIn("verification incomplete", second.dev_status)
        self.assertTrue(all(req.url.host == "api.rugcheck.xyz" for req in self.logs))

    async def test_prior_abandonment_unresolved_ownership_or_risk_never_clear(self):
        for changes in (dict(abandoned=True), dict(ownershipChanged=True), dict(events=[{}]),
                        dict(events=[{"event": "setAuthority"}]), dict(detectedAt="not a date"),
                        dict(risks=[{"level": "warn", "name": "Abandoned project"}]),
                        dict(token=dict(report(OLD)["token"], freezeAuthority=OWNER)),
                        dict(dumped=0), dict(dumped="true")):
            self.reports[OLD] = dict(report(OLD), **changes)
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
                c = await creator.verify_history(client, self.c, [OLD], complete=True)
            self.assertIsNone(c.dev_at)
            self.assertIsNone(c.dev_rugs)
        self.assertTrue(all(req.url.host == "api.rugcheck.xyz" for req in self.logs))

    async def test_prior_explicit_dump_without_other_flags_cannot_disappear(self):
        self.reports[OLD] = dict(report(OLD), dumped=True, rugged=None)
        c = await self.screen()
        self.assertIsNone(c.dev_at)
        self.assertEqual(c.dev_dumps, 1)
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
            again = await creator.observe_launch(client, self.c, report(NEW))
        self.assertEqual(again.dev_dumps, 1)
        self.assertEqual(len(self.logs), 1)

    async def test_verified_launch_authority_revocation_and_unresolved_transfers(self):
        for new_authority in (None, OTHER):
            event_row = event(1, OLD, launch=True, after=20)
            event_row["meta"]["innerInstructions"][0]["instructions"].append({
                "programId": PROGRAM, "parsed": {"type": "setAuthority", "info": {
                    "authority": OWNER, "authorityType": "mintTokens", "mint": OLD,
                    "newAuthority": new_authority}}})
            self.events[sig(1)] = event_row
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
                c = await creator.verify_history(client, self.c, [OLD], complete=True)
            if new_authority is None:
                self.assertEqual(c.dev_rugs, 0)
            else:
                self.assertIsNone(c.dev_at)
                self.assertIn("ownership change", c.dev_status)

    async def test_no_empty_inactive_mismatched_or_malformed_prior_market_can_clear(self):
        for rows in ([], [market(OTHER)], [dict(market(), chainId="ethereum")],
                     [dict(market(), priceUsd="NaN")], [dict(market(), priceUsd="0")],
                     [dict(market(), liquidity={"usd": 0})], [dict(market(), volume={"h24": True})],
                     [dict(market(), txns={"h24": {"buys": 0, "sells": 20}})],
                     [market(), market()], {"data": [market()]}):
            self.markets = rows
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
                c = await creator.verify_history(client, self.c, [OLD], complete=True)
            self.assertIsNone(c.dev_at)
            self.assertIsNone(c.dev_dumps)
            self.assertEqual(c.dev_prior_launches, 1)
            self.assertIn("prior", c.dev_status)

    async def test_each_prior_mint_needs_its_own_active_market_in_a_single_batch(self):
        self.reports[OTHER] = report(OTHER)
        self.events[sig(2)] = event(2, OTHER, launch=True, after=3)
        self.events[sig(3)] = event(3, NEW, launch=True)
        self.signatures.insert(0, listing(3))
        for expected in (None, 0):
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
                c = await creator.observe_launch(client, self.c, report(NEW))
            self.assertEqual(c.dev_dumps, expected)
            self.assertEqual(c.dev_prior_launches, 2)
            self.assertEqual(self.logs[-1].url.path, "/tokens/v1/solana/" + ",".join(sorted([OLD, OTHER])))
            self.markets.append(dict(market(OTHER), pairAddress=address(12)))
        self.assertEqual(sum(r.url.host == "api.dexscreener.com" for r in self.logs), 2)

    async def assert_creator_veto(self, c):
        from agents.common import Context, vote
        from agents.risk import rug_guard
        from core.models import AGENTS, Plan
        from core.voting_engine import tally

        self.assertEqual(c.dev_rugs, 1)
        self.assertIsNone(c.dev_dumps)
        self.assertIsNone(c.dev_at)
        # Isolate the issuer warning from unrelated pool checks. Even eleven
        # favorable votes cannot override the genuine Rug Guard response.
        now = time.time()
        c = replace(c, largest_pct=3, top10_pct=20, lp_locked_pct=100, liquidity_usd=50000,
                    age_minutes=20, seller_wallets=1, sale_at=now, flow_at=now)
        guard = await rug_guard(Context(c, Plan(.5, 1), now, 10, 10, 0))
        self.assertEqual(guard["reason"], "deployer risk observed")
        result = tally([guard if name == "RUG_GUARD" else vote(name, True, 80, "fixture")
                        for name in AGENTS])
        self.assertEqual((result.yes, result.vetoes, result.approved), (11, ("RUG_GUARD",), False))

    async def test_current_outflow_cannot_hide_prior_rug_discovered_on_chain(self):
        self.events[sig(3)] = event(3, NEW, before=10, after=1)
        self.signatures.insert(0, listing(3))
        self.reports[OLD] = report(OLD, flagged=True)
        c = await creator.observe_launch(self.client, self.c, dict(report(NEW), creatorTokens=None))
        await self.assert_creator_veto(c)

    async def test_fifth_signed_launch_cannot_bypass_prior_rug_discovery(self):
        prior = sorted([OLD, address(20), address(21), address(22)])
        self.reports = {m: report(m, flagged=m == prior[0]) for m in prior}
        self.events = {sig(i): event(i, m, launch=True, after=20)
                       for i, m in enumerate([*prior, NEW], 1)}
        self.signatures = [listing(i) for i in range(5, 0, -1)]
        c = await creator.observe_launch(self.client, self.c, dict(report(NEW), creatorTokens=None))
        await self.assert_creator_veto(c)

    async def test_adverse_sale_and_current_token_outflows_are_distinct(self):
        self.events[sig(3)] = event(3, NEW, before=10, after=1)
        self.signatures.insert(0, listing(3))
        c = await creator.observe_launch(self.client, self.c, report(NEW))
        self.assertIn("outflow", c.dev_status)
        self.assertIsNone(c.dev_dumps)
        c = await creator.observe_launch(self.client, self.c, report(NEW), current_sale=True)
        self.assertEqual(c.dev_dumps, 1)
        self.assertIsNone(c.dev_at)
        self.assertFalse(any(req.url.host == "api.dexscreener.com" for req in self.logs))

    async def test_market_cooldown_is_scoped_to_supplier_and_leaves_an_actionable_reason(self):
        def limited(req):
            if req.url.host == "api.dexscreener.com":
                self.logs.append(req)
                return httpx.Response(429, headers={"Retry-After": "140"})
            return self.handle(req)

        async with httpx.AsyncClient(transport=httpx.MockTransport(limited)) as client:
            for _ in range(2):
                c = await creator.observe_launch(client, self.c, report(NEW))
                self.assertIn("retry", c.dev_status)
                self.assertIsNone(c.dev_dumps)
            state = creator._states[client]
            self.assertEqual(len(state.calls["rug"]), 2)
            self.assertGreater(state.resume["dex"], time.monotonic() + 130)
            self.assertNotIn("rpc", state.resume)
            self.assertEqual(sum(r.url.host == "api.dexscreener.com" for r in self.logs), 1)

    async def test_history_can_vote_only_on_fresh_full_coverage(self):
        from agents.proof import dev_complete
        approved = await creator.observe_launch(self.client, self.c, report(NEW))
        self.assertTrue(dev_complete(approved, time.time()))
        self.assertFalse(dev_complete(approved, approved.dev_at + 121))
        for changes in (dict(dev_prior_launches=0), dict(dev_at=None),
                        dict(freeze_disabled=None), dict(mint_disabled=False),
                        dict(dev_dumps=None), dict(dev_rugs=None)):
            self.assertFalse(dev_complete(replace(approved, **changes), time.time()))

    async def test_deadline_cannot_erase_a_current_report_warning(self):
        current = dict(report(NEW, flagged=True), dumped=True)
        with patch.object(evidence, "_ENRICH_TIMEOUT", 0), patch.object(creator, "_index", return_value=[]):
            c = await evidence.enrich(self.client, self.c, current)
            self.assertIn("timed out", c.dev_status)
            self.assertEqual((c.dev_rugs, c.dev_dumps), (1, 1))
            self.assertIsNone(c.dev_at)
            self.assertIsNone(c.dev_prior_launches)
            for change in (dict(mint=OTHER), dict(creator=OTHER), dict(tokenProgram="wrong")):
                mismatch = await evidence.enrich(self.client, self.c, dict(current, **change))
                self.assertEqual((mismatch.dev_rugs, mismatch.dev_dumps), (None, None))
        self.assertTrue(all(r.url.host == "api.geckoterminal.com" for r in self.logs))

    async def test_outer_deadline_retains_a_validated_prior_report_before_sibling(self):
        from agents.risk import rug_issues
        stalled = asyncio.Event()

        async def handler(req):
            if req.url.host == "api.rugcheck.xyz" and OTHER in req.url.path:
                stalled.set()
                await asyncio.Event().wait()
            return self.handle(req)

        self.reports[OLD] = dict(report(OLD, flagged=True), dumped=True)
        current = dict(report(NEW), creatorTokens=[{"mint": OLD}, {"mint": OTHER}])
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with patch.object(evidence, "_ENRICH_TIMEOUT", .6):
                c = await evidence.enrich(client, self.c, current)
        self.assertTrue(stalled.is_set())
        self.assertIn("timed out", c.dev_status)
        self.assertEqual((c.dev_rugs, c.dev_dumps), (1, 1))
        self.assertIn("deployer risk observed", rug_issues(c, time.time()))
        self.assertIsNone(c.dev_at)
        self.assertIsNone(c.dev_prior_launches)
        self.assertTrue(all(r.method == "GET" for r in self.logs))

    async def test_same_mint_report_alerts_expire_without_renewal_and_keep_prior_history(self):
        start = time.time()
        now = start
        clock = SimpleNamespace(time=lambda: now, monotonic=time.monotonic)
        fresh = lambda: replace(self.c, audit_at=now, observed_at=now, contract_safe=False)
        with patch.object(creator, "time", clock):
            current = dict(report(NEW, flagged=True), dumped=True)
            await creator.observe_launch(self.client, fresh(), current)
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as other:
                now = start + 299
                recalled = await creator.observe_launch(other, fresh(), report(NEW))
                self.assertEqual((recalled.dev_rugs, recalled.dev_dumps), (1, 1))
                self.assertIn("on this mint", recalled.dev_status)
                now = start + 301
                cleared = await creator.observe_launch(other, fresh(), report(NEW))
                self.assertEqual((cleared.dev_rugs, cleared.dev_dumps), (None, None))
                self.assertIsNone(cleared.dev_at)
                newer = dict(report(OTHER), detectedAt=datetime.fromtimestamp(start, UTC).isoformat())
                retained = await creator.observe_launch(other, replace(fresh(), mint=OTHER), newer)
                self.assertEqual((retained.dev_rugs, retained.dev_dumps), (1, 1))
                self.assertIn("prior mint", retained.dev_status)
        self.assertEqual(self.logs, [])

    async def test_old_index_and_short_sale_window_never_impose_permanent_veto(self):
        now = start = time.time()
        clock = SimpleNamespace(time=lambda: now, monotonic=time.monotonic)
        with patch.object(creator, "time", clock):
            # Historical sale markers have no trustworthy same-mint timestamp.
            creator._index(OWNER, NEW, now - 3600, False, True)
            c = replace(self.c, contract_safe=False)
            self.assertIsNone((await creator.observe_launch(self.client, c, report(NEW))).dev_dumps)
            events = {"old": (start - 280, 80), "large": (start - 270, 160), "new": (start - 5, 100)}
            expires = evidence._sale_expiry(events)
            self.assertEqual(expires, start + 30)
            self.assertEqual(evidence._sale_expiry({"tiny": (start, 249)}), 0)
            await creator.observe_launch(self.client, c, report(NEW), current_sale=True,
                                         sale_until=expires)
            now = start + 30
            self.assertEqual((await creator.observe_launch(self.client, c, report(NEW))).dev_dumps, 1)
            now += .01
            self.assertIsNone((await creator.observe_launch(self.client, c, report(NEW))).dev_dumps)
        self.assertFalse(self.logs)
