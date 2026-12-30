"""Offline Token-2022 fixtures. No real wallet, signature, send call or provider."""
from __future__ import annotations

import base64
import json
import struct
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from solders.instruction import AccountMeta, Instruction
from solders.pubkey import Pubkey
from solders.token.state import Mint, TokenAccountState

from live import exchange, rpc
from live.admission import Blocked
from live.preflight import PreflightError, preflight
from live.routes import DEX_PROGRAM, SYSTEM, parse_build
from live.rpc import Rpc, RpcError, ata
from live.tokens import (ATA_2022_SIZE, IMMUTABLE_OWNER, MAX_MINT, SPL_SIZE, TOKEN_2022,
                         TOKEN_PROGRAM, USDC, WSOL, MintInfo, inspect_mint)
from tests.test_live_rpc import (MINT as OLD_MINT, OWNER as OLD_OWNER, SIGNATURE,
                                 URL, record, result)
from tests.test_preflight import (CASH, FEE, HASH, RENT, SOL, SOL_USD, TABLE_PROGRAM, account, pub,
                                  response, table, token)
from tests.test_routes import COST, END, JUP, OWNER, START, address, fixture, modify


MINT = address(132)
PUMP = DEX_PROGRAM["Pump.fun Amm"]
SUPPLY = 10**15
INFO = MintInfo(TOKEN_2022, 6, SUPPLY)
RENT22 = 767_350
BASE = bytes(Mint(None, SUPPLY, 6, True, None))
HEADER = BASE.ljust(SPL_SIZE, b"\0") + b"\x01"
SELF = bytes(32) + bytes(pub(MINT))


def tlv(tag, content):
    return struct.pack("<HH", tag, len(content)) + content


def string(value):
    return struct.pack("<I", len(value)) + value


POINTER = tlv(18, SELF)
FIELDS = string(b"Example") + string(b"T") + string(b"https://test.invalid/test")
META = tlv(19, SELF + FIELDS + bytes(4))
RAW = HEADER + POINTER + META


def mint_row(raw=RAW):
    return account(TOKEN_2022, RENT22, raw)


def newer(mint, raw, owner=OWNER, **kwargs):
    body = token(mint, raw, owner=owner, **kwargs)
    return account(TOKEN_2022, RENT22, base64.b64decode(body["data"][0]) + IMMUTABLE_OWNER)


def newer_setup(owner=OWNER):
    return ata(owner, MINT, TOKEN_2022)


def pool_info(quote):
    creator = bytes(pub(address(193)))
    index = bytes(2)
    base, term = bytes(pub(MINT)), bytes(pub(quote))
    pool, bump = Pubkey.find_program_address([b"pool", index, creator, base, term], pub(PUMP))
    lp, _ = Pubkey.find_program_address([b"pool_lp_mint", bytes(pool)], pub(PUMP))
    data = (bytes.fromhex("f19a6d0411b16dbc") + bytes([bump]) + index + creator + base + term
            + bytes(lp) + bytes(pub(newer_setup(str(pool)))) + bytes(pub(ata(str(pool), quote))))
    return str(pool), data.ljust(301, b"\0")


POOL, POOL_DATA = pool_info(USDC)


