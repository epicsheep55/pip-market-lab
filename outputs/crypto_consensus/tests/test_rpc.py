"""Read-only RPC behavior on synthetic messages. No network required."""
import asyncio
import json
import os
import unittest
from dataclasses import replace
from unittest.mock import patch

import httpx

from core.models import Candidate
from data import rpc


MINT = "2" * 43
URL = "https://example.invalid/path?secret=must-not-appear"
TOKEN = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


class TestRpc(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cfg = patch.dict(os.environ, {"SOLANA_RPC_URL": URL})
        self.cfg.start()
        self.addCleanup(self.cfg.stop)
        self.cool = patch.object(rpc, "_COOLDOWN", {})
        self.cool.start()
        self.addCleanup(self.cool.stop)
        self.c = Candidate(MINT, "TEST", 1, 100, contract_safe=True, mint_disabled=True,
                           freeze_disabled=True, largest_pct=6, top10_pct=25, audit_at=95)
        self.info = {"mintAuthority": None, "freezeAuthority": None,
                     "supply": "10000", "isInitialized": True, "decimals": 2}
        self.account = {"owner": TOKEN, "executable": False, "data": {
            "program": "spl-token", "parsed": {"type": "mint", "info": self.info}}}
        self.supply = {"amount": "10000", "decimals": 2}
        self.rows = [{"address": "3" * 42 + ch, "decimals": 2, "amount": "300"}
                     for ch in "ABCDEFGHJKLMNPQRSTUV"]
        self.rows[-1]["amount"] = "500"
        self.values = {"getAccountInfo": self.account, "getTokenSupply": self.supply,
                       "getTokenLargestAccounts": self.rows}
        self.calls = []

    def response(self, request, **changes):
        body = json.loads(request.content)
        self.calls.append(body)
        method = body["method"]
        self.assertEqual(request.method, "POST")
        self.assertEqual(body["params"][0], MINT)
        self.assertEqual(body["params"][1]["commitment"], "finalized")
        self.assertIn(method, self.values)
        if method == "getAccountInfo":
            self.assertEqual(body["params"][1]["encoding"], "jsonParsed")
        result = {"context": {"slot": 100}, "value": self.values[method]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"],
                                         "result": result, **changes})

    async def check(self, candidate=None, handler=None):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler or self.response),
                                     follow_redirects=True) as client:
            out = await rpc.cross_check(client, candidate or self.c)
            self.assertNotIn("must-not-appear", repr(out))
            return out

    async def test_opt_in_only_and_offline_never_calls(self):
        demo = replace(self.c, source="mock")
        self.assertIs(await self.check(demo), demo)
        os.environ.pop("SOLANA_RPC_URL")
        self.assertIs(await self.check(), self.c)
        self.assertFalse(self.calls)

    async def test_stricter_concentration_from_each_source(self):
        out = await self.check()
        self.assertTrue(out.contract_safe)
        self.assertEqual((out.largest_pct, out.top10_pct), (6, 32))
        self.assertEqual([r["method"] for r in self.calls], list(self.values))
        self.assertEqual(out.audit_at, self.c.audit_at)
        self.rows[-1]["amount"] = "1200"
        out = await self.check(replace(self.c, top10_pct=50))
        self.assertEqual((out.largest_pct, out.top10_pct), (12, 50))

    async def test_unknown_or_negative_primary_data_never_upgraded(self):
        for field in ("mint_disabled", "freeze_disabled", "contract_safe", "top10_pct",
                      "largest_pct"):
            for value in (None, False):
                out = await self.check(replace(self.c, **{field: value}))
                self.assertIs(out.contract_safe, False)
                self.assertIsNot(getattr(out, field), True)
        self.assertFalse(self.calls)

    async def test_active_authority_and_inconsistent_slot(self):
        for field, dest in (("mintAuthority", "mint_disabled"), ("freezeAuthority", "freeze_disabled")):
            with patch.dict(self.info, {field: "4" * 43}):
                out = await self.check()
                self.assertFalse(out.contract_safe)
                self.assertFalse(getattr(out, dest))

        def wrong_slot(req):
            if json.loads(req.content)["method"] == "getTokenSupply":
                return self.response(req, result={"context": {"slot": 900}, "value": self.supply})
            return self.response(req)
        self.assertFalse((await self.check(handler=wrong_slot)).contract_safe)

    async def test_missing_unsafe_or_conflicting_records(self):
        cases = [
            (self.account, {"owner": MINT}), (self.account, {"executable": True}),
            (self.account, {"data": ["base64", "base64"]}),
            (self.info, {"isInitialized": False}), (self.info, {"extensions": [{"extension": "transferHook"}]}),
            (self.info, {"supply": "1"}), (self.info, {"decimals": 9}),
            (self.supply, {"amount": "0"}), (self.supply, {"amount": "1e4"}),
            (self.supply, {"decimals": True}), (self.rows[0], {"amount": "-1"}),
            (self.rows[0], {"address": self.rows[-1]["address"]}),
            (self.rows[0], {"amount": "9000"}), (self.rows[0], {"decimals": 3}),
            (self.values, {"getTokenLargestAccounts": self.rows[:10]}),
            (self.values, {"getAccountInfo": None}),
        ]
        for record, bad in cases:
            with self.subTest(bad=bad), patch.dict(record, bad):
                self.assertFalse((await self.check()).contract_safe)
        self.info.pop("mintAuthority")
        self.assertFalse((await self.check()).contract_safe)

    async def test_cooldown_and_no_redirects(self):
        hits = []
        def respond(req):
            hits.append(1)
            return httpx.Response(307 if len(hits) == 1 else 429, headers={
                "Location": "https://elsewhere.invalid/", "Retry-After": "65"})
        for expected in ("HTTP 307", "HTTP 429", "cooldown"):
            out = await self.check(handler=respond)
            self.assertFalse(out.contract_safe)
            self.assertIn(expected, out.notes[-1])
        self.assertEqual(len(hits), 2)

    async def test_stale_malformed_and_wrong_id(self):
        for handler in (lambda req: self.response(req, id=0),
                        lambda req: self.response(req, error={"code": 123, "message": URL}),
                        lambda req: httpx.Response(200, content="?" * 150000),
                        lambda req: httpx.Response(200, headers={"Age": "121"})):
            self.assertFalse((await self.check(handler=handler)).contract_safe)
        os.environ["SOLANA_RPC_URL"] = URL.replace("https://", "http://")
        self.assertFalse((await self.check()).contract_safe)

    async def test_total_deadline_and_no_key_in_errors(self):
        async def stuck(req):
            await asyncio.sleep(2)
            return self.response(req)
        def refused(req):
            raise httpx.ConnectError(f"Error connecting to {req.url}")
        with patch.object(rpc, "_TIMEOUT", 0.01):
            self.assertFalse((await self.check(handler=stuck)).contract_safe)
        self.assertFalse((await self.check(handler=refused)).contract_safe)
