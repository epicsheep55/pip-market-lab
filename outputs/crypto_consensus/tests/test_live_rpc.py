"""Synthetic read-only RPC messages. No connection, keys, transactions or real wallets."""
from __future__ import annotations

import asyncio
import base64
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.token.state import Mint

from live import rpc
from live.rpc import Rpc, RpcError, TOKEN_PROGRAM, USDC, ata


def address(n):
    return str(Pubkey.from_bytes(bytes([n]) * 32))


OWNER, OTHER, MINT, VAULT = map(address, (1, 2, 3, 4))
SIGNATURE = str(Signature.from_bytes(bytes(range(64))))
URL = "https://test.invalid/provider?api-key=never-echo"
MAINNET = "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"


def result(value, slot=100):
    return {"context": {"slot": slot}, "value": value}


def parsed(kind, info):
    return {"executable": False, "owner": TOKEN_PROGRAM, "data": {
        "program": "spl-token", "parsed": {"type": kind, "info": info}}}


def token(mint, amount, decimals):
    return {"pubkey": ata(OWNER, mint), "account": parsed("account", {
        "mint": mint, "owner": OWNER, "state": "initialized", "isNative": False,
        "tokenAmount": {"amount": str(amount), "decimals": decimals, "uiAmount": 999999}})}


def balance(i, mint, amount, holder=OWNER):
    return {"accountIndex": i, "owner": holder, "programId": TOKEN_PROGRAM, "mint": mint,
            "uiTokenAmount": {"amount": str(amount), "decimals": 6 if mint == USDC else 9}}


def record():
    return {
        "slot": 108, "version": 0,
        "transaction": {"signatures": [SIGNATURE], "message": {
            "header": {"numRequiredSignatures": 1}, "accountKeys": [OWNER, ata(OWNER, USDC)]}},
        "meta": {"fee": 5000, "err": None,
                 "loadedAddresses": {"writable": [ata(OWNER, MINT), VAULT], "readonly": [OTHER]},
                 "preBalances": [10_000_000, 2, 0, 3, 4], "postBalances": [7_995_000, 2, 2_000_000, 3, 4],
                 "preTokenBalances": [balance(1, USDC, 500_000_000), balance(3, MINT, 100, OTHER)],
                 "postTokenBalances": [balance(1, USDC, 475_000_000), balance(2, MINT, 94),
                                       balance(3, MINT, 6, OTHER)]}}


class LiveReadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.rows = [token(USDC, 500_000_000, 6), token(MINT, 123, 9)]
        self.mint = {"mintAuthority": None, "freezeAuthority": None, "isInitialized": True,
                     "supply": "999999999", "decimals": 9}
        self.mint_bytes = bytes(Mint(None, 999999999, 9, True, None))
        self.newer_rows = result([], 101)
        self.values = {"getGenesisHash": MAINNET, "getBalance": result(87_654_321),
                       "getTokenAccountsByOwner": result(self.rows, 101),
                       "getAccountInfo": result(self.raw_mint(self.mint_bytes)),
                       "getTransaction": record()}
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(self.handle),
                                        follow_redirects=True)
        self.addAsyncCleanup(self.client.aclose)
        self.rpc = Rpc(self.client, URL)
        self.override = None

    async def handle(self, request):
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.url.host, "test.invalid")
        body = json.loads(request.content)
        self.assertEqual(body["jsonrpc"], "2.0")
        self.calls.append(body)
        response = {"jsonrpc": "2.0", "id": body["id"], "result": self.values[body["method"]]}
        if (body["method"] == "getTokenAccountsByOwner"
                and body["params"][1]["programId"] == rpc.TOKEN_2022):
            response["result"] = self.newer_rows
        if self.override:
            return await self.override(response)
        return httpx.Response(200, json=response)

    def raw_mint(self, data):
        return {"owner": TOKEN_PROGRAM, "lamports": 1461600, "executable": False,
                "space": len(data), "data": [base64.b64encode(data).decode(), "base64"]}

    async def test_ata_reference_and_invalid_inputs(self):
        self.assertEqual(ata("11111111111111111111111111111111", USDC),
                         "HJt8Tjdsc9ms9i4WCZEzhzr4oyf3ANcdzXrNdLPFqm3M")
        with self.assertRaises(RpcError):
            await self.rpc.balances("not-an-address")
        with self.assertRaises(RpcError):
            await self.rpc.receipt("a" * 64, OWNER)
        self.assertFalse(self.calls)

    async def test_strict_mainnet_identity(self):
        self.assertTrue(await self.rpc.mainnet())
        self.values["getGenesisHash"] = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"
        self.assertFalse(await self.rpc.mainnet())
        self.values["getGenesisHash"] = MAINNET[:32]
        self.assertFalse(await self.rpc.mainnet())
        self.assertEqual(len({q["id"] for q in self.calls}), 3)

    async def test_no_write_methods_or_unsafe_urls(self):
        for url in ("http://test.invalid", "file:///x", "https://localhost:8899",
                    "https://[::1]/", "https://10.3.0.1", "https://user:never-echo@test.invalid",
                    "https://test.invalid/#fragment", "https://test.invalid\n", "https://"):
            with self.subTest(url=url), self.assertRaises(RpcError) as e:
                Rpc(self.client, url)
            self.assertNotIn("never-echo", str(e.exception))
        for method in ("sendTransaction", "requestAirdrop", "sendBundle", "unknown"):
            with self.assertRaises(RpcError):
                await self.rpc.call(method, [])
        self.assertFalse(self.calls)

    async def test_read_methods_for_lookups_and_execution_checks(self):
        for method in ("getLatestBlockhash", "getMinimumBalanceForRentExemption",
                       "getMultipleAccounts", "simulateTransaction", "getSignatureStatuses",
                       "isBlockhashValid", "getFeeForMessage", "getEpochInfo"):
            self.values[method] = result(None)
            self.assertEqual(await self.rpc.call(method, []), result(None))

    async def test_only_own_associated_standard_balances_in_exact_integer_units(self):
        other_account = token(USDC, 10_000_000_000, 6)
        other_account["pubkey"] = VAULT
        self.rows.append(other_account)
        self.assertEqual(await self.rpc.balances(OWNER), {
            "usdc": 500_000_000, "lamports": 87_654_321, "slot": 101,
            "tokens": {MINT: {"raw": 123, "decimals": 9, "account": ata(OWNER, MINT)}}})
        self.assertEqual(self.calls[0]["params"], [OWNER, {"commitment": "finalized"}])
        self.assertEqual(self.calls[1]["params"], [OWNER, {"programId": TOKEN_PROGRAM},
                         {"commitment": "finalized", "encoding": "jsonParsed", "minContextSlot": 100}])
        self.assertEqual(self.calls[2]["params"], [OWNER, {"programId": rpc.TOKEN_2022},
                         {"commitment": "finalized", "encoding": "jsonParsed", "minContextSlot": 100}])
        self.rows.clear()
        self.assertEqual((await self.rpc.balances(OWNER))["usdc"], 0)

    async def test_inconsistent_balances_do_not_appear_as_zero_or_cash(self):
        resulting_rows = self.values["getTokenAccountsByOwner"]
        info = self.rows[0]["account"]["data"]["parsed"]["info"]
        for target, bad in (
            (self.rows[0]["account"], {"owner": rpc._TOKEN_2022}),
            (self.rows[0]["account"], {"executable": True}), (info, {"owner": OTHER}),
            (info, {"state": "frozen"}), (info, {"isNative": True}),
            (info, {"delegate": OTHER}), (info, {"delegatedAmount": {}}),
            (info, {"closeAuthority": OTHER}), (info, {"extensions": [{}]}),
            (info["tokenAmount"], {"amount": "1e+9"}), (info["tokenAmount"], {"amount": "-1"}),
            (info["tokenAmount"], {"amount": str(2**64)}), (info["tokenAmount"], {"decimals": 9}),
            (self.values["getBalance"], {"value": True}), (self.values["getBalance"], {"value": -1}),
            (resulting_rows["context"], {"slot": 99}), (resulting_rows["context"], {"slot": 133}),
            (resulting_rows, {"value": self.rows * 2}), (resulting_rows, {"value": None}),
        ):
            with self.subTest(bad=bad), patch.dict(target, bad), self.assertRaises(RpcError):
                await self.rpc.balances(OWNER)

    async def test_finalized_floor_applies_to_native_and_both_token_reads(self):
        for floor in (True, -1, 2**64, 100.0):
            with self.subTest(floor=floor), self.assertRaises(RpcError):
                await self.rpc.balances(OWNER, min_slot=floor)
        self.assertEqual(self.calls, [])
        # Token slots are 101, but SOL is still at 100.
        with self.assertRaisesRegex(RpcError, "native balance slot"):
            await self.rpc.balances(OWNER, min_slot=101)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["params"][1], {"commitment": "finalized", "minContextSlot": 101})
        self.values["getBalance"]["context"]["slot"] = 101
        for row in (self.values["getTokenAccountsByOwner"], self.newer_rows):
            with patch.dict(row["context"], slot=100), self.assertRaisesRegex(RpcError, "balance slots"):
                await self.rpc.balances(OWNER, min_slot=101)
        self.assertEqual((await self.rpc.balances(OWNER, min_slot=101))["slot"], 101)
        self.assertEqual([c["params"][-1]["minContextSlot"] for c in self.calls[-3:]], [101] * 3)
        # A later SOL observation becomes the floor for each token program.
        self.values["getBalance"]["context"]["slot"] = 105
        self.values["getTokenAccountsByOwner"]["context"]["slot"] = 105
        self.newer_rows["context"]["slot"] = 104
        with self.assertRaisesRegex(RpcError, "balance slots"):
            await self.rpc.balances(OWNER, min_slot=101)
        self.assertEqual([c["params"][-1]["minContextSlot"] for c in self.calls[-3:]], [101, 105, 105])

    async def test_mint_authorities_must_be_explicitly_disabled(self):
        self.assertEqual(await self.rpc.mint_decimals(MINT), 9)
        self.assertEqual(self.calls[-1]["params"][1]["encoding"], "base64")
        owner = Pubkey.from_string(OTHER)
        for raw in (Mint(owner, 500, 9, True, None), Mint(None, 500, 9, True, owner),
                    Mint(None, 500, 9, False, None), Mint(None, 500, 19, True, None),
                    Mint(None, 0, 9, True, None), self.mint_bytes + b"x"):
            self.values["getAccountInfo"] = result(self.raw_mint(bytes(raw)))
            with self.assertRaises(RpcError):
                await self.rpc.mint_decimals(MINT)
        self.values["getAccountInfo"] = result(parsed("mint", self.mint))
        # A parsed value is not proof of complete raw mint contents.
        with self.assertRaises(RpcError):
            await self.rpc.mint_decimals(MINT)
        for bad in ({"mintAuthority": OTHER}, {"freezeAuthority": OTHER},
                    {"isInitialized": False}, {"decimals": 256}, {"decimals": True},
                    {"supply": "0"}, {"supply": "1.00"}, {"extensions": ["transferHook"]}):
            with self.subTest(bad=bad), patch.dict(self.mint, bad), self.assertRaises(RpcError):
                await self.rpc.mint_decimals(MINT)
        self.mint.pop("mintAuthority")
        with self.assertRaises(RpcError):
            await self.rpc.mint_decimals(MINT)

    async def test_bridge_scale_and_per_mint_receipt_precision_must_agree(self):
        row = token(rpc._WRAPPED_SOL, 17, 9)
        info = row["account"]["data"]["parsed"]["info"]
        info["isNative"] = True
        self.rows.append(row)
        self.assertEqual((await self.rpc.balances(OWNER))["tokens"][rpc._WRAPPED_SOL]["raw"], 17)
        info["tokenAmount"]["decimals"] = 6
        with self.assertRaises(RpcError):
            await self.rpc.balances(OWNER)
        # The same mint cannot have different units in the pool and wallet.
        meta = self.values["getTransaction"]["meta"]
        meta["postTokenBalances"][1]["uiTokenAmount"]["decimals"] = 6
        with self.assertRaises(RpcError):
            await self.rpc.receipt(SIGNATURE, OWNER)

    async def test_receipt_own_deltas_and_associated_account_creation(self):
        expected = {"success": True, "slot": 108, "fee": 5000, "lamports_delta": -2_005_000,
                    "deltas": {USDC: -25_000_000, MINT: 94}, "decimals": {USDC: 6, MINT: 9}}
        self.assertEqual(await self.rpc.receipt(SIGNATURE, OWNER), expected)
        self.assertEqual(self.calls[0]["params"], [SIGNATURE, {"encoding": "json",
                         "commitment": "finalized", "maxSupportedTransactionVersion": 0}])
        row = self.values["getTransaction"]
        row["version"] = "legacy"
        loaded = row["meta"].pop("loadedAddresses")
        row["transaction"]["message"]["accountKeys"].extend(loaded["writable"] + loaded["readonly"])
        self.assertEqual(await self.rpc.receipt(SIGNATURE, OWNER), expected)

    async def test_null_receipt_distinguished_from_failure_and_inconsistent_failure(self):
        self.values["getTransaction"] = None
        self.assertIsNone(await self.rpc.receipt(SIGNATURE, OWNER))
        row = self.values["getTransaction"] = record()
        meta = row["meta"]
        meta["err"] = {"InstructionError": [0, "Custom"]}
        with self.assertRaises(RpcError):
            await self.rpc.receipt(SIGNATURE, OWNER)
        meta["postBalances"] = deepcopy(meta["preBalances"])
        meta["postBalances"][0] -= 5000
        meta["postTokenBalances"] = deepcopy(meta["preTokenBalances"])
        out = await self.rpc.receipt(SIGNATURE, OWNER)
        self.assertFalse(out["success"])
        self.assertEqual(out["lamports_delta"], -5000)
        self.assertEqual(out["deltas"], {USDC: 0})

    async def test_incomplete_account_metadata_is_not_a_new_fill(self):
        meta = self.values["getTransaction"]["meta"]
        for missing in ("preTokenBalances", "postTokenBalances"):
            with patch.dict(meta, {missing: meta[missing][1:]}), self.assertRaises(RpcError):
                await self.rpc.receipt(SIGNATURE, OWNER)
        with patch.dict(meta["postTokenBalances"][1], {"owner": OTHER}), self.assertRaises(RpcError):
            await self.rpc.receipt(SIGNATURE, OWNER)
        meta["preBalances"][2] = 1
        with self.assertRaises(RpcError):
            await self.rpc.receipt(SIGNATURE, OWNER)
        meta["preTokenBalances"].append(balance(2, MINT, 41))
        out = await self.rpc.receipt(SIGNATURE, OWNER)
        self.assertEqual(out["deltas"][MINT], 53)
        meta["postTokenBalances"].pop(1)
        meta["postBalances"][2] = 0
        out = await self.rpc.receipt(SIGNATURE, OWNER)
        self.assertEqual(out["deltas"][MINT], -41)

    async def test_wrong_signer_payer_mint_program_and_malformed_metadata(self):
        row = self.values["getTransaction"]
        meta, tx = row["meta"], row["transaction"]
        post = meta["postTokenBalances"]
        for target, bad in (
            (row, {"version": 1}), (row, {"version": False}), (row, {"slot": 0}),
            (row, {"meta": None}), (tx, {"signatures": ["wrong", SIGNATURE]}),
            (tx["message"], {"accountKeys": [address(8), ata(OWNER, USDC)]}),
            (tx["message"]["header"], {"numRequiredSignatures": 2}),
            (meta, {"preBalances": []}), (meta, {"postTokenBalances": None}),
            (meta, {"fee": -1}), (meta, {"err": True}), (meta, {"loadedAddresses": {}}),
            (post[0], {"programId": rpc._TOKEN_2022}), (post[0], {"owner": OTHER}),
            (post[0], {"accountIndex": True}), (post[1], {"accountIndex": 3}),
            (post[1], {"accountIndex": 1}), (post[1], {"mint": OTHER}),
            (post[1]["uiTokenAmount"], {"amount": "-2"}),
            (post[0]["uiTokenAmount"], {"decimals": 5}),
        ):
            with self.subTest(bad=bad), patch.dict(target, bad), self.assertRaises(RpcError):
                await self.rpc.receipt(SIGNATURE, OWNER)

    async def test_rejects_redirects_stale_data_oversize_wrong_id_and_error_text(self):
        for bad in (lambda r: httpx.Response(307, headers={"Location": "https://other.invalid"}),
                    lambda r: httpx.Response(200, headers={"Age": "31"}, json=r),
                    lambda r: httpx.Response(200, content=b" " * (rpc._MAX_BYTES + 1)),
                    lambda r: httpx.Response(200, json={**r, "id": 1}),
                    lambda r: httpx.Response(200, json={**r, "error": {"message": URL}}),
                    lambda r: httpx.Response(200, content='{"result":null,"result":1}'),
                    lambda r: httpx.Response(503, content=URL)):
            async def reply(response):
                return bad(response)
            self.override = reply
            n = len(self.calls)
            with self.assertRaises(RpcError) as e:
                await self.rpc.mainnet()
            self.assertNotIn("never-echo", str(e.exception))
            self.assertEqual(len(self.calls), n + 1)

    async def test_timeout_sanitized_transport_and_cancellation(self):
        async def stuck(response):
            await asyncio.sleep(2)
        self.override = stuck
        with patch.object(rpc, "_TIMEOUT", .01), self.assertRaises(RpcError):
            await self.rpc.mainnet()
        async def refused(response):
            raise httpx.ConnectError(URL)
        self.override = refused
        with self.assertRaises(RpcError) as e:
            await self.rpc.mainnet()
        self.assertNotIn("never-echo", str(e.exception))
        async def cancelled(response):
            raise asyncio.CancelledError
        self.override = cancelled
        with self.assertRaises(asyncio.CancelledError):
            await self.rpc.mainnet()
