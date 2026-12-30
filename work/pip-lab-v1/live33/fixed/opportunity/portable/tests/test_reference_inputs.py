"""Exercise the real planned public screen with only local, synthetic replies."""
import base64
import json
import unittest
from dataclasses import replace
from decimal import Decimal
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey
from solders.token.state import Mint

from core.models import Candidate
from data import market_checks as market
from data.reference_rate import reference_usdc


NOW, NS = 10000, 1_000_000_000
MINT, POOL, OTHER = (str(Pubkey.from_bytes(bytes([n]) * 32)) for n in (11, 12, 13))
TOKEN = Candidate(MINT, "TEST", 2., NOW-1, pair=POOL, dex_id="pumpswap", quote_mint=market.USDC)


class PublicReferenceInputs(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tick = NS
        self.calls = []
        clock = SimpleNamespace(time=lambda: NOW, monotonic=lambda: self.tick / NS)
        self.enterContext(patch.object(market, "time", clock))
        self.enterContext(patch.object(market, "_response_clock", lambda: self.tick))
        self.enterContext(patch.object(market, "os", SimpleNamespace(getenv=lambda _: None, urandom=bytes)))
        transport = httpx.MockTransport(self.reply)
        self.client = await self.enterAsyncContext(httpx.AsyncClient(transport=transport, trust_env=False))

    def reply(self, request):
        self.calls.append(request.method)
        if request.method == "POST":
            self.assertEqual(str(request.url).rstrip("/"), market.SOLANA)
            query = json.loads(request.content)
            self.assertEqual(query["method"], "getMultipleAccounts")
            self.assertEqual(query["params"], [[MINT], {"encoding": "base64", "commitment": "finalized"}])
            raw = bytes(Mint(None, 10**15, 6, True, None))
            row = dict(owner=market.TOKEN_PROGRAM, executable=False, space=len(raw), lamports=1461600,
                       data=[base64.b64encode(raw).decode("ascii"), "base64"])
            result = dict(context=dict(slot=self.slot), value=[row if self.valid_mint else None])
            body = json.dumps(dict(jsonrpc="2.0", id=query["id"], result=result))
        else:
            self.assertEqual((request.method, str(request.url).split("?")[0]), ("GET", market.PRICE))
            self.assertEqual(dict(request.url.params), {"ids": ",".join((market.WSOL, market.USDC, MINT))})
            marks = {m: dict(usdPrice=2., blockId=5000) for m in (market.WSOL, MINT)}
            if self.raw is not None:
                marks[market.USDC] = dict(usdPrice="RATE", blockId=self.block)
            body = json.dumps(marks).replace('"RATE"', self.raw or "null")
        age, date_age, transfer = self.clocks.get(request.method, (0, 0, 0))
        headers = {"Age": str(age), "Date": formatdate(NOW-date_age, usegmt=True)}

        class Stream(httpx.AsyncByteStream):
            async def __aiter__(stream):
                yield body.encode()
                self.tick += transfer

        return httpx.Response(200, headers=headers, stream=Stream())

    async def screen(self, *, opt=True, active=False, raw="0.9998", block=5000, slot=5000,
                     valid_mint=True, clocks=None, token=TOKEN):
        self.tick, self.calls = NS, []
        self.raw, self.block, self.slot = raw, block, slot
        self.valid_mint, self.clocks = valid_mint, clocks or {}
        kw = {} if opt is None else {"include_inputs": opt}
        out = await market.screen(self.client, [token], 0, active, True, **kw)
        self.assertCountEqual(self.calls, ["POST"] if active else ["POST", "GET"])
        self.assertEqual(len(out), 3 if opt is True else 2)
        return out

    def rate(self, token, proof, *, cycle=1, now=NOW, tick=None):
        return reference_usdc(token, proof, cycle=cycle, now=now,
                              tick_ns=self.tick if tick is None else tick)

    async def test_opt_in_keeps_ordinary_output_and_binds_upcoming_cycle(self):
        normal = await self.screen(opt=None)
        self.assertEqual(normal, await self.screen(opt=False))
        tokens, labels, (proof,) = await self.screen()
        self.assertEqual((tokens, labels), normal)
        token, = tokens
        self.assertEqual((token.mint_decimals, token.quote_usdc_price), (6, None))
        self.assertEqual((proof.cycle, proof.raw_usdc), (1, Decimal("0.9998")))
        self.assertEqual(self.rate(token, proof), .9998)
        for cycle in (0, 2, True):
            self.assertIsNone(self.rate(token, proof, cycle=cycle))
        for change in (dict(price=1.), dict(mint_decimals=9), dict(pair=OTHER), dict(observed_at=NOW)):
            self.assertIsNone(self.rate(replace(token, **change), proof))
        self.assertEqual((await self.screen(active=True))[2], (None,))

    async def test_slot_bounds_and_missing_inputs(self):
        for delta in (-181, -180, 96, 97):
            with self.subTest(delta=delta):
                (token,), _, (proof,) = await self.screen(block=5000+delta)
                expected = .9998 if -180 <= delta <= 96 else None
                self.assertEqual(self.rate(token, proof), expected)
        for extra in (dict(raw=None), dict(block=True), dict(slot=False), dict(slot=None),
                      dict(valid_mint=False)):
            with self.subTest(extra=extra):
                self.assertEqual((await self.screen(**extra))[2], (None,))

    async def test_exact_usdc_price_is_not_a_count_or_rounded_float(self):
        for raw in ("0.995", "1", "1.005"):
            (token,), _, (proof,) = await self.screen(raw=raw)
            self.assertEqual(self.rate(token, proof), float(raw))
        for raw in ("1.1", "0.994999999999999999", "1.005000000000000001", "1.000000000000000001"):
            with self.subTest(raw=raw):
                _, labels, proofs = await self.screen(raw=raw)
                self.assertEqual(labels["Jupiter"], "3/3 USD marks")
                self.assertEqual(proofs, (None,))
        for raw in ('"1"', "true", "null"):
            self.assertEqual((await self.screen(raw=raw))[2], (None,))

    async def test_header_age_includes_transfer_and_elapsed_queue_time(self):
        for method, ttl in (("POST", 30), ("GET", 60)):
            for age, date_age in ((ttl-3, 0), (0, ttl-3)):
                with self.subTest(method=method, age=age):
                    clocks = {method: (age, date_age, NS)}
                    (token,), _, (proof,) = await self.screen(clocks=clocks)
                    stamp = proof.mint_clock if method == "POST" else proof.price_clock
                    self.assertEqual((stamp.wall, stamp.tick_ns, stamp.age, stamp.date_age),
                                     (NOW, NS, age, date_age))
                    self.assertEqual(self.rate(token, proof, now=NOW+3, tick=4*NS), .9998)
                    self.assertIsNone(self.rate(token, proof, tick=4*NS+1))
                    self.assertIsNone(self.rate(token, proof, now=NOW+4))
            self.assertEqual((await self.screen(clocks={method: (ttl, 0, 1)}))[2], (None,))

    async def test_frozen_wall_cannot_extend_dex_budget(self):
        (token,), _, (proof,) = await self.screen(token=replace(TOKEN, observed_at=NOW-89))
        self.assertEqual(self.rate(token, proof, tick=2*NS), .9998)
        self.assertIsNone(self.rate(token, proof, tick=2*NS+1))
