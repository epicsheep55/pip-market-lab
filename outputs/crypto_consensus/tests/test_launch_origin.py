"""Offline Pump origin tests. No network, signing or real-wallet state."""
import asyncio
import copy
import json
import time
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey

from agents.proof import dev_complete
from data import creator, evidence, launch_origin as launch
from data.migration import _pump_pool
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL
from tests import test_creator as fixtures
from tests.test_creator import NEW, OLD, OWNER, address, listing, report, sig
from tests.test_flow_evidence import event as trade


FEE = launch.sharing_address(NEW)
LEAD = launch.discovery_address(NEW)


def _pool(quote=WSOL):
    return str(_pump_pool(Pubkey.from_string(NEW), Pubkey.from_string(quote))[1])


def _encode(data):
    n, value = int.from_bytes(data, "big"), ""
    while n:
        n, i = divmod(n, 58)
        value = launch._ALPHABET[i] + value
    return value


def _args(owner=OWNER, tail=bytes(2)):
    fields = [b"Sample", b"TOKEN", b"https://example.invalid/description"]
    data = bytes([214, 144, 76, 236, 95, 139, 49, 180])
    for raw in fields:
        data += len(raw).to_bytes(4, "little") + raw
    return _encode(data + bytes(Pubkey.from_string(owner)) + tail)


def creation(stamp, quote=""):
    # Distinct public test fixtures only. The explicit program account
    # layout is checked separately against a captured mainnet derivation.
    accounts = launch._accounts(NEW, OWNER, quote)
    keys = [{"pubkey": a, "signer": a in (OWNER, NEW), "source": "transaction",
             "writable": a in (OWNER, NEW)} for a in dict.fromkeys([OWNER, *accounts])]
    ix = {"programId": str(launch._PUMP), "data": _args(),
          "stackHeight": 1, "accounts": accounts}
    info = {"mint": NEW, "mintAuthority": accounts[1], "decimals": 6}
    child = {"programId": TOKEN_2022, "stackHeight": 2,
             "parsed": {"type": "initializeMint2", "info": info}}
    return {"version": 0, "slot": 2, "blockTime": stamp, "transaction": {
        "signatures": [sig(2), sig(83)], "message": {"instructions": [ix], "accountKeys": keys}},
        "meta": {"err": None, "preBalances": [0] * len(keys), "postBalances": [10] * len(keys),
                 "preTokenBalances": [], "postTokenBalances": [],
                 "innerInstructions": [{"index": 0, "instructions": [child]}]}}


class Layout(unittest.TestCase):
    def test_accepts_only_matching_quote_forms_and_mint_authority(self):
        for quote in ("", WSOL, USDC):
            tx = creation(1000, quote)
            self.assertEqual(launch.launch_signer(tx, NEW, quote or WSOL, 1000), OWNER)
            with self.assertRaises(ValueError):
                launch.launch_signer(tx, NEW, WSOL if quote == USDC else USDC, 1000)
        # Pump's mint authority is independent of the mint and signer.
        self.assertEqual(launch._accounts(NEW, OWNER, "")[1],
                         "TSLvdd1pWpHVjahSpsvCXUbgwsL3JAcvokwaKt1eokM")
        self.assertEqual(launch._accounts(NEW, OWNER, "")[12], LEAD)
        self.assertNotEqual(LEAD, FEE)

    def test_all_role_and_program_accounts_are_bound(self):
        for index in range(19):
            with self.subTest(account=index):
                tx = creation(100, USDC)
                tx["transaction"]["message"]["instructions"][0]["accounts"][index] = address(82)
                with self.assertRaises(ValueError):
                    launch.launch_signer(tx, NEW, USDC, 100)

    def test_payer_recipient_and_ambiguous_mint_are_not_proof(self):
        for case in ("payer", "recipient", "mint", "ambiguous", "cpi", "not_writable",
                     "not_mint", "old_mint", "wrong_index", "extra_group", "wrong_mint",
                     "wrong_program", "authority", "child_depth", "decimals", "frozen",
                     "padded", "truncated", "cashback", "extra", "invalid", "malformed",
                     "boolean_depth", "fractional_depth"):
            with self.subTest(case=case):
                tx = creation(100)
                msg = tx["transaction"]["message"]
                keys, first = msg["accountKeys"], msg["instructions"][0]
                inner = tx["meta"]["innerInstructions"]
                child = inner[0]["instructions"][0]
                info = child["parsed"]["info"]
                if case == "payer":
                    keys[0]["pubkey"] = address(9)
                if case == "recipient":
                    first["data"] = _args(address(9))
                if case == "mint":
                    keys[1]["signer"] = False
                if case == "ambiguous":
                    msg["instructions"].append(first)
                if case == "cpi":
                    first["stackHeight"] = 2
                if case == "boolean_depth":
                    first["stackHeight"] = True
                if case == "fractional_depth":
                    child["stackHeight"] = 2.0
                if case == "not_writable":
                    keys[0]["writable"] = False
                if case == "not_mint":
                    child["parsed"]["type"] = "initializeAccount"
                if case == "old_mint":
                    tx["meta"]["preBalances"][1] = 1
                if case == "wrong_index":
                    inner[0]["index"] = True
                if case == "extra_group":
                    inner.append(inner[0])
                if case == "wrong_mint":
                    info["mint"] = OLD
                if case == "wrong_program":
                    child["programId"] = TOKEN_PROGRAM
                if case == "authority":
                    info["mintAuthority"] = OWNER
                if case == "child_depth":
                    child["stackHeight"] = 3
                if case == "decimals":
                    info["decimals"] = 6.0
                if case == "frozen":
                    info["freezeAuthority"] = OWNER
                if case == "padded":
                    first["data"] = "1" + _args()
                if case == "truncated":
                    first["data"] = _args(tail=b"")
                if case == "cashback":
                    first["data"] = _args(tail=bytes([0, 1]))
                if case == "extra":
                    first["data"] = _args(tail=bytes(3))
                if case == "invalid":
                    first["data"] = "0" * 10
                if case == "malformed":
                    first["data"] = _encode(launch._V2 + bytes([255]) * 64)
                with self.assertRaises(ValueError):
                    launch.launch_signer(tx, NEW, WSOL, 100)


