"""Public scanner response freshness through the last byte and EOF.

The client is an in-memory object. These examples test transport only.
"""
import json
from contextlib import asynccontextmanager
from decimal import Decimal
from email.utils import formatdate
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from weakref import WeakKeyDictionary

from data import market_checks as market


NOW = 1_700_000_000
SECOND = 1_000_000_000
BUILD = "https://api.jup.ag/swap/v2/build"
ORDER = {
    "router": "metis", "swapMode": "ExactIn", "inputMint": "mock-input",
    "outputMint": "mock-output", "inAmount": "500000", "outAmount": "1000000",
    "otherAmountThreshold": "992600", "slippageBps": 74, "priceImpact": -0.25,
    "routePlan": [{"percent": 100, "bps": 10000, "swapInfo": {
        "inputMint": "mock-input", "outputMint": "mock-output", "inAmount": "500000",
        "outAmount": "1000000", "label": "Pump.fun Amm", "ammKey": "mock-market"}}]}
WIRE = json.dumps(ORDER, separators=(",", ":")).encode()


class Clock:
    def __init__(self):
        self.ns = 0
        self.jump = 0

    def time(self):
        return NOW + self.ns / SECOND + self.jump

    def monotonic_ns(self):
        return 10 * SECOND + self.ns

    def monotonic(self):
        return self.monotonic_ns() / SECOND


class MemoryResponse:
    def __init__(self, clock, body, age, date_age, delays, jump, status, headers):
        self.clock, self.body = clock, body
        self.headers = {"content-length": str(len(body))}
        if age is not None:
            self.headers["age"] = str(age)
        if date_age is not None:
            self.headers["date"] = formatdate(NOW - date_age, usegmt=True)
        self.headers.update(headers or {})
        self.delays, self.jump, self.status_code = delays, jump, status
        self.started = self.finished = False

    async def aiter_bytes(self, chunk_size):
        assert chunk_size == 16384
        self.started = True
        self.clock.ns += self.delays[0]
        yield self.body[:7]
        self.clock.jump = self.jump
        self.clock.ns += self.delays[1]
        yield self.body[7:]
        self.clock.ns += self.delays[2]
        self.finished = True


class MemoryClient:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    @asynccontextmanager
    async def stream(self, method, url, **kwargs):
        self.calls += 1
        assert self.calls == 1 and kwargs["follow_redirects"] is False
        assert kwargs["headers"]["Accept-Encoding"] == "identity"
        yield self.response


class ResponseAge(IsolatedAsyncioTestCase):
    async def read(self, *, url=market.QUOTE, ttl=8, body=WIRE, age=None, date_age=0,
                   delays=(0, 0, 0), jump=0, status=200, headers=None, failure=None,
                   started=True, finished=True):
        clock = Clock()
        response = MemoryResponse(clock, body, age, date_age, delays, jump, status, headers)
        client = MemoryClient(response)
        method = "POST" if url == market.SOLANA else "GET"
        with (patch.object(market, "time", clock), patch.object(market, "_response_clock", clock.monotonic_ns),
              patch.object(market, "_COOL", WeakKeyDictionary())):
            try:
                result = await market._request(client, method, url, ttl=ttl)
            except market.Unavailable as exc:
                self.assertEqual(str(exc), failure)
                result = None
            else:
                self.assertIsNone(failure, "A response out of bounds was accepted")
                self.assertIsInstance(result, dict)
        self.assertEqual(client.calls, 1)
        self.assertIs(response.started, started)
        self.assertIs(response.finished, finished)
        return result

    async def test_each_wait_counts_including_final_eof(self):
        for pos in range(3):
            for age, date_age in ((None, 7), (7, 0), (7, 7)):
                for ns in (SECOND-1, SECOND, SECOND+1):
                    with self.subTest(pos=pos, age=age, date_age=date_age, ns=ns):
                        delays = [0, 0, 0]
                        delays[pos] = ns
                        await self.read(age=age, date_age=date_age, delays=delays,
                                        failure="stale or invalid response" if ns > SECOND else None)

    async def test_each_public_ttl_and_response_shape(self):
        order = await self.read()
        self.assertEqual(order["otherAmountThreshold"], "992600")
        self.assertEqual(order["priceImpact"], Decimal("-0.25"))
        self.assertIsInstance(order["priceImpact"], Decimal)
        rpc = {"jsonrpc":"2.0", "id":1, "result":{"context":{"slot":8000}, "value":[]}}
        marks = {"mock-input":{"usdPrice":1.0,"blockId":8000}}
        build = {"swapMode":"ExactIn","inAmount":"500000","outAmount":"1000000",
                 "priceImpactPct":"0.0025","routePlan":ORDER["routePlan"]}
        for url, ttl, payload in ((market.QUOTE,8,ORDER), (market.QUOTE,15,ORDER),
                                  (BUILD,8,build), (market.PRICE,60,marks), (market.SOLANA,30,rpc)):
            with self.subTest(url=url, ttl=ttl):
                wire = json.dumps(payload).encode()
                args = dict(url=url, ttl=ttl, age=ttl-1, date_age=ttl-1, body=wire)
                got = await self.read(delays=(100_000_000,900_000_000,0), **args)
                self.assertEqual(got, payload)
                if url == market.PRICE:
                    self.assertIsInstance(got["mock-input"]["usdPrice"], float)
                await self.read(delays=(100_000_000,900_000_000,1),
                                failure="stale or invalid response", **args)

    async def test_wall_shifts_and_elapsed_rollback(self):
        await self.read(age=6, date_age=6, delays=(0, SECOND,0), jump=120)
        await self.read(age=7, date_age=0, delays=(0, SECOND+1,0), jump=-120,
                        failure="stale or invalid response")
        await self.read(delays=(0,0,-1),failure="stale or invalid response")
        await self.read(age=8)
        await self.read(age=8,delays=(0,0,1),failure="stale or invalid response")

    async def test_original_header_and_error_behavior(self):
        await self.read(date_age=-5,age="00",headers={"content-encoding":"identity"})
        await self.read(headers={"date":formatdate(NOW, usegmt=True).replace("GMT", "+0000")})
        for bad in (dict(age=9),dict(date_age=9),dict(date_age=-6),
                    dict(headers={"content-encoding":"gzip"}),
                    dict(headers={"content-encoding":"Identity"}),
                    dict(headers={"content-length":str(196609)})):
            with self.subTest(fields=bad):
                await self.read(started=False,finished=False,failure="stale or invalid response",**bad)
        for bad, reason in ((dict(date_age=None),"unavailable"),(dict(age="bad"),"unavailable"),
                            (dict(status=429),"rate limited"),(dict(status=403),"HTTP 403")):
            await self.read(started=False,finished=False,failure=reason,**bad)
        await self.read(body=b"z"*196609, headers={"content-length":"10"}, age=8,
                        delays=(0,1,0), finished=False, failure="oversized response")
        await self.read(body=b'{"x":1,"x":2}',failure="unavailable")
        await self.read(body=b'[]',failure="invalid response")
