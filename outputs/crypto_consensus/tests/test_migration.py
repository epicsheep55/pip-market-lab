"""Offline Pump migration tests. No keys, market access or transaction endpoints."""
import base64
import json
import os
import struct
import time
import unittest
from dataclasses import replace
from email.utils import formatdate
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey
from solders.token.state import Mint, TokenAccount, TokenAccountState

from core.models import Candidate
from data.migration import MIGRATION_TTL, enrich_migration
from live.tokens import IMMUTABLE_OWNER, TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL

# Fixed PDA vector from a public PumpSwap pool, with synthetic account bodies.
MINT = "9Dhqtqn6CbMobNBcEZVDD6MUNJjsxdx4RNrtKWAUSoLC"
POOL = "3EEzxPgc5z3Ezx1YmqmxYEko96hohke8DXpNQAq9qnTC"
USDC_POOL = "8YKapDhWZRfPVVefMQB6ocZGj5M89ADUfCNB4zjF3KMd"
PUMP = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
SWAP = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
AUTHORITY = "6z2NnLQtoHfH5K2C5v7UdTfygM4BzAWETdtVVLQvtLCa"
KEYS = [
    "SysvarC1ock11111111111111111111111111111111",
    "9bNqg8tRavNzgLDVijBpoz2dhzHV6HJss4iSVn6zL5Ed",
    POOL,
    "ADyA8hdefvWN2dbGGWFotbzWxrAvLW83WG6QCVXvJKqw",
    MINT,
    "2imoFJogwGjdhKv3RpCW61uou9CLgzfnUXo3rhniZ4R7",
    "99gneDPivrBeqZJCzzH2Rk5jWoB5ScvQ6uRxPxTPAs7h",
    "GY1TSNuy9qU2Dx2DqDWPd4W4h2k1sKKdUxqLf5yu8f3Y",
]
SLOT = 123456
key = Pubkey.from_string


def account(program, raw):
    return {"owner": program, "lamports": 1_000_000, "executable": False, "space": len(raw),
            "data": [base64.b64encode(raw).decode("ascii"), "base64"]}


def fixture(stamp, program=TOKEN_PROGRAM, quote=WSOL):
    pool, bump, lp = POOL, 255, "69pMHun2qMxAoivjbF6neCWkkjCuSzPjHi3SEwDKM9fQ"
    vaults = KEYS[5:]
    if quote == USDC:
        pool, bump, lp = USDC_POOL, 252, "FtutQRyYzunGpJ6j6bsLVpZRKC4F7yHoxEe3tCV7hdBe"
        vaults = ["HuZeVXsqfbfXuZUFndLhKXpxP88wdxPXPAAnsr81k1je",
                  "5uRa1NiPE6rVoSAFwdWpgR5t9geiGf77sQm7N4Gcf4Cp",
                  "3iJxsqySXnuSq7xQx4gokZT2RrcFy2iC9iBNTY9CY7tJ"]
    index = int(program == TOKEN_2022)
    curve = (bytes.fromhex("17b7f83760d8ac60") + struct.pack("<5Q?", 0, 0, 0, 0, 1000, True)
             + bytes(34) + (bytes(32) if quote == WSOL else bytes(key(quote))))
    swap = (bytes.fromhex("f19a6d0411b16dbc") + struct.pack("<BH", bump, 0) +
            b"".join(bytes(key(k)) for k in (AUTHORITY, MINT, quote, lp, vaults[index], vaults[2]))
            + struct.pack("<Q", 1500) + bytes(90))
    config = bytes.fromhex("95089ccaa0fcb0d9") + bytes(941)
    mint = bytes(Mint(None, 1000, 6, True, None))

    def vault(asset, owner):
        state = TokenAccount(key(asset), key(pool), 500, None, TokenAccountState.Initialized, None, 0, None)
        return account(owner, bytes(state) + (IMMUTABLE_OWNER if owner == TOKEN_2022 else b""))

    values = [account("Sysvar1111111111111111111111111111111111111", struct.pack("<QqQQq", SLOT, 0, 0, 0, stamp)),
              account(PUMP, curve), account(SWAP, swap), account(SWAP, config), account(program, mint),
              None, None, vault(quote, TOKEN_PROGRAM)]
    values[5 + index] = vault(MINT, program)
    return values


