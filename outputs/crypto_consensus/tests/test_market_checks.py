"""Read-only integration fixtures, including the Jupiter token-date regression."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from core.models import Batch
from core.pipeline import Pipeline
from core.storage import read
from core.voting_engine import VotingEngine
from data import market_checks as m
from data.mock import strong
from live.watch import WatchAccount
from tests.test_token2022 import mint_row, MINT, TOKEN_2022, TOKEN_PROGRAM, HEADER, tlv


class Checks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.rows, self.prices, self.trades = [mint_row()], {}, []
        self.candidate = strong(time.time(), source="live", mint=MINT, token_program=TOKEN_2022,
                                dex_id="pumpswap", quote_mint=m.WSOL)
        self.prices = {k: {"usdPrice": 1.1, "blockId": 10022, "createdAt": "2024-06-05T08:55:25.527Z"}
                       for k in (m.USDC, m.WSOL, MINT)}
        self.rpc_mutate = self.quote_mutate = lambda p: None
        self.extra_headers = {}
        self.code = 200
        self.client = await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.MockTransport(self.respond)))

    def respond(self, r):
        self.trades.append(r)
        if r.method == "POST":
            self.assertEqual(r.url.host, "api.mainnet-beta.solana.com")
            payload = json.loads(r.content)
            self.assertEqual(payload["method"], "getMultipleAccounts")
            self.assertEqual(payload["params"][1], {"commitment": "finalized", "encoding": "base64"})
            info = {"jsonrpc": "2.0", "id": payload["id"], "result": {
                        "context": {"slot": 10000}, "value": self.rows}}
            self.rpc_mutate(info)
        elif r.url.path == "/price/v3":
            self.assertEqual(r.url.host, "api.jup.ag")
            info = self.prices
        else:
            self.assertEqual((r.method, r.url.host, r.url.path), ("GET", "api.jup.ag", "/swap/v2/order"))
            params = r.url.params
            self.assertEqual(set(params), {"inputMint", "outputMint", "amount", "slippageBps"})
            self.assertEqual(params["slippageBps"], "75")
            as_buy = params["inputMint"] == m.USDC
            self.assertEqual(params["amount"], "500000" if as_buy else "1234567890123")
            info = {"inputMint": params["inputMint"], "outputMint": params["outputMint"],
                    "inAmount": params["amount"], "transaction": None,
                    "outAmount": "1234567890123" if as_buy else "482500"}
            self.quote_mutate(info)
        return httpx.Response(self.code, headers={"date": formatdate(usegmt=True), **self.extra_headers}, json=info)

    async def screen(self, **kwargs):
        return await m.screen(self.client, [replace(self.candidate, **kwargs)], 4, False)

    async def test_old_token_creation_date_is_not_payment_or_price_time(self):
        (token,), info = await self.screen()
        self.assertEqual(info["Jupiter"], "3/3 USD marks · two-way quote")
        self.assertEqual(info["Solana mint"], "1/1 verified")
        self.assertIn("0.50 → 0.482500", token.quote_check)
        self.assertEqual(token.token_program, TOKEN_2022)
        self.assertEqual(token.mint_check, "verified · restricted routes")
        self.assertEqual(token.mint_decimals, 6)
        self.assertTrue(token.contract_safe)
        self.assertEqual(len(self.trades), 4)

    async def test_sub_dollar_quote_math_is_not_a_fill_or_signed_order(self):
        r = await m.round_trip(self.client, MINT)
        self.assertEqual(r["input_usdc"], 0.5)
        self.assertEqual(r["quoted_return_usdc"], 0.4825)
        self.assertEqual(r["gap_pct"], 3.5)
        self.assertFalse(r["executed"])
        self.assertFalse(r["includes_wallet_fees"])
        self.assertEqual(len(self.trades), 2)
        self.assertTrue(all("taker" not in r.url.params for r in self.trades))

    async def test_stale_and_far_future_marks_never_count(self):
        for slot in (9819, 10097, True, "10000", 0, -7):
            self.prices[MINT]["blockId"] = slot
            (token,), info = await self.screen(contract_safe=False)
            self.assertEqual(info["Jupiter"], "2/3 USD marks")
            self.assertFalse(token.contract_safe)
            self.assertNotIn("USD 1", token.quote_check)

    async def test_missing_primary_audit_cannot_be_upgraded(self):
        (token,), _ = await self.screen(contract_safe=None)
        self.assertIsNone(token.contract_safe)
        self.assertEqual(len(self.trades), 2)
        d, _ = await VotingEngine().evaluate(token, {"positions": [], "equity": 500, "cash": 500})
        self.assertIn("RUG_GUARD", d.vetoes)

    async def test_unsupported_extension_and_program_mismatch_veto(self):
        (token,), _ = await self.screen(token_program=TOKEN_PROGRAM, mint_decimals=6)
        self.assertEqual(token.mint_check, "program mismatch")
        self.assertIsNone(token.mint_decimals)
        self.assertFalse(token.contract_safe)
        self.rows = [mint_row(HEADER + tlv(1, b""))]
        (token,), _ = await self.screen()
        self.assertFalse(token.contract_safe)
        d, _ = await VotingEngine().evaluate(token, {"positions": [], "equity": 500, "cash": 500})
        self.assertEqual(d.yes, 11)
        self.assertFalse(d.approved)
        self.assertIn("RUG_GUARD", d.vetoes)

    async def test_unsupported_quote_or_venue_has_no_probe(self):
        for changes in ({"dex_id":"raydium"},{"dex_id":""},{"dex_id":"another"},
                        {"quote_mint":MINT},{"quote_mint":""}):
            (token,), _ = await self.screen(**changes)
            self.assertIn("unsupported",token.mint_check)
            self.assertFalse(token.contract_safe)
        self.assertFalse([r for r in self.trades if r.url.path.endswith("order")])

    async def test_bad_batch_shape_overrides_clean_vendor(self):
        for fn in (lambda d:d.update(id="different"), lambda d:d.update(error={}),
                   lambda d:d["result"].update(value=[]), lambda d:d["result"].update(context={"slot": True})):
            self.rpc_mutate = fn
            (token,), info = await self.screen()
            self.assertFalse(token.contract_safe)
            self.assertNotIn("two-way", info["Jupiter"])

    async def test_429_cooldown_does_not_hit_provider_again(self):
        self.code = 429
        self.extra_headers = {"retry-after": "60"}
        (token,), _ = await self.screen()
        self.assertFalse(token.contract_safe)
        total = len(self.trades)
        _, info = await self.screen()
        self.assertEqual(len(self.trades), total)
        self.assertEqual(info["Solana mint"], "on cooldown")

    async def test_no_extra_jupiter_requests_during_wallet_session(self):
        (_,), info = await m.screen(self.client, [self.candidate], 0, True)
        self.assertIn("/build", info["Jupiter"])
        self.assertEqual(len(self.trades), 1)
        self.assertEqual(self.trades[0].method, "POST")

    async def test_never_accept_or_deliver_transaction_payload(self):
        for arg in ({"transaction": "unsafe"}, {"taker": "unsafe"}, {"inAmount": "123"},
                    {"outAmount": "0"}, {"outAmount": str(2**64)}, {"inputMint": "other"}):
            self.quote_mutate = lambda x: x.update(**arg)
            with self.assertRaises(m.Unavailable):
                await m.round_trip(self.client, MINT)
        for address in (m.USDC, None, "<html>", "not a token", "https://not-a-site.invalid"):
            with self.assertRaises(m.Unavailable):
                await m.round_trip(self.client, address)

    async def test_age_bad_date_redirect_oversize_and_failure_mode(self):
        for headers in ({"age":"300"}, {"date":"bad"}, {"Content-Length":str(2**22)},
                        {"Content-Encoding":"not-supported"}):
            self.extra_headers = headers
            with self.assertRaises(m.Unavailable):
                await m.round_trip(self.client, MINT)
        self.extra_headers, self.code = {"location":"https://example.invalid"},302
        with self.assertRaises(m.Unavailable):
            await m.round_trip(self.client, MINT)
        with patch.dict(os.environ, {"SOLANA_RPC_URL": "http://not-reached.invalid"}):
            (token,), _ = await self.screen()
            self.assertFalse(token.contract_safe)

    async def test_only_one_probe_per_batch_empty_and_duplicate_data(self):
        self.assertEqual((await m.screen(self.client, [], 1, False))[0], [])
        result, _ = await m.screen(self.client, [self.candidate] * 2, 0, False)
        self.assertTrue(all(not t.contract_safe for t in result))
        self.assertFalse([r for r in self.trades if r.url.path.endswith("order")])

    async def test_full_unsigned_watch_cycle_with_missing_key(self):
        with tempfile.TemporaryDirectory() as d, patch("data.local_access.refresh_query_access"):
            root = Path(d)
            pipe = Pipeline(root, WatchAccount(root), 30, "fixture")
            feeds = SimpleNamespace(client=self.client, scan=AsyncMock(return_value=Batch(
                source="live", candidates=[self.candidate])))
            await pipe.live_cycle(feeds)
            view = read(root / "status.json")
            self.assertFalse(view["paper"])
            # The synthetic pool ID is not a real mint/pool pair. Neither a
            # migration check nor Jupiter can certify the earlier demo route.
            row = view["scans"][0]
            self.assertFalse(row["migration_coverage"])
            self.assertFalse(row["quote_coverage"])
            self.assertIn("MACRO_CHIEF", row["vetoes"])
            self.assertEqual({v["agent"] for v in row["votes"] if v["vote"] == "YES"},
                             {"RUG_GUARD", "WHALE_TRACKER", "VOLUME_ANALYST", "DEV_WATCHER"})
            self.assertEqual(view["scans"][0]["token_program"], "Token-2022")
            self.assertFalse(view["scans"][0]["approved"])
            self.assertEqual(len(view["scans"][0]["votes"]), 12)
            self.assertIn("connect", view["sources"]["GMGN"])
            self.assertEqual(read(root / "signals.json")["candidates"][0]["token_program"], TOKEN_2022)

    async def test_timeout_keeps_veto_and_all_twelve_votes(self):
        with tempfile.TemporaryDirectory() as d, patch("data.local_access.refresh_query_access"), \
             patch("core.pipeline.screen", AsyncMock(side_effect=asyncio.TimeoutError)):
            root = Path(d)
            pipe = Pipeline(root, WatchAccount(root), 30, "fixture")
            feeds = SimpleNamespace(client=self.client, scan=AsyncMock(return_value=Batch(
                source="live", candidates=[self.candidate])))
            await pipe.live_cycle(feeds)
            row = pipe.status["scans"][0]
            self.assertEqual(len(row["votes"]), 12)
            self.assertIn("RUG_GUARD", row["vetoes"])
            self.assertFalse(row["entered"])