def build(sell=False, bridge=False, qty=START, out=END):
    """Transform the stock SPL PumpSwap fixture into an exact Token-2022 V4 route."""
    tags = ((194, 26) if sell else (26, 193)) if bridge else ((194,) if sell else (193,))
    pools = ((10, 12) if sell else (12, 10)) if bridge else (10,)
    route = fixture(False, tags, sell=sell, pool_ids=pools)
    converted = json.loads(json.dumps(route).replace(ata(OWNER, JUP), newer_setup()).replace(JUP, MINT))
    quote = WSOL if bridge else USDC
    pool, _ = pool_info(quote)
    converted = json.loads(json.dumps(converted).replace(address(10), pool))
    for ix in converted["setupInstructions"]:
        if ix["accounts"][3]["pubkey"] == MINT:
            ix["accounts"][5]["pubkey"] = TOKEN_2022
    accounts = converted["swapInstruction"]["accounts"]
    accounts[5 if sell else 6]["pubkey"] = TOKEN_2022
    start = next(i for i, a in enumerate(accounts) if a["pubkey"] == PUMP)
    accounts[start+8]["pubkey"] = newer_setup(pool)
    accounts[start+9]["pubkey"] = ata(pool, quote)
    accounts[start+10]["pubkey"] = TOKEN_2022
    converted.update(inAmount=str(qty), outAmount=str(out),
                     otherAmountThreshold=str((out*(10000-COST)+9999)//10000))
    converted["routePlan"][0]["swapInfo"]["inAmount"] = str(qty)
    converted["routePlan"][-1]["swapInfo"]["outAmount"] = str(out)
    data = bytearray(base64.b64decode(converted["swapInstruction"]["data"]))
    struct.pack_into("<QQ", data, 8, qty, out)
    converted["swapInstruction"]["data"] = base64.b64encode(data).decode("ascii")
    return converted


def decoded(route, program=TOKEN_2022):
    return parse_build(route, OWNER, route["inputMint"], route["outputMint"], START, COST,
                       token_program=program)


class MintTests(unittest.TestCase):
    def test_plain_and_immutable_metadata_only(self):
        for raw in (BASE, RAW, HEADER + META + POINTER,
                    HEADER + POINTER + tlv(19, SELF + FIELDS + struct.pack("<I", 1)
                                           + string(b"link") + string(b"inert"))):
            self.assertEqual(inspect_mint(MINT, mint_row(raw)), INFO)
        self.assertEqual(inspect_mint(MINT, account(TOKEN_PROGRAM, RENT, BASE)),
                         MintInfo(TOKEN_PROGRAM, 6, SUPPLY))

    def test_any_unknown_extension_or_hidden_tail_fails(self):
        for tag in (*range(64), 256, 65535):
            for raw in (RAW + tlv(tag, b""), HEADER + tlv(tag, bytes(8)) + POINTER + META):
                with self.subTest(tag=tag), self.assertRaises(ValueError):
                    inspect_mint(MINT, mint_row(raw))
        for bad in (HEADER, HEADER + POINTER, HEADER + META, RAW + bytes(1), RAW + bytes(4),
                    RAW + META, RAW[:-1], RAW[:165] + b"\x02" + RAW[166:],
                    BASE + b"!" + RAW[83:], BASE + bytes(MAX_MINT), BASE + b"\0",
                    HEADER + bytes(189), HEADER + POINTER + b"\x13\x00\xff\xffx"):
            with self.assertRaises(ValueError):
                inspect_mint(MINT, mint_row(bad))

    def test_rejects_mutable_or_malformed_metadata_and_spoofed_mint(self):
        for wrong in (bytes(pub(OWNER)) + SELF[32:], bytes(32) + bytes(pub(OWNER)),
                      bytes(64), SELF[:-1], SELF + b"\0"):
            with self.assertRaises(ValueError):
                inspect_mint(MINT, mint_row(HEADER + tlv(18, wrong) + META))
            with self.assertRaises(ValueError):
                inspect_mint(MINT, mint_row(HEADER + POINTER + tlv(19, wrong + FIELDS + bytes(4))))
        for bad in (b"", bytes(4), b"\xff"*4, string(b"\xff") + FIELDS,
                    FIELDS + struct.pack("<I", 65), FIELDS + bytes(4) + b"tail",
                    FIELDS + struct.pack("<I", 2) + 2 * (string(b"k") + string(b"v"))):
            with self.assertRaises(ValueError):
                inspect_mint(MINT, mint_row(HEADER + POINTER + tlv(19, SELF + bad)))
        with self.assertRaises(ValueError):
            inspect_mint(OWNER, mint_row())

    def test_authority_supply_extension_encoding_and_program_checks(self):
        for data in (Mint(pub(OWNER), 5, 6, True, None), Mint(None, 5, 6, True, pub(OWNER)),
                     Mint(None, 5, 6, False), Mint(None, 0, 6, True), Mint(None, 5, 19, True),
                     BASE[:45] + b"\x02" + BASE[46:], bytes([2]) + BASE[1:]):
            with self.assertRaises(ValueError):
                inspect_mint(MINT, mint_row(bytes(data) + RAW[82:]))
        for change in ({"owner": "unknown"}, {"owner": TOKEN_PROGRAM}, {"space": len(RAW)+2},
                       {"executable": True}, {"executable": 0}, {"space": True},
                       {"lamports": 0}, {"lamports": True}, {"data": ["@@", "base64"]},
                       {"data": ["", "jsonParsed"]}, {"data": [None, "base64"]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                inspect_mint(MINT, mint_row() | change)
        for settlement in (USDC, WSOL):
            with self.assertRaises(ValueError):
                inspect_mint(settlement, mint_row(BASE))
            with self.assertRaises(RpcError):
                ata(OWNER, settlement, TOKEN_2022)


class RouteTests(unittest.TestCase):
    def test_pump_v4_buy_and_sell_direct_or_wsol(self):
        self.assertNotEqual(ata(OWNER, MINT), newer_setup())
        for sell in (True, False):
            for bridge in (True, False):
                route = decoded(build(sell, bridge))
                self.assertEqual(route.candidate_pools, {pool_info(WSOL if bridge else USDC)[0]})
                self.assertEqual(route.token_program, TOKEN_2022)
                self.assertEqual(len(route.setup), 2 if bridge else 1)
                self.assertEqual(str(route.setup[0].accounts[1].pubkey),
                                 ata(OWNER, USDC) if sell else newer_setup())
                with self.assertRaises(ValueError):
                    decoded(build(sell, bridge), TOKEN_PROGRAM)
        for unsupported in (fixture(), fixture(False, (105,)), fixture(False, (46,)),
                            fixture(False, (26,)), fixture(False, (193,))):
            with self.assertRaises(ValueError):
                decoded(unsupported)

    def test_wrong_ata_or_program_in_setup_header_or_vault(self):
        for sell in (False, True):
            obj = build(sell)
            for index, value in ((5 if sell else 6, TOKEN_PROGRAM), (6 if sell else 5, TOKEN_2022),
                                 (1 if sell else 2, ata(OWNER, MINT)), (16, ata(OWNER, MINT)),
                                 (18, ata(POOL, MINT)), (18, address(41)), (19, address(42)),
                                 (20, TOKEN_PROGRAM), (21, TOKEN_2022), (23, ata(OWNER, MINT)),
                                 (24, TOKEN_2022), (11, address(49))):
                with self.subTest(index=index), self.assertRaises(ValueError):
                    decoded(modify(obj, ["swapInstruction","accounts",index,"pubkey"], value))
        for i, key in ((1, ata(OWNER, MINT)), (5, TOKEN_PROGRAM)):
            with self.assertRaises(ValueError):
                decoded(modify(build(), ["setupInstructions",0,"accounts",i,"pubkey"], key))

    def test_only_pump_compatible_venue_even_with_correct_header(self):
        for tag in (26, 46, 105):
            obj = fixture(False, (tag,))
            obj = json.loads(json.dumps(obj).replace(ata(OWNER, JUP), newer_setup()).replace(JUP, MINT))
            obj["swapInstruction"]["accounts"][6]["pubkey"] = TOKEN_2022
            obj["setupInstructions"][0]["accounts"][5]["pubkey"] = TOKEN_2022
            with self.assertRaisesRegex(ValueError, "Unsupported Token-2022 venue"):
                decoded(obj)

    def test_pool_and_vault_keys_are_never_reused_by_the_bridge(self):
        route = build(bridge=True)
        pool, _ = pool_info(WSOL)
        for protected in (pool, ata(pool, WSOL), newer_setup(pool)):
            with self.assertRaisesRegex(ValueError, "pool account reused"):
                decoded(modify(route, ["swapInstruction","accounts",16,"pubkey"], protected))


class TokenRpcTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.slot = 102
        self.account = mint_row()
        self.item = {"pubkey": newer_setup(), "account": {
            "owner": TOKEN_2022, "executable": False, "space": ATA_2022_SIZE,
            "data": {"program": "spl-token-2022", "space": ATA_2022_SIZE,
                     "parsed": {"type": "account", "info": {
                         "extensions": [{"extension": "immutableOwner"}],
                         "mint": MINT, "owner": OWNER, "state": "initialized",
                         "isNative": False, "tokenAmount": {"amount": str(END), "decimals": 6}}}}}}
        self.rows = [self.item]

        async def handle(request):
            body = json.loads(request.content)
            method = body["method"]
            if method == "getAccountInfo":
                self.assertEqual(body["params"][1]["encoding"], "base64")
                value = result(self.account, self.slot)
            elif method == "getBalance":
                value = result(SOL)
            else:
                self.assertEqual(method, "getTokenAccountsByOwner")
                program = body["params"][1]["programId"]
                value = result(self.rows, self.slot) if program == TOKEN_2022 else result([], 101)
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": value})

        self.client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        self.addAsyncCleanup(self.client.aclose)
        self.rpc = Rpc(self.client, URL)

    async def test_full_mint_check_fails_if_stale_truncated_or_untrusted(self):
        self.assertEqual(await self.rpc.mint_info(MINT, min_slot=102), INFO)
        self.assertEqual(await self.rpc.mint_decimals(MINT), INFO.decimals)
        with self.assertRaises(RpcError):
            await self.rpc.mint_info(MINT, min_slot=103)
        with self.assertRaises(RpcError):
            await self.rpc.mint_info(MINT, min_slot=10)
        for self.account in (mint_row(RAW + tlv(1, bytes(108))), mint_row(RAW[:-1]),
                             {"owner": TOKEN_2022}, None):
            with self.assertRaises(RpcError):
                await self.rpc.mint_info(MINT)

    async def test_wallet_reads_canonical_new_account_and_rejects_bad_controls(self):
        balances = await self.rpc.balances(OWNER)
        self.assertEqual(balances["tokens"][MINT], {
            "program": TOKEN_2022, "decimals": 6, "account": newer_setup(), "raw": END})
        self.assertEqual(balances["slot"], 102)
        item = self.item["account"]
        info = item["data"]["parsed"]["info"]
        for target, change in (
                (item, {"owner": TOKEN_PROGRAM}), (item, {"space": 165}),
                (item["data"], {"program": "spl-token"}), (item["data"], {"space": 171}),
                (info, {"owner": address(73)}), (info, {"state": "uninitialized"}),
                (info, {"delegate": OWNER}), (info, {"closeAuthority": OWNER}),
                (info, {"extensions": []}), (info, {"extensions": [{"extension": None}]}),
                (info, {"mint": USDC}), (info, {"isNative": True})):
            with self.subTest(change=change), patch.dict(target, change), self.assertRaises(RpcError):
                await self.rpc.balances(OWNER)
        for self.slot in (99, 133, None):
            with self.assertRaises(RpcError):
                await self.rpc.balances(OWNER)
        self.slot = 102
        self.rows.append(self.item)
        with self.assertRaises(RpcError):
            await self.rpc.balances(OWNER)

    async def test_unrelated_unsupported_dust_is_never_counted_or_used(self):
        item = self.item["account"]
        info = item["data"]["parsed"]["info"]
        for change, size in (({"state": "frozen"}, 170),
                             ({"extensions": [{"extension": "immutableOwner"},
                                              {"extension": "transferFeeAmount"}]}, 182),
                             ({"extensions": []}, 165)):
            with patch.dict(info, change), patch.dict(item, {"space": size}), patch.dict(
                    item["data"], {"space": size}):
                balances = await self.rpc.balances(OWNER)
                self.assertEqual(balances["tokens"], {})
                self.assertEqual(balances["quarantined"], {newer_setup(): MINT})

    async def test_receipt_binds_program_consistently_and_keeps_chain_time(self):
        row = record()
        row["blockTime"] = 1_800_000_000
        meta = row["meta"]
        meta["loadedAddresses"]["writable"][0] = ata(OLD_OWNER, OLD_MINT, TOKEN_2022)
        for item in meta["preTokenBalances"] + meta["postTokenBalances"]:
            if item["mint"] == OLD_MINT:
                item["programId"] = TOKEN_2022
        receipt = rpc._receipt(row, SIGNATURE, OLD_OWNER)
        self.assertEqual(receipt["programs"], {OLD_MINT: TOKEN_2022})
        self.assertEqual(receipt["blockTime"], row["blockTime"])
        self.assertEqual(receipt["deltas"][OLD_MINT], 94)
        for bad in (-1, 0.5, "1", True, 2**64):
            with patch.dict(row, {"blockTime": bad}), self.assertRaises(RpcError):
                rpc._receipt(row, SIGNATURE, OLD_OWNER)
        for change in ({"programId": TOKEN_PROGRAM}, {"owner": address(46)}):
            with patch.dict(meta["postTokenBalances"][1], change), self.assertRaises(RpcError):
                rpc._receipt(row, SIGNATURE, OLD_OWNER)
        meta["loadedAddresses"]["writable"][0] = ata(OLD_OWNER, OLD_MINT)
        with self.assertRaises(RpcError):
            rpc._receipt(row, SIGNATURE, OLD_OWNER)


class PumpRpc:
    """Preflight uses the real message compiler and an offline, deterministic bank."""
    def __init__(self, sell=False, bridge=False):
        self.calls = []
        self.src, self.dst = (MINT, USDC) if sell else (USDC, MINT)
        self.route = decoded(build(sell, bridge))
        self.info = INFO
        self.mint_info = AsyncMock(return_value=INFO)
        self.balances = {
            "slot": 100, "lamports": SOL, "usdc": CASH,
            "tokens": {MINT: {"raw": START, "decimals": 6, "account": newer_setup(),
                              "program": TOKEN_2022}} if sell else {}}
        self.addresses = [OWNER, newer_setup() if sell else ata(OWNER, USDC),
                          ata(OWNER, USDC) if sell else newer_setup(), ata(OWNER, WSOL)]
        self.rent = (0 if sell else RENT22) + (RENT if bridge else 0)
        quote = WSOL if bridge else USDC
        self.pool, pool_state = pool_info(quote)
        self.quote_vault = ata(self.pool, quote)
        self.initial = {str(a.pubkey): account(address(91), RENT)
                        for a in self.route.swap.accounts if a.is_writable}
        raw_table = base64.b64decode(table()["data"][0])
        for key in (self.pool, self.quote_vault, newer_setup(self.pool)):
            raw_table += bytes(pub(key))
        self.initial.update({
            OWNER: account(SYSTEM, SOL),
            MINT: mint_row(),
            self.pool: account(PUMP, RENT, pool_state),
            address(77): account(TABLE_PROGRAM, RENT, raw_table),
            newer_setup(): newer(MINT, START) if sell else None,
            ata(OWNER, USDC): token(USDC, CASH),
            ata(OWNER, WSOL): None,
            self.quote_vault: token(quote, 1_000_000, owner=self.pool),
            newer_setup(self.pool): newer(MINT, 1_000_000, owner=self.pool),
        })
        self.after = [account(SYSTEM, SOL - FEE - self.rent),
                      newer(MINT, 0) if sell else token(USDC, CASH - START),
                      token(USDC, CASH + END) if sell else newer(MINT, END),
                      token(WSOL, 0) if bridge else None]
        self.results = {
            "getLatestBlockhash": response(135, dict(blockhash=str(HASH), lastValidBlockHeight=250)),
            "getFeeForMessage": response(136, FEE),
            "simulateTransaction": response(137, dict(err=None, accounts=self.after,
                                                     fee=FEE, unitsConsumed=300_000)),
            "getBlockHeight": 105,
        }

    async def call(self, method, params):
        self.calls.append((method, params))
        if method == "getMultipleAccounts":
            return response(103, [self.initial[key] for key in params[0]])
        if method == "getMinimumBalanceForRentExemption":
            return {165: RENT, 170: RENT22}[params[0]]
        return self.results[method]

    async def prepare(self):
        return await preflight(self, OWNER, self.route, self.balances, self.src, self.dst, START,
                               mint_info=self.info)


class PumpPreflightTests(unittest.IsolatedAsyncioTestCase):
    async def test_quarantined_accounts_may_not_appear_in_any_route_slot(self):
        provider = PumpRpc()
        unrelated = address(177)
        provider.balances["quarantined"] = {ata(OWNER, unrelated, TOKEN_2022): unrelated}
        await provider.prepare()
        for quarantine in ({newer_setup(): MINT}, {address(103): unrelated},
                           {address(77): unrelated}, {address(86): unrelated}):
            provider.balances["quarantined"] = quarantine
            provider.calls.clear()
            with self.assertRaises(PreflightError):
                await provider.prepare()
            self.assertFalse(provider.calls)

    async def test_direct_and_intermediate_both_directions_rent_and_controls(self):
        for sell in (False, True):
            for bridge in (False, True):
                with self.subTest(sell=sell, bridge=bridge):
                    provider = PumpRpc(sell, bridge)
                    result = await provider.prepare()
                    self.assertEqual((result.rent, result.output, result.fee), (provider.rent, END, FEE))
                    self.assertEqual(result.message.header.num_required_signatures, 1)
                    for method, params in provider.calls:
                        if method == "simulateTransaction":
                            self.assertEqual(params[1]["accounts"]["addresses"], provider.addresses)
                            self.assertFalse(params[1]["sigVerify"])
                        if method == "getMultipleAccounts":
                            self.assertIn(MINT, params[0])
                            self.assertIn(newer_setup(provider.pool), params[0])
                    sizes = [p[0] for m, p in provider.calls if m == "getMinimumBalanceForRentExemption"]
                    self.assertEqual(sizes, ([165] if bridge else []) + ([] if sell else [170]))

    async def test_changed_mint_unknown_or_delegated_vault_is_rejected_before_compiling(self):
        for key, value in (
                (MINT, mint_row(RAW + tlv(14, bytes(64)))),
                (MINT, mint_row(BASE[:36] + (SUPPLY-1).to_bytes(8, "little") + RAW[44:])),
                (MINT, None), (POOL, account(address(99), RENT)),
                (newer_setup(POOL), newer(MINT, START, owner=OWNER)),
                (newer_setup(POOL), newer(MINT, START, owner=POOL, delegate=pub(OWNER))),
                (newer_setup(POOL), newer(MINT, 0, owner=POOL)),
                (newer_setup(POOL), token(MINT, START, owner=POOL)),
                (ata(POOL, USDC), token(USDC, START, owner=OWNER)),
                (ata(POOL, USDC), token(USDC, 0, owner=POOL)),
                (address(103), newer(MINT, 100, owner=address(66)))):
            with self.subTest(key=key):
                provider = PumpRpc()
                provider.initial[key] = value
                with self.assertRaises(PreflightError):
                    await provider.prepare()
                self.assertNotIn("simulateTransaction", dict(provider.calls))

    async def test_pool_account_must_bind_index_creator_mints_lp_and_both_vaults(self):
        provider = PumpRpc()
        provider.initial[POOL] = account(PUMP, RENT, POOL_DATA[:287])
        await provider.prepare()
        for index in (0, 8, 9, 11, 43, 75, 107, 139, 171):
            altered = bytearray(POOL_DATA)
            altered[index] ^= 1
            provider.initial[POOL] = account(PUMP, RENT, bytes(altered))
            with self.subTest(index=index), self.assertRaises(PreflightError):
                await provider.prepare()
        provider.initial[POOL] = account(PUMP, RENT, POOL_DATA[:-1])
        with self.assertRaises(PreflightError):
            await provider.prepare()

    async def test_vault_surplus_is_ignored_but_wallet_wsol_must_reconcile_exactly(self):
        provider = PumpRpc(bridge=True)
        vault = provider.initial[provider.quote_vault]
        vault["lamports"] += 42
        result = await provider.prepare()
        self.assertEqual(result.output, END)
        vault["lamports"] -= 43
        with self.assertRaises(PreflightError):
            await provider.prepare()
        vault["lamports"] += 1
        provider.after[3]["lamports"] += 1
        with self.assertRaises(PreflightError):
            await provider.prepare()

    async def test_wallet_ata_after_simulation_requires_only_immutable_owner_and_exact_rent(self):
        body = base64.b64decode(newer(MINT, END)["data"][0])
        for bad in (
                None, newer(MINT, END, close=pub(OWNER)), newer(MINT, END, delegate=pub(OWNER)),
                newer(MINT, END, delegated=5), newer(MINT, END, owner=address(101)),
                newer(MINT, END, state=TokenAccountState.Frozen),
                newer(MINT, END) | {"lamports": RENT}, token(MINT, END),
                account(TOKEN_2022, RENT22, body + tlv(8, b"")),
                account(TOKEN_2022, RENT22, body[:165] + b"\x02" + tlv(9, b"")),
                account(TOKEN_2022, RENT22, body[:165])):
            provider = PumpRpc()
            provider.after[2] = bad
            with self.assertRaises(PreflightError):
                await provider.prepare()

    async def test_spend_fails_if_wallet_program_or_route_plan_changes(self):
        for field, value in (("decimals", 7), ("program", TOKEN_PROGRAM),
                             ("account", ata(OWNER, MINT))):
            provider = PumpRpc(sell=True)
            provider.balances["tokens"][MINT][field] = value
            with self.assertRaises(PreflightError):
                await provider.prepare()
            self.assertFalse(provider.calls)
        for kind in ("tampered", "pool", "mint", "program", "authority", "metadata"):
            provider = PumpRpc()
            route = provider.route
            if kind == "tampered":
                accounts = list(route.swap.accounts)
                accounts[20] = AccountMeta(pub(TOKEN_PROGRAM), False, False)
                provider.route = replace(route, swap=Instruction(route.swap.program_id,
                                                               route.swap.data, accounts))
            elif kind == "pool":
                provider.route = replace(route, candidate_pools=frozenset([address(49)]))
            elif kind == "mint":
                provider.info = None
            elif kind == "program":
                provider.info = replace(INFO, program=TOKEN_PROGRAM)
            elif kind == "authority":
                provider.initial[POOL]["executable"] = True
            elif kind == "metadata":
                provider.initial[MINT] = mint_row(HEADER + POINTER + tlv(19, bytes(pub(OWNER))
                                                                        + SELF[32:] + FIELDS + bytes(4)))
            with self.subTest(kind=kind), self.assertRaises(PreflightError):
                await provider.prepare()
            self.assertNotIn("simulateTransaction", dict(provider.calls))


class ExchangeTests(unittest.IsolatedAsyncioTestCase):
    async def test_verified_program_follows_buy_reverse_and_sell(self):
        import time
        from core.models import Batch
        from live.admission import Intent
        price = START / END
        now = time.time()
        order = Intent(MINT, "TEST", "BUY", START, price, None, 1, "offline", now, POOL, TOKEN_2022)
        feeds = SimpleNamespace(reprice=AsyncMock(return_value=Batch(
            source="live", marks={MINT: price}, depths={MINT: 50_000}, quote_times={MINT: now},
            pairs={MINT: POOL})))
        book = SimpleNamespace(owner=OWNER,
                               snapshot=lambda: {"lamports": SOL, "sol_price": SOL_USD, "equity": 10})
        provider = PumpRpc()
        reverse = build(True, qty=provider.route.minimum, out=START * 98 // 100)
        with patch.object(exchange, "_get", AsyncMock(side_effect=[build(), reverse])) as request:
            checked = await exchange.check_order(None, provider, feeds, book, order, provider.balances, 1.)
            self.assertEqual(checked.token_program, TOKEN_2022)
            self.assertEqual(checked.prepared.rent, RENT22)
            self.assertEqual(request.await_count, 2)
            self.assertEqual(request.await_args_list[-1].args[2]["inputMint"], MINT)
            self.assertEqual(request.await_args_list[-1].args[2]["amount"], str(provider.route.minimum))
        for bad in ("", None, TOKEN_PROGRAM, "unknown"):
            with self.subTest(bad=bad), patch.object(exchange, "_get", AsyncMock()) as no_quotes:
                with self.assertRaisesRegex(Blocked, "program"):
                    await exchange.check_order(None, provider, feeds, book,
                                               replace(order, token_program=bad), provider.balances, 1.)
                no_quotes.assert_not_awaited()
        provider = PumpRpc(sell=True)
        feeds.reprice.return_value.marks[MINT] = END / START
        sell = replace(order, action="HARD_STOP", decimals=6, price=END/START)
        with patch.object(exchange, "_get", AsyncMock(return_value=build(sell=True))):
            checked = await exchange.check_order(None, provider, feeds, book, sell, provider.balances, 1.)
            self.assertEqual(checked.prepared.rent, 0)
            self.assertEqual(checked.token_program, TOKEN_2022)