def change(accounts, index, offset, data):
    obj = accounts[index]
    raw = bytearray(base64.b64decode(obj["data"][0]))
    raw[offset:offset + len(data)] = data
    accounts[index] = account(obj["owner"], raw)


class MigrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.stamp = int(time.time()) - 4
        self.token = Candidate(MINT, "EXAMPLE", 0.002, time.time(), pair=POOL,
                               quote_mint=WSOL, dex_id="pumpswap")
        self.accounts = fixture(self.stamp)
        self.calls = 0
        self.slot = SLOT
        self.rpc = {}
        self.code = 200
        self.age = 0

    async def check(self, candidate=None):
        def handle(request):
            self.calls += 1
            query = json.loads(request.content)
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.url.host, "api.mainnet-beta.solana.com")
            self.assertEqual(query["method"], "getMultipleAccounts")
            if (candidate or self.token).quote_mint == WSOL:
                self.assertEqual(query["params"][0], KEYS)
            self.assertEqual(query["params"][1], {"encoding": "base64", "commitment": "finalized"})
            body = {"jsonrpc": "2.0", "id": query["id"],
                    "result": {"context": {"slot": self.slot}, "value": self.accounts}, **self.rpc}
            return httpx.Response(self.code, headers={"date": formatdate(usegmt=True), "age": str(self.age)},
                                  json=body)

        with patch.dict(os.environ, {"SOLANA_RPC_URL": ""}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handle), trust_env=False) as client:
                return await enrich_migration(client, candidate or self.token)

    async def test_one_finalized_read_exact_pool_and_timestamp(self):
        for program in (TOKEN_PROGRAM, TOKEN_2022):
            self.accounts = fixture(self.stamp, program)
            c = await self.check()
            self.assertIs(c.migration_verified, True)
            self.assertEqual((c.migration_mint, c.migration_pool, c.migration_at), (MINT, POOL, self.stamp))
            self.assertIn("finalized", c.migration_source)
            self.assertEqual(c.token_program, self.token.token_program)
        self.assertEqual(self.calls, 2)

    async def test_usdc_requires_matching_curve_quote(self):
        c = replace(self.token, pair=USDC_POOL, quote_mint=USDC)
        self.accounts = fixture(self.stamp, quote=USDC)
        self.assertIs((await self.check(c)).migration_verified, True)
        change(self.accounts, 1, 83, bytes(32))
        self.assertIs((await self.check(c)).migration_verified, False)

    async def test_uncovered_stale_or_mock_clears_proof_without_io(self):
        prior = replace(self.token, migration_verified=True, migration_mint=MINT, migration_pool=POOL,
                        migration_source="old", migration_at=self.stamp)
        for fields in ({"source": "mock"}, {"dex_id": "raydium"}, {"quote_mint": ""},
                       {"observed_at": 0}, {"pair": ""}, {"mint": "invalidpump"}):
            c = await self.check(replace(prior, **fields))
            self.assertIsNone(c.migration_verified)
            self.assertEqual((c.migration_at, c.migration_source, c.migration_mint, c.migration_pool),
                             (None, "", "", ""))
        self.assertEqual(self.calls, 0)

    async def test_noncanonical_pair_rejected_before_network(self):
        c = await self.check(replace(self.token, pair=USDC_POOL))
        self.assertIs(c.migration_verified, False)
        self.assertEqual(self.calls, 0)

    async def test_rejects_wrong_program_or_owner(self):
        for i in (1, 2, 3, 5, 7):
            self.accounts = fixture(self.stamp)
            self.accounts[i]["owner"] = MINT
            self.assertIs((await self.check()).migration_verified, False)
        self.accounts = fixture(self.stamp)
        self.assertIs((await self.check(replace(self.token, token_program=TOKEN_2022))).migration_verified, False)

    async def test_explicit_negative_evidence(self):
        cases = [(1, 0, b"X"), (1, 48, bytes(1)), (1, 24, b"X"), (1, 83, b"X"),
                 (2, 203, bytes(8)), (3, 0, b"X"), (3, 56, bytes([8])), (3, 56, bytes([16]))]
        cases.extend((2, i, b"X") for i in (0, 8, 9))
        cases.extend((2, i, bytes(32)) for i in (11, 43, 75, 107, 139, 171))
        for i in (5, 7):
            cases.extend([(i, 0, b"X"), (i, 32, b"X"), (i, 64, bytes(8)), (i, 108, bytes([2]))])
        for i, offset, data in cases:
            with self.subTest(account=i, byte=offset, data=data):
                self.accounts = fixture(self.stamp)
                change(self.accounts, i, offset, data)
                c = await self.check()
                self.assertIs(c.migration_verified, False)
                self.assertEqual((c.migration_at, c.migration_pool, c.migration_mint), (self.stamp, "", ""))

    async def test_paused_exchange_beats_missing_reserve_and_unrelated_flags_do_not_pause_swaps(self):
        change(self.accounts, 3, 56, bytes([7]))
        self.assertIs((await self.check()).migration_verified, True)
        change(self.accounts, 3, 56, bytes([16]))
        self.accounts[7] = None
        c = await self.check()
        self.assertIs(c.migration_verified, False)
        self.assertIn("paused", c.migration_status)

    async def test_untrusted_clock_and_missing_reserve_erase_an_earlier_approval(self):
        prior = await self.check()
        self.accounts[0]["owner"] = MINT
        c = await self.check(prior)
        self.assertIsNone(c.migration_verified)
        self.assertIn("clock", c.migration_status)
        self.accounts = fixture(self.stamp)
        self.accounts[7] = None
        c = await self.check(prior)
        self.assertIsNone(c.migration_verified)
        self.assertIn("quote reserve", c.migration_status)
        self.assertEqual((c.migration_at, c.migration_pool, c.migration_mint), (None, "", ""))

    async def test_stale_future_or_mismatched_bank_not_trusted(self):
        for stamp in (self.stamp - MIGRATION_TTL, self.stamp + 600):
            self.accounts = fixture(stamp)
            self.assertIsNone((await self.check()).migration_verified)
        self.accounts = fixture(self.stamp)
        self.slot += 1
        self.assertIsNone((await self.check()).migration_verified)

    async def test_malformed_or_missing_data_is_unknown(self):
        for i in (0, 1, 2, 3, 4, 5, 7):
            self.accounts = fixture(self.stamp)
            self.accounts[i] = None
            self.assertIsNone((await self.check()).migration_verified)
        self.accounts = fixture(self.stamp)
        self.accounts[2]["data"][0] = "!!!"
        self.assertIsNone((await self.check()).migration_verified)
        self.accounts = fixture(self.stamp)
        self.accounts[2]["space"] = 175
        self.assertIsNone((await self.check()).migration_verified)

    async def test_rpc_errors_are_unknown_and_do_not_echo_remote_text(self):
        for rpc in ({"id": "wrong"}, {"result": {}}, {"error": {"message": "remote_detail"}}):
            self.rpc = rpc
            c = await self.check()
            self.assertIsNone(c.migration_verified)
            self.assertNotIn("remote_detail", c.migration_status)
        self.rpc = {}
        self.age = 999
        self.assertIsNone((await self.check()).migration_verified)
        self.age = 0
        self.code = 429
        self.assertIsNone((await self.check()).migration_verified)