class Resolution(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await fixtures.CreatorTest.asyncSetUp(self)
        self.stamp = int(time.time()) - 1800
        self.provider = dict(report(NEW, FEE), tokenProgram=TOKEN_2022,
                             detectedAt=datetime.fromtimestamp(self.stamp, UTC).isoformat())
        self.c = replace(self.c, creator=FEE, dex_id="pumpswap", quote_mint=WSOL, pair=_pool(),
                         token_program=TOKEN_2022, seller_wallets=1,
                         sale_at=self.c.observed_at, flow_at=self.c.observed_at)
        self.leads = [dict(listing(2), blockTime=self.stamp)]
        self.tx = creation(self.stamp)
        self.events[sig(2)] = copy.deepcopy(self.tx)
        self.requests = []
        self.delay = None
        self.discovery_code = 200
        creator.public_history(self.client, idle=True)
        self.state = creator._states[self.client]
        self.addAsyncCleanup(creator.close_creator_reads, self.client)

    async def handle(self, req):
        if req.method == "POST":
            payload = json.loads(req.content)
            key, config = payload["params"]
            self.assertEqual(req.url.host, "api.mainnet-beta.solana.com")
            self.assertEqual(config["commitment"], "finalized")
            self.assertNotIn("authorization", req.headers)
            self.requests.append(key)
            if key == LEAD:
                self.assertEqual(config["limit"], launch.PAGE)
                if self.delay:
                    await self.delay.wait()
            if key == LEAD or (len(self.requests) == 2 and key == sig(2)):
                return httpx.Response(self.discovery_code, json={
                    "jsonrpc": "2.0", "id": payload["id"], "result": self.leads if key == LEAD else self.tx})
        return fixtures.CreatorTest.handle(self, req)

    async def first(self):
        first = await creator.observe_launch(self.client, self.c, self.provider)
        self.assertEqual(first.dev_status, creator.PUMP_SHARING)
        self.assertIsNone(first.dev_at)
        self.assertEqual(first.creator, FEE)
        self.assertTrue(self.state.jobs)
        await asyncio.gather(*self.state.jobs.values())
        await asyncio.sleep(0)
        self.assertFalse(self.state.jobs)
        self.assertFalse(dev_complete(first, time.time()))
        return first

    async def resolve(self):
        await self.first()
        self.assertEqual(self.requests, [LEAD, sig(2)])
        self.assertFalse(self.state.evidence)
        signer = creator.resolved_creator(self.client, self.c, self.provider)
        self.assertEqual(signer, OWNER)
        return replace(self.c, creator=signer)

    def focus(self, **changes):
        token = replace(self.c, quote_full=True, quote_status="verified", quote_pool=self.c.pair,
                        quote_mint_in_scope=NEW, dev_status=creator.PUMP_SHARING)
        creator.focus_review(self.client, replace(token, **changes))

    async def test_near_pass_recheck_waits_for_a_verified_inflight_lookup_then_consumes_once(self):
        self.delay = asyncio.Event()
        await creator.observe_launch(self.client, self.c, self.provider)
        self.focus()
        scope = next(iter(self.state.origins))
        deadline = self.state.origin_focus[scope]
        self.assertTrue(0 < deadline - time.monotonic() <= 90)
        self.assertFalse(creator.origin_rechecks(self.client))
        self.delay.set()
        await asyncio.gather(*self.state.jobs.values())
        self.focus()
        self.assertEqual(self.state.origin_focus[scope], deadline)
        key = self.c.mint, self.c.pair
        self.assertEqual(creator.origin_rechecks(self.client), (key,))
        # Existing issuer work on this token always wins. No new slot.
        self.state.rechecks[key] = (time.monotonic() + 30, 3)
        self.assertFalse(creator.origin_rechecks(self.client))
        self.assertEqual(creator.creator_rechecks(self.client, foreground=True), (key,))
        self.state.rechecks.clear()
        creator.claim_rechecks(self.client, [replace(self.c, pair=address(21))])
        self.assertEqual(creator.origin_rechecks(self.client), (key,))
        creator.claim_rechecks(self.client, [self.c])
        self.focus()
        self.assertFalse(creator.origin_rechecks(self.client))
        self.assertFalse(self.state.rechecks or self.state.retried)
        self.assertEqual(self.state.origin_focus[scope], 0)

    async def test_no_recheck_on_stale_mismatched_or_incomplete_evidence(self):
        await self.resolve()
        for invalid in ({"pair": address(22)}, {"quote_pool": OLD}, {"seller_wallets": 0},
                        {"quote_full": False}, {"creator": OWNER}, {"dev_rugs": 1},
                        {"token_program": TOKEN_PROGRAM}, {"audit_at": time.time() - 620}):
            self.focus(**invalid)
            self.assertFalse(self.state.origin_focus)
        self.focus()
        scope, (until, proof) = next(iter(self.state.origins.items()))
        for bound in (None, replace(proof, scope=(OLD, *scope[1:]))):
            self.state.origins[scope] = until, bound
            self.assertFalse(creator.origin_rechecks(self.client))
        self.state.origins[scope] = until, proof
        self.assertTrue(creator.origin_rechecks(self.client))
        self.state.origin_focus[scope] = time.monotonic() - 1
        self.focus()
        self.assertFalse(creator.origin_rechecks(self.client))
        self.state.origin_focus[scope] = time.monotonic() + 30
        creator.public_history(self.client, idle=False)
        creator.public_history(self.client, idle=True)
        self.focus()
        self.assertFalse(creator.origin_rechecks(self.client))
        self.state.origins[scope] = time.monotonic() - 1, proof
        self.state.prune()
        self.assertFalse(self.state.origin_focus)

    async def test_origin_expiry_invalidates_clearance_but_preserves_observed_history(self):
        bound = await self.resolve()
        self.assertIsNotNone((await creator.observe_launch(self.client, bound, self.provider)).dev_at)
        scope, (_, proof) = next(iter(self.state.origins.items()))
        self.state.origins[scope] = time.monotonic() - 1, proof
        self.state.prune()
        self.assertIsNotNone(creator._observed(self.state, OWNER, (sig(2), 2)))
        self.assertFalse(creator.resolved_creator(self.client, self.c, self.provider))
        self.assertIsNone((await creator.observe_launch(self.client, bound, self.provider)).dev_at)
        # A new discovery cannot reuse the earlier parsed launch for proof.
        # It must recheck just this transaction in the same verified page.
        self.state.next_origin = 0
        self.requests.clear()
        await self.first()
        self.assertIsNone(creator._observed(self.state, OWNER, (sig(2), 2)))
        self.assertIsNotNone(creator._observed(self.state, OWNER, (sig(1), 1)))
        again = await creator.observe_launch(self.client, bound, self.provider)
        self.assertTrue(dev_complete(again, time.time()), again.dev_status)
        self.assertEqual(self.requests, [LEAD, sig(2), sig(2)])

    async def test_two_fresh_inspections_full_history_and_market_corroboration(self):
        bound = await self.resolve()
        checked = await creator.observe_launch(self.client, bound, self.provider)
        self.assertTrue(dev_complete(checked, time.time()), checked.dev_status)
        self.assertEqual((checked.dev_rugs, checked.dev_dumps, checked.dev_prior_launches), (0, 0, 1))
        self.assertEqual(checked.creator, OWNER)
        self.assertIn(creator._ORIGIN_NOTE, checked.notes)
        self.assertEqual(self.requests.count(sig(2)), 2)
        self.assertIn(OWNER, self.requests)
        self.assertIn(sig(1), self.requests)
        self.assertEqual([r.url.host for r in self.logs if r.method == "GET"],
                         ["api.rugcheck.xyz", "api.dexscreener.com"])

    async def test_no_lead_during_paid_busy_paused_or_invalid_markets(self):
        for idle in (False, True):
            creator.public_history(self.client, idle=idle)
            for change in ([{}] if not idle else [
                    {"pair": address(19)}, {"token_program": TOKEN_PROGRAM},
                    {"dex_id": "raydium"}, {"flow_at": None}, {"seller_wallets": 0},
                    {"dev_rugs": 1}, {"contract_safe": False}]):
                checked = await creator.observe_launch(self.client, replace(self.c, **change), self.provider)
                self.assertIsNone(checked.dev_at)
                self.assertFalse(self.state.jobs)
        with patch.object(creator, "getenv", {"CREATOR_RPC_URL": "https://unused.invalid"}.get):
            await creator.observe_launch(self.client, self.c, self.provider)
        self.state.calls["rpc"] = [time.monotonic()] * (creator._RPC_PER_MINUTE - 5)
        await creator.observe_launch(self.client, self.c, self.provider)
        self.assertFalse(self.requests or self.state.jobs)

    async def test_discovery_is_deduplicated_and_stops_when_wallet_becomes_busy(self):
        self.delay = asyncio.Event()
        await creator.observe_launch(self.client, self.c, self.provider)
        await asyncio.sleep(0)
        await creator.observe_launch(self.client, self.c, self.provider)
        self.assertEqual(len(self.state.jobs), 1)
        self.assertEqual(self.requests, [LEAD])
        creator.public_history(self.client, idle=False)
        self.delay.set()
        await asyncio.gather(*self.state.jobs.values())
        self.assertEqual(self.requests, [LEAD])
        self.assertFalse(creator.resolved_creator(self.client, self.c, self.provider))

    async def test_rate_limit_never_earns_identity_or_immediate_retry(self):
        self.discovery_code = 429
        await self.first()
        self.focus()
        self.assertFalse(creator.origin_rechecks(self.client))
        await creator.observe_launch(self.client, self.c, self.provider)
        self.assertEqual(self.requests, [LEAD])
        self.assertFalse(self.state.jobs or creator.resolved_creator(self.client, self.c, self.provider))

    async def test_truncated_or_ambiguous_pages_malformed_rows_and_wrong_transaction(self):
        good = self.leads[0]
        bad = [[], [good] * launch.PAGE, [good, dict(good, signature=sig(8))],
               [dict(good, confirmationStatus="confirmed")], [dict(good, blockTime=self.stamp - 301)],
               [dict(good, blockTime=None)], [dict(good, slot=True)],
               [dict(good, err="AccountNotFound")], [dict(good, signature=sig(7))],
               [dict(good, slot=4)], [dict(good, blockTime=self.stamp - 1)]]
        for rows in bad:
            with self.subTest(rows=len(rows)):
                self.leads = rows
                self.requests.clear()
                self.state.calls.clear()
                self.state.next_origin = 0
                self.state.origins.clear()
                if rows and rows[0].get("signature") == sig(7):
                    self.events[sig(7)] = self.tx
                await self.first()
                self.assertFalse(creator.resolved_creator(self.client, self.c, self.provider))

    async def test_forged_relabel_wrong_scope_and_stale_proof_are_refused(self):
        forged = replace(self.c, creator=OWNER)
        self.assertIsNone((await creator.observe_launch(self.client, forged, self.provider)).dev_at)
        self.assertFalse(self.requests or self.state.jobs)
        await self.resolve()
        for candidate, doc in (
            (replace(self.c, mint=OLD), self.provider),
            (replace(self.c, pair=address(19)), self.provider),
            (replace(self.c, quote_mint=USDC, pair=_pool(USDC)), self.provider),
            (replace(self.c, creator=address(9)), self.provider),
            (self.c, dict(self.provider, creator=address(9))),
            (self.c, dict(self.provider, tokenProgram=TOKEN_PROGRAM)),
            (self.c, dict(self.provider, detectedAt="different")),
            (replace(self.c, audit_at=time.time() - 700), self.provider),
        ):
            self.assertFalse(creator.resolved_creator(self.client, candidate, doc))
        key, (_, proof) = next(iter(self.state.origins.items()))
        self.state.origins[key] = time.monotonic() - 1, proof
        self.assertFalse(creator.resolved_creator(self.client, self.c, self.provider))
        checked = await creator.observe_launch(self.client, forged, self.provider)
        self.assertIsNone(checked.dev_at)

    async def test_cursor_and_tx_must_match_the_same_launch_not_a_lookalike(self):
        bound = await self.resolve()
        replacement = copy.deepcopy(self.tx)
        replacement["transaction"]["signatures"][0] = sig(29)
        self.events[sig(29)] = replacement
        self.signatures[0] = dict(listing(2), signature=sig(29))
        result = await creator.observe_launch(self.client, bound, self.provider)
        self.assertIsNone(result.dev_at)
        self.assertIn("expired", result.dev_status)

    async def test_history_revalidates_the_exact_pump_role(self):
        bound = await self.resolve()
        self.events[sig(2)]["transaction"]["message"]["instructions"][0]["data"] = _args(address(9))
        result = await creator.observe_launch(self.client, bound, self.provider)
        self.assertIsNone(result.dev_at)
        self.assertIn("malformed", result.dev_status)

    async def test_cache_cannot_hide_prior_issues_or_create_a_prior_mint(self):
        bound = await self.resolve()
        self.signatures = [listing(2)]
        checked = await creator.observe_launch(self.client, bound, self.provider)
        self.assertIsNone(checked.dev_at)
        self.assertIn("fewer than two", checked.dev_status)
        self.assertIsNone(checked.dev_prior_launches)

    async def test_issuer_report_warning_survives_rebinding_and_restart(self):
        bound = await self.resolve()
        self.reports[OLD]["rugged"] = True
        rejected = await creator.observe_launch(self.client, bound, self.provider)
        self.assertEqual(rejected.dev_rugs, 1)
        self.assertIsNone(rejected.dev_at)
        self.state.summaries.clear()
        self.reports[OLD]["rugged"] = False
        rejected = await creator.observe_launch(self.client, bound, self.provider)
        self.assertEqual(rejected.dev_rugs, 1)
        self.assertIsNone(rejected.dev_at)

    async def test_stale_binding_mid_vote_cannot_fall_back_to_unbound_history(self):
        bound = await self.resolve()
        real = creator._active_markets

        async def forget(*args):
            answer = await real(*args)
            self.state.origins.clear()
            return answer

        with patch.object(creator, "_active_markets", forget):
            result = await creator.observe_launch(self.client, bound, self.provider)
        self.assertIsNone(result.dev_at)
        self.assertIn("expired", result.dev_status)

    async def test_index_never_reassigns_an_owner_or_uses_stored_association_as_proof(self):
        detected = self.stamp
        creator._index(FEE, NEW, detected, False, True, signer=OWNER)
        with self.assertRaises(creator._CreatorConflict):
            creator._index(OWNER, NEW, detected, False, False)
        with self.assertRaises(creator._CreatorConflict):
            creator._index(FEE, NEW, detected, False, False, signer=address(9))
        self.assertFalse(creator.resolved_creator(self.client, self.c, self.provider))
        rows = creator._index(OWNER, OLD, detected + 100, False, False)
        self.assertIn((NEW, 0, 1), rows)

    async def test_end_to_end_tape_rebinds_only_next_ballot_and_preserves_either_sale(self):
        rows = []
        for i in range(6):
            amount = -350 if i == 0 else 20
            wallet = OWNER if i == 0 else address(40 + i)
            rows.append(trade(41 + i, wallet, amount,
                              block_timestamp=datetime.fromtimestamp(time.time() - 1, UTC).isoformat(),
                              from_token_address=NEW if i == 0 else WSOL,
                              to_token_address=WSOL if i == 0 else NEW))
        async def tape(*_args, **_kw):
            return rows, "ok"
        with patch.object(evidence, "_fetch", tape):
            first = await evidence.enrich(self.client, self.c, self.provider)
            self.assertEqual(first.creator, FEE)
            self.assertIsNone(first.dev_at)
            self.assertTrue(self.state.jobs)
            await asyncio.gather(*self.state.jobs.values())
            second = await evidence.enrich(self.client, self.c, self.provider)
            self.assertEqual(second.creator, OWNER)
            self.assertEqual(second.dev_dumps, 1)
            self.assertEqual(second.seller_wallets, 0)
            self.assertIsNone(second.dev_at)
            self.assertNotIn(OWNER, self.requests)
