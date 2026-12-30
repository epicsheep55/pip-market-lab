"""Offline regressions for finalized wallet reads on lagging RPC replicas."""
from __future__ import annotations

import asyncio
import json
import unittest
from collections import defaultdict
from inspect import isawaitable
from unittest.mock import patch

import httpx

from live import rpc
from live.rpc import Rpc, RpcError, TOKEN_2022, TOKEN_PROGRAM, USDC
from tests.test_live_rpc import OWNER, URL, result, token


def lag(body):
    return {"jsonrpc": "2.0", "id": body["id"],
            "error": {"code": -32016, "message": "Minimum context slot has not been reached",
                      "data": {"contextSlot": 99}}}


def success(body, value):
    return {"jsonrpc": "2.0", "id": body["id"], "result": value}


class BalanceReadRetryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(rpc, "_SLOT_DELAY", .001))
        self.calls = defaultdict(list)
        self.scripts = {}
        client = httpx.AsyncClient(transport=httpx.MockTransport(self.handle))
        self.addAsyncCleanup(client.aclose)
        self.rpc = Rpc(client, URL)

    async def handle(self, request):
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), URL)
        body = json.loads(request.content)
        key = body["method"]
        if key == "getTokenAccountsByOwner":
            key = body["params"][1]["programId"]
        self.calls[key].append(body)
        if self.scripts.get(key):
            response = self.scripts[key].pop(0)(body)
            if isawaitable(response):
                response = await response
            if isinstance(response, httpx.Response):
                return response
        elif key == "getBalance":
            response = success(body, result(123456))
        elif key in (TOKEN_PROGRAM, TOKEN_2022):
            rows = [token(USDC, 456789, 6)] if key == TOKEN_PROGRAM else []
            response = success(body, result(rows, 101))
        else:
            self.fail("Unexpected RPC request")
        return httpx.Response(200, json=response)

    async def test_only_lagging_programs_retry_with_fresh_ids_and_the_same_floor(self):
        for delayed in ((TOKEN_PROGRAM,), (TOKEN_2022,), (TOKEN_PROGRAM, TOKEN_2022)):
            with self.subTest(delayed=delayed):
                self.calls.clear()
                self.scripts = {program: [lag] for program in delayed}
                self.assertEqual(await self.rpc.balances(OWNER), {
                    "lamports": 123456, "usdc": 456789, "tokens": {}, "slot": 101})
                self.assertEqual(len(self.calls["getBalance"]), 1)
                for program in (TOKEN_PROGRAM, TOKEN_2022):
                    self.assertEqual(len(self.calls[program]), 2 if program in delayed else 1)
                    for body in self.calls[program]:
                        self.assertEqual(body["params"], [OWNER, {"programId": program},
                            {"commitment": "finalized", "encoding": "jsonParsed", "minContextSlot": 100}])
                ids = [body["id"] for calls in self.calls.values() for body in calls]
                self.assertEqual(len(set(ids)), 3 + len(delayed))

    async def test_persistent_lag_has_no_third_attempt_or_partial_balance(self):
        self.scripts[TOKEN_2022] = [lag, lag]
        with self.assertRaises(RpcError):
            await self.rpc.balances(OWNER)
        self.assertEqual(len(self.calls[TOKEN_2022]), 2)
        self.assertEqual(len(self.calls[TOKEN_PROGRAM]), 1)
        self.assertEqual(len(self.calls["getBalance"]), 1)

    async def test_retry_must_pass_id_slot_and_account_checks(self):
        for invalid in (
            lambda b: {"jsonrpc": "2.0", "id": self.calls[TOKEN_PROGRAM][0]["id"],
                       "result": result([], 101)},
            lambda b: success(b, result([], 99)),
            lambda b: success(b, result([], 133)),
            lambda b: success(b, result([{"account": {}}], 101)),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(RpcError):
                self.calls.clear()
                self.scripts[TOKEN_PROGRAM] = [lag, invalid]
                await self.rpc.balances(OWNER)
            self.assertEqual(len(self.calls[TOKEN_PROGRAM]), 2)

    async def test_only_well_formed_matching_lag_errors_are_retried(self):
        def timeout(_):
            raise httpx.ReadTimeout(URL)

        for invalid in (
            lambda b: {**lag(b), "id": "wrong-id"},
            lambda b: {**lag(b), "jsonrpc": "1.0"},
            lambda b: {**lag(b), "result": None},
            lambda b: {**lag(b), "extra": URL},
            lambda b: {**lag(b), "error": {**lag(b)["error"], "extra": URL}},
            lambda b: {**lag(b), "error": {"code": -32016}},
            lambda b: {**lag(b), "error": {"code": -32016, "message": "   "}},
            lambda b: {**lag(b), "error": {"code": -32016, "message": [URL]}},
            lambda b: {**lag(b), "error": {"code": "-32016", "message": URL}},
            lambda b: {**lag(b), "error": {"code": -32016.0, "message": URL}},
            lambda b: {**lag(b), "error": {"code": -32005, "message": URL}},
            lambda b: {**lag(b), "error": {"code": 429, "message": URL}},
            lambda b: httpx.Response(429, json=lag(b)),
            lambda b: httpx.Response(503, json=lag(b)),
            lambda b: httpx.Response(200, headers={"Age": "31"}, json=lag(b)),
            lambda b: httpx.Response(200, content=json.dumps(lag(b)).replace(
                '"code": -32016', '"code": -32016, "code": -32016')),
            timeout,
        ):
            with self.subTest(invalid=invalid):
                self.calls.clear()
                self.scripts[TOKEN_PROGRAM] = [invalid]
                with self.assertRaises(RpcError) as exc:
                    await self.rpc.balances(OWNER)
                self.assertNotIn("never-echo", str(exc.exception))
                self.assertEqual(len(self.calls[TOKEN_PROGRAM]), 1)

    async def test_explicit_floor_native_and_other_reads_stay_single_attempt(self):
        self.scripts[TOKEN_2022] = [lag]
        with self.assertRaises(RpcError):
            await self.rpc.balances(OWNER, min_slot=95)
        self.assertEqual(len(self.calls[TOKEN_2022]), 1)
        self.assertEqual(self.calls["getBalance"][0]["params"][-1]["minContextSlot"], 95)
        self.assertEqual(self.calls[TOKEN_2022][0]["params"][-1]["minContextSlot"], 100)
        self.calls.clear()
        self.scripts["getBalance"] = [lag]
        with self.assertRaises(RpcError):
            await self.rpc.balances(OWNER)
        self.assertEqual(list(self.calls), ["getBalance"])
        self.assertEqual(len(self.calls["getBalance"]), 1)
        for method, params in (("getGenesisHash", []), ("getTransaction", []),
                               ("getBlockHeight", [{"commitment": "confirmed", "minContextSlot": 100}]),
                               ("simulateTransaction", ["", {"minContextSlot": 100}])):
            self.scripts[method] = [lag]
            with self.subTest(method=method), self.assertRaises(RpcError):
                await self.rpc.call(method, params)
            self.assertEqual(len(self.calls[method]), 1)

    async def test_retry_delay_shares_the_original_timeout(self):
        self.scripts[TOKEN_PROGRAM] = [lag]
        with patch.object(rpc, "_TIMEOUT", .05), patch.object(rpc, "_SLOT_DELAY", .4):
            with self.assertRaises(RpcError):
                await self.rpc.balances(OWNER)
        self.assertEqual(len(self.calls[TOKEN_PROGRAM]), 1)

    async def test_fatal_error_does_not_leave_a_detached_token_read(self):
        started, finished = asyncio.Event(), asyncio.Event()

        async def slow(body):
            started.set()
            try:
                for _ in range(8):
                    await asyncio.sleep(0)
                return success(body, result([], 101))
            finally:
                finished.set()

        async def reject(body):
            await started.wait()
            return {**lag(body), "id": "wrong-id"}

        self.scripts = {TOKEN_PROGRAM: [reject], TOKEN_2022: [slow]}
        async with asyncio.timeout(2):
            with self.assertRaises(RpcError):
                await self.rpc.balances(OWNER)
        self.assertTrue(finished.is_set())

    async def test_cancellation_during_retry_delay_propagates_without_another_request(self):
        sent = asyncio.Event()

        def delayed(body):
            sent.set()
            return lag(body)

        self.scripts[TOKEN_PROGRAM] = [delayed]
        with patch.object(rpc, "_SLOT_DELAY", .4):
            task = asyncio.create_task(self.rpc.balances(OWNER))
            try:
                await asyncio.wait_for(sent.wait(), timeout=2)
            finally:
                task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(len(self.calls[TOKEN_PROGRAM]), 1)
