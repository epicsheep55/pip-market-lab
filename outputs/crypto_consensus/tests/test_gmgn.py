"""Offline-only coverage of GMGN query scope, integration, limits and failure behavior."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import unittest
import uuid
from dataclasses import replace
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature

from core.models import Candidate
from data import gmgn

MINT, OTHER, DEV, POOL, THIRD = [str(Pubkey.from_bytes(bytes([i]) * 32)) for i in range(1, 6)]
NOW = 1_800_000_000
BIRTH = NOW - 1200
OLDER = BIRTH - 600
DUMMY = "local-unit-test-key"
TOKEN = "/v1/token/info"
LAUNCHES = "/v1/user/created_tokens"
ACTIVITY = "/v1/user/wallet_activity"


class GmgnNetworkScope(unittest.IsolatedAsyncioTestCase):
    async def test_ipv4_applies_to_gmgn_only(self):
        calls = []
        def local(request):
            calls.append(request.url.host)
            return httpx.Response(200)
        with patch.object(gmgn.httpx, "AsyncHTTPTransport",
                          return_value=httpx.MockTransport(local)) as ipv4:
            async with gmgn.market_client() as client:
                ipv4.assert_called_once_with(local_address="0.0.0.0", trust_env=False)
                await client.get("https://openapi.gmgn.ai/v1/token/info")
                self.assertEqual(calls, ["openapi.gmgn.ai"])
                # Inspect routing only. No other requests reach the network.
                for url in ("http://openapi.gmgn.ai", "https://api.jup.ag",
                            "https://openapi.gmgn.ai.invalid"):
                    self.assertIsNot(client._transport_for_url(httpx.URL(url)), ipv4.return_value)

    async def test_injected_transport_owns_all_destinations(self):
        calls = []
        def local(request):
            calls.append(request.url.host)
            return httpx.Response(200)
        with patch.object(gmgn.httpx, "AsyncHTTPTransport", side_effect=AssertionError):
            async with gmgn.market_client(httpx.MockTransport(local)) as client:
                await client.get("https://openapi.gmgn.ai/v1/token/info")
                await client.get("https://api.jup.ag/")
                self.assertEqual(calls, ["openapi.gmgn.ai", "api.jup.ag"])


def event(number=1, usd="250", mint=MINT, stamp=NOW - 2, **extra):
    return {
        "tx_hash": str(Signature.from_bytes(bytes([number]) * 64)),
        "event_type": "sell", "timestamp": stamp, "cost_usd": usd,
        "token": {"address": mint, "symbol": "UNTRUSTED"}, **extra
    }


def launch(mint, started):
    return {"chain": "sol", "token_address": mint, "create_timestamp": started}


class QueryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {
            "ENABLE_GMGN": "true", "GMGN_API_KEY": DUMMY, "GMGN_MAX_REQUESTS_PER_MINUTE": "18"}))
        self.t = NOW
        self.enterContext(patch.object(gmgn, "time", SimpleNamespace(
            time=lambda: self.t, monotonic=lambda: self.t)))
        # Skip real pacing in fixture tests. One test checks production pacing separately.
        self.enterContext(patch.object(gmgn, "_WEIGHT_RATE", 10**12))
        self.c = Candidate(MINT, "TEST", 1, NOW, creator=DEV, pair=POOL)
        self.responses = {
            TOKEN: {"address": MINT, "chain": "sol", "creation_timestamp": BIRTH,
                    "biggest_pool_address": POOL, "holder_count": 212,
                    "wallet_tags_stat": {"smart_wallets": 2, "whale_wallets": 3},
                    "dev": {"creator_address": DEV, "creator_open_count": 1},
                    "symbol": "UNTRUSTED", "link": {"description": DUMMY}},
            LAUNCHES: {"creator_ath_info": {"creator": DEV}, "inner_count": 1, "open_count": 1,
                       "tokens": [launch(MINT, BIRTH), launch(OTHER, OLDER)]},
            ACTIVITY: {"activities": [], "next": ""},
        }
        self.calls = []
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.MockTransport(self.route), follow_redirects=True, trust_env=False,
            headers={"Authorization": "Bearer unrelated", "X-Extra": "unrelated"},
            params={"test": "unrelated"}, cookies={"unrelated": "cookie"}))

    def route(self, request):
        self.calls.append(request)
        response = self.responses.get(request.url.path)
        if isinstance(response, BaseException):
            raise response
        if isinstance(response, httpx.Response):
            return response
        return httpx.Response(200, json={"code": 0, "data": response})

    async def lookup(self):
        return await gmgn.gmgn_lookup(self.client, MINT, DEV, POOL)

    async def enrich(self, **kwargs):
        return await gmgn.enrich_gmgn(self.client, replace(self.c, **kwargs))

    def verifier(self, function):
        fake = SimpleNamespace(verify_history=AsyncMock(side_effect=function))
        self.enterContext(patch.dict(sys.modules, {"data.creator": fake}))
        return fake.verify_history

    async def test_strict_allowlist_header_isolation_and_sanitization(self):
        got = await self.lookup()
        self.assertEqual([r.url.path for r in self.calls], [TOKEN, LAUNCHES, ACTIVITY])
        ids = set()
        for request in self.calls:
            self.assertEqual((request.method, request.url.scheme, request.url.host),
                             ("GET", "https", "openapi.gmgn.ai"))
            self.assertFalse(request.content)
            self.assertEqual(request.headers["X-APIKEY"], DUMMY)
            for name in ("X-Signature", "Authorization", "Cookie", "X-Extra"):
                self.assertNotIn(name, request.headers)
            self.assertNotIn(DUMMY, str(request.url))
            params = dict(request.url.params)
            self.assertEqual(params.pop("chain"), "sol")
            self.assertEqual(params.pop("timestamp"), str(NOW))
            uid = uuid.UUID(params.pop("client_id"))
            self.assertEqual(uid.version, 4)
            ids.add(uid)
            expected = {"address": MINT} if request.url.path == TOKEN else {"wallet_address": DEV}
            if request.url.path == ACTIVITY:
                expected.update({"type": "sell", "limit": "20"})
            self.assertEqual(params, expected)
        self.assertEqual(len(ids), 3)
        self.assertNotIn("X-APIKEY", self.client.headers)
        self.assertEqual(got["status"], "sampled")
        self.assertEqual(got["coverage"]["creator"], "matched")
        self.assertEqual(got["coverage"]["pool"], "matched")
        self.assertEqual((got["holder_count"], got["smart_wallets"], got["whale_wallets"]),
                         (212, 2, 3))
        self.assertEqual(got["prior_mints"], [OTHER])
        self.assertTrue(got["complete_list"])
        self.assertIsNone(got["sell_flags"])
        self.assertIsNone(got["recent_sell_usd"])
        self.assertNotIn(DUMMY, json.dumps(got) + gmgn.gmgn_status(self.client))
        self.assertNotIn("UNTRUSTED", json.dumps(got))
        self.assertIn("3 of 18", gmgn.gmgn_status(self.client))

    async def test_no_implicit_opt_in_or_live_io_for_mocks(self):
        with patch.dict(os.environ, ENABLE_GMGN="false"):
            self.assertEqual(await self.enrich(), self.c)
            self.assertEqual((await self.lookup())["status"], "off")
        with patch.dict(os.environ, GMGN_API_KEY=""):
            self.assertEqual((await self.lookup())["status"], "query key needed")
            self.assertIn("query key needed", (await self.enrich()).notes[-1])
        for key in ("x", "a key with spaces", "key\ninjection", "x" * 513,
                    "0x" + "1" * 64, "PRIVATEtest", "A" * 88, "[12345678]"):
            with patch.dict(os.environ, GMGN_API_KEY=key):
                self.assertEqual((await self.lookup())["status"], "invalid query key")
        for cap in ("0", "31", "-3", "nan", "0.5", " ", "9" * 900):
            with patch.dict(os.environ, GMGN_MAX_REQUESTS_PER_MINUTE=cap):
                self.assertEqual((await self.lookup())["status"], "invalid minute cap")
        self.assertEqual((await self.enrich(source="mock")).notes, ())
        self.assertEqual((await self.enrich(observed_at=NOW - 180)).notes, ())
        self.assertEqual((await self.enrich(observed_at=NOW + 1)).notes, ())
        self.assertFalse(self.calls)

    async def test_invalid_address_never_sent(self):
        for invalid in ("0" * 44, "mint", "http://example.com", "1" * 44, "x" * 80, None, [], 7):
            for args in ((invalid, DEV, POOL), (MINT, invalid, POOL), (MINT, DEV, invalid)):
                got = await gmgn.gmgn_lookup(self.client, *args)
                self.assertEqual(got["status"], "invalid Solana address")
        self.assertFalse(self.calls)

    async def test_mint_creator_and_chain_must_match_before_wallet_lookup(self):
        for fields, label in (({"address": OTHER}, "mint mismatch"),
                              ({"chain": "eth"}, "chain mismatch"),
                              ({"dev": {"creator_address": OTHER}}, "creator mismatch"),
                              ({"dev": {"creator_address": "UNTRUSTED"}}, "missing creator")):
            with patch.dict(self.responses[TOKEN], fields):
                self.assertEqual((await self.lookup())["status"], label)
        self.assertEqual([r.url.path for r in self.calls], [TOKEN] * 4)

    async def test_creator_dispute_revokes_clean_but_retains_adverse_history(self):
        self.responses[TOKEN]["dev"]["creator_address"] = OTHER
        c = await self.enrich(dev_rugs=0, dev_dumps=0)
        self.assertEqual((c.dev_rugs, c.dev_dumps), (None, None))
        c = await self.enrich(dev_rugs=2, dev_dumps=1)
        self.assertEqual((c.dev_rugs, c.dev_dumps), (2, 1))
        self.assertIn("creator mismatch", c.notes[-1])

    async def test_unknown_creator_remains_unverified_and_labels_never_become_flow(self):
        self.responses[TOKEN]["biggest_pool_address"] = OTHER
        self.responses[ACTIVITY]["activities"] = [event()]
        verify = self.verifier(None)
        c = await self.enrich(creator="")
        self.assertEqual(c.creator, "")
        self.assertIn("different primary pool", c.notes[-1])
        self.assertIn("3 whale holders", c.notes[-1])
        self.assertIsNone(c.whale_wallets)
        self.assertIsNone(c.whale_net_usd)
        self.assertIsNone(c.dev_rugs)
        self.assertIsNone(c.dev_dumps)
        verify.assert_not_awaited()

    async def test_distinct_recent_sales_and_early_prior_sales_are_adverse(self):
        self.responses[ACTIVITY]["activities"] = [
            event(1, "125.01"), event(1, "125.01"), event(2, "124.99"),
            event(3, "500", OTHER, OLDER + 120)]
        got = await self.lookup()
        self.assertEqual((got["matched_sales"], got["sell_flags"], got["recent_sell_usd"]),
                         (3, 2, 250.0))
        self.verifier(TimeoutError())
        c = await self.enrich(whale_net_usd=123, whale_wallets=7)
        self.assertEqual((c.whale_net_usd, c.whale_wallets), (123, 7))
        self.assertEqual(c.dev_dumps, 2)
        self.assertIsNone(c.dev_rugs)
        self.assertEqual((await self.enrich(dev_dumps=5)).dev_dumps, 5)

    async def test_missing_or_irrelevant_sales_never_create_flags_or_clean_history(self):
        self.responses[ACTIVITY]["activities"] = [
            event(1, "249.99"), event(1, "249.99"), event(2, "nan"),
            event(3, True), event(4, "1e999"), event(5, "-250"),
            event(6, "1000", event_type="transferOut"), event(7, chain="eth"),
            event(8, stamp=NOW + 1), event(9, stamp=NOW - 301),
            event(10, wallet_address=OTHER), event(11, tx_hash="bogus"),
            event(12, mint=THIRD), event(13, mint=OTHER, stamp=OLDER + 301),
            event(14, mint=OTHER, stamp=OLDER - 1),
            event(15, None, quote_amount="5000"), {}, None]
        got = await self.lookup()
        self.assertEqual(got["recent_sell_usd"], 249.99)
        self.assertEqual(got["matched_sales"], 1)
        self.assertIsNone(got["sell_flags"])
        self.verifier(OSError())
        c = await self.enrich()
        self.assertIsNone(c.dev_dumps)
        self.assertIsNone(c.dev_rugs)
        self.assertIn("unavailable", c.notes[-1])

    async def test_creator_list_without_sale_proof_is_not_a_clean_record(self):
        self.responses[TOKEN]["rug_ratio"] = 0
        self.responses[TOKEN]["dev"]["creator_token_status"] = "creator_close"
        self.responses[LAUNCHES]["tokens"][1]["rugged"] = False
        self.responses[LAUNCHES]["tokens"][1]["dumped"] = False
        self.verifier(lambda _, c, *args, **kwargs: c)
        c = await self.enrich()
        self.assertIsNone(c.dev_rugs)
        self.assertIsNone(c.dev_dumps)

    async def test_independent_verifier_only_with_valid_prior_mints(self):
        def checked(client, candidate, prior, complete):
            self.assertIs(client, self.client)
            self.assertEqual(prior, [OTHER])
            self.assertTrue(complete)
            return replace(candidate, dev_dumps=0, dev_rugs=0, notes=(*candidate.notes, "corroborated"))
        verify = self.verifier(checked)
        c = await self.enrich()
        self.assertEqual((c.dev_rugs, c.dev_dumps), (0, 0))
        self.assertEqual(c.notes[-1], "corroborated")
        verify.assert_awaited_once()
        c = await self.enrich(dev_rugs=1)
        self.assertEqual(c.dev_rugs, 1)

    async def test_matched_launch_reaches_actual_verifier_without_credential(self):
        from data import creator
        self.responses[f"/v1/tokens/{OTHER}/report"] = httpx.Response(200, json={
            "mint": OTHER, "creator": DEV, "rugged": True,
            "tokenProgram": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"})
        with patch.object(creator, "time", gmgn.time):
            c = await self.enrich(audit_at=NOW)
        self.assertEqual(c.dev_rugs, 1)
        self.assertIsNone(c.dev_dumps)
        request = self.calls[-1]
        self.assertEqual(request.url.host, "api.rugcheck.xyz")
        self.assertNotIn("X-APIKEY", request.headers)
        self.assertNotIn(DUMMY, str(request.url))

    async def test_sale_alert_reaches_veto_even_with_ten_yes(self):
        from core.portfolio import Portfolio
        from core.voting_engine import VotingEngine
        from data.mock import strong
        self.responses[ACTIVITY]["activities"] = [event()]
        self.verifier(TimeoutError())
        token = strong(NOW, mint=MINT, pair=POOL, creator=DEV, source="live")
        checked = await gmgn.enrich_gmgn(self.client, token)
        account = Portfolio(None, "mock")
        account.mark({MINT: token.price}, NOW, NOW)
        result, _ = await VotingEngine().evaluate(checked, account.snapshot(), NOW)
        self.assertEqual((result.yes, result.vetoes, result.approved), (10, ("RUG_GUARD",), False))
        self.assertEqual(result.faults, ())
        self.assertEqual({v["agent"] for v in result.votes if v["vote"] == "NO"},
                         {"RUG_GUARD", "DEV_WATCHER"})

    async def test_verification_timeout_keeps_sale_veto(self):
        self.responses[ACTIVITY]["activities"] = [event()]
        async def slow(*args, **kwargs):
            await asyncio.sleep(5)
        self.verifier(slow)
        with patch.object(gmgn, "_TOTAL_SECONDS", .01):
            c = await self.enrich()
        self.assertEqual(c.dev_dumps, 1)
        self.assertIn("history unavailable", c.notes[-1])

    async def test_invalid_launch_joins_never_call_verifier(self):
        verify = self.verifier(None)
        for changes in (
            {"tokens": [launch(OTHER, OLDER)]},
            {"creator_ath_info": {"creator": OTHER}},
            {"tokens": [launch(MINT, BIRTH), launch(OTHER, OLDER), launch(OTHER, OLDER)]},
            {"tokens": [launch(MINT, BIRTH), dict(launch(OTHER, OLDER), chain="eth")]},
            {"tokens": [launch(MINT, BIRTH + 1), launch(OTHER, OLDER)]},
            {"tokens": [launch(MINT, BIRTH), launch(OTHER, BIRTH + 2)]},
        ):
            with patch.dict(self.responses[LAUNCHES], changes):
                c = await self.enrich()
                self.assertIsNone(c.dev_rugs)
                self.assertIsNone(c.dev_dumps)
        verify.assert_not_awaited()

    async def test_truncation_limits_to_three_mints_and_never_marks_clean(self):
        def checked(client, candidate, prior, complete):
            self.assertFalse(complete)
            self.assertEqual(len(prior), 3)
            self.assertEqual(prior[:2], [OTHER, THIRD])
            return replace(candidate, dev_dumps=0, dev_rugs=1)
        verify = self.verifier(checked)
        data = self.responses[LAUNCHES]
        data["tokens"].extend([launch(THIRD, OLDER - 1)] + [
            launch(str(Pubkey.from_bytes(bytes([i])*32)), OLDER - i)
            for i in range(6, 10)])
        data["inner_count"] = 500
        c = await self.enrich()
        verify.assert_awaited_once()
        self.assertIsNone(c.dev_dumps)
        self.assertEqual(c.dev_rugs, 1)
        self.assertNotIn(MINT, verify.await_args.args[2])

    async def test_adverse_flag_survives_outage_without_renewal(self):
        self.verifier(TimeoutError())
        self.responses[ACTIVITY]["activities"] = [event()]
        self.assertEqual((await self.enrich()).dev_dumps, 1)
        self.t += 180
        self.responses[TOKEN] = httpx.ConnectError("UNTRUSTED " + DUMMY)
        c = await self.enrich(observed_at=self.t)
        self.assertEqual(c.dev_dumps, 1)
        self.assertNotIn(DUMMY, str(c))
        self.assertIsNone((await self.enrich(creator=OTHER, observed_at=self.t)).dev_dumps)
        self.t += 121
        c = await self.enrich(observed_at=self.t)
        self.assertIsNone(c.dev_dumps)

    async def test_redirections_and_failed_auth_never_leak(self):
        for status in (301, 302, 307, 401, 403, 451):
            self.responses[TOKEN] = httpx.Response(status, headers={"Location": "https://example.org"},
                                                   json={"message": DUMMY})
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.route),
                                         follow_redirects=True, trust_env=False) as client:
                first = await gmgn.gmgn_lookup(client, MINT)
                self.t += 1
                second = await gmgn.gmgn_lookup(client, MINT)
                self.assertNotIn(DUMMY, str(first) + str(second))
                self.assertIsNone(first["creator"])
                self.assertEqual(second["status"], first["status"])
                if status in (401, 403, 451):
                    self.t += 1000
                    self.assertEqual((await gmgn.gmgn_lookup(client, MINT))["status"], "access denied")
        self.assertEqual(len(self.calls), 6)
        self.assertTrue(all(r.url.host == "openapi.gmgn.ai" for r in self.calls))

    async def test_rate_limit_uses_longest_safe_reset_without_retries(self):
        self.responses[TOKEN] = httpx.Response(
            429, headers={"X-RateLimit-Reset": str(NOW + 30),
                          "Retry-After": formatdate(NOW + 60, usegmt=True)},
            json={"error": "RATE_LIMIT_BANNED", "reset_at": NOW + 90, "message": DUMMY})
        self.assertEqual((await self.lookup())["status"], "rate limited")
        self.t += 90
        self.assertEqual((await self.lookup())["status"], "rate limited")
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn(DUMMY, gmgn.gmgn_status(self.client))
        self.t += 1
        self.responses[TOKEN] = httpx.Response(401)
        self.assertEqual((await self.lookup())["status"], "access denied")
        self.assertEqual(len(self.calls), 2)

    async def test_rotated_key_restores_access_without_bypassing_regional_limits(self):
        with patch.dict(self.responses, {TOKEN: httpx.Response(401)}):
            self.assertEqual((await self.lookup())["status"], "access denied")
        self.assertNotIn(DUMMY, repr(gmgn._budgets[self.client]))
        with patch.dict(os.environ, GMGN_API_KEY="different-test-credential"):
            self.assertEqual((await self.lookup())["status"], "sampled")
            self.responses[TOKEN] = httpx.Response(451)
            self.assertEqual((await self.lookup())["status"], "access denied")
        self.assertEqual((await self.lookup())["status"], "access denied")
        self.assertEqual(len(self.calls), 5)

    async def test_bad_envelopes_and_body_limit(self):
        for content in (
            b"[]", b"{}", b"{", b'{"code":0,"code":1,"data":{}}',
            b'{"code":false,"data":{}}', b'{"code":"0","data":{}}',
            b'{"code":0,"data":[]}', b'{"code":0,"data":{}}' + b" " * gmgn._MAX_BYTES,
        ):
            self.responses[TOKEN] = httpx.Response(200, content=content)
            got = await self.lookup()
            self.assertEqual(got["status"], "invalid response")
            self.assertIsNone(got["mint"])
            self.t += 61

    async def test_stale_cached_responses_are_unusable(self):
        payload = {"code": 0, "data": self.responses[TOKEN]}
        for headers in ({"Age": "121"}, {"Age": "-1"}, {"Date": "invalid"},
                        {"Date": formatdate(NOW - 300, usegmt=True)},
                        {"Date": formatdate(NOW + 999, usegmt=True)}):
            self.responses[TOKEN] = httpx.Response(200, json=payload, headers=headers)
            got = await self.lookup()
            self.assertEqual(got["status"], "stale response")
            self.assertIsNone(got["creator"])
            self.t += 61

    async def test_sales_error_leaves_partial_coverage_and_existing_adverse_flags(self):
        self.responses[ACTIVITY] = httpx.Response(429, headers={"Retry-After": "1"})
        got = await self.lookup()
        self.assertEqual(got["status"], "rate limited")
        self.assertEqual(got["coverage"]["sales"], "missing")
        self.assertEqual(got["coverage"]["launches"], "full list")
        self.assertIsNone(got["sell_flags"])
        self.assertEqual((await self.enrich(dev_dumps=2)).dev_dumps, 2)

    async def test_retryable_errors_do_not_defeat_budget_or_leak_body(self):
        self.responses[TOKEN] = httpx.ReadTimeout(DUMMY)
        result = await self.lookup()
        self.assertNotIn(DUMMY, str(result))
        self.assertEqual(result["status"], "provider unavailable")
        self.t += 5
        await self.lookup()
        self.assertEqual(len(self.calls), 1)

    async def test_rolling_request_cap_even_with_concurrent_candidates(self):
        with patch.dict(os.environ, GMGN_MAX_REQUESTS_PER_MINUTE="2"):
            await asyncio.gather(*(self.lookup() for _ in range(9)))
            self.assertEqual(len(self.calls), 2)
            self.assertEqual((await self.lookup())["status"], "local minute cap")
            self.t += 59
            await self.lookup()
            self.assertEqual(len(self.calls), 2)
            self.t += 1
            await self.lookup()
            self.assertEqual(len(self.calls), 4)

    async def test_weighted_pacing(self):
        waits = []
        async def advance(delay):
            waits.append(delay)
            self.t += delay
        with patch.object(gmgn, "_WEIGHT_RATE", 5), patch.object(gmgn.asyncio, "sleep", advance):
            await self.lookup()
            await self.lookup()
        self.assertEqual([round(d, 1) for d in waits], [0.2, 0.4, 0.6, 0.2, 0.4])

    async def test_cancellation_propagates_without_retries(self):
        self.responses[TOKEN] = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.lookup()
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
