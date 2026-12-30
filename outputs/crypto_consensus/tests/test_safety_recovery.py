"""Offline tests for the one-shot, report-only connection retry. No client or credentials."""
import asyncio
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass, replace
from email.utils import formatdate
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from data import feeds


NOW = 1_800_000_000
MINTS = ("A" * 44, "B" * 44, "C" * 44)


@dataclass(frozen=True)
class Token:
    mint: str
    observed_at: float = NOW
    audit_at: float | None = None
    pair: str = "synthetic"
    notes: tuple = ()
    contract_safe: bool | None = None


class Headers:
    def __init__(self, date, age):
        self.data = {"date": date, "age": age}

    def get_list(self, name):
        return self.data.get(name, [])

    def get(self, name, default=None):
        values = self.get_list(name)
        return values[0] if values else default


class Reply:
    def __init__(self, mint=MINTS[0], *, code=200, body=None, age=(), date=None, unsafe=False):
        self.status_code = code
        self.headers = Headers([formatdate(NOW, usegmt=True)] if date is None else date, age)
        self.body = body if body is not None else json.dumps({"mint": mint, "rugged": unsafe}).encode()

    async def aiter_bytes(self, size):
        yield self.body


class Transport:
    def __init__(self):
        self.pending = {}
        self.attempts = []

    def stream(self, method, url, **options):
        mint = url.split("/")[-2]
        assert method == "GET" and url == f"{feeds.RUG}/{mint}/report"
        self.attempts.append((mint, options.get("headers")))
        reply = self.pending[mint].pop(0)
        if isinstance(reply, Exception):
            raise reply
        return nullcontext(reply)


def offline():
    return feeds.httpx.ConnectTimeout("synthetic connection timeout")


class SafetyRecovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.feed = object.__new__(feeds.MarketFeeds)
        self.feed.client = Transport()
        self.feed.cooldown = {}
        self.feed._rug_active = None
        self.feed._rug_retry_blocked = False
        self.tapes = self.released = self.enriched = 0

        @asynccontextmanager
        async def tape(client, candidate):
            self.tapes += 1
            try:
                yield candidate.mint
            finally:
                self.released += 1

        async def enrich(client, c, data, pair, pending):
            self.assertEqual(pending, c.mint)
            self.enriched += 1
            return c

        def audit(c, report, at):
            self.assertEqual(c.mint, report["mint"])
            return replace(c, audit_at=at, contract_safe=report.get("rugged") is False)

        clock = SimpleNamespace(time=lambda: NOW, monotonic=lambda: 100.)
        for name, obj in (("prefetch_tape", tape), ("enrich", enrich), ("time", clock), ("_audit", audit)):
            self.enterContext(patch.object(feeds, name, obj))

    async def batch(self, scripts, order=None, ages=None, room=35):
        self.feed.client.pending = dict(zip(MINTS, scripts))
        self.feed.client.attempts.clear()
        self.sources = {}
        self.items = [Token(mint, NOW - (ages or {}).get(i, 0)) for i, mint in enumerate(MINTS[:len(scripts)])]
        order = list(range(len(self.items))) if order is None else order
        end = asyncio.get_running_loop().time() + room
        results = await self.feed._inspect_batch(self.items, order, end, self.sources)
        self.assertEqual(self.tapes, self.released)
        self.assertEqual(self.tapes, self.enriched)
        self.assertIsNone(self.feed._rug_active)
        return results

    async def test_one_retry_priority_and_only_missing_detail(self):
        a, b, c = MINTS
        rows = await self.batch([[offline()], [offline(), Reply(b)], [Reply(c)]], order=[2, 1, 0])
        self.assertEqual([x.mint for x in rows], [c, b, a])
        self.assertEqual([x.audit_at for x in rows], [NOW, NOW, None])
        self.assertEqual(self.feed.client.attempts, [(c, None), (b, None), (a, None),
                                                     (b, {"Cache-Control": "no-cache"})])
        self.assertEqual(self.sources, {"RugCheck detail": "1 connection timeout"})
        self.assertEqual(self.tapes, 3)

    async def test_persistent_outage_then_ordinary_recovery(self):
        rows = await self.batch([[offline(), offline()], [offline()]])
        self.assertTrue(all(x.audit_at is None for x in rows))
        self.assertEqual(len(self.feed.client.attempts), 3)
        self.assertEqual(self.sources, {"RugCheck detail": "2 connection timeouts"})
        await self.batch([[offline()], [offline()]])
        self.assertEqual(len(self.feed.client.attempts), 2)
        rows = await self.batch([[Reply()], [Reply(MINTS[1])]])
        self.assertTrue(all(x.audit_at == NOW for x in rows))
        self.assertEqual(len(self.feed.client.attempts), 2)
        self.assertEqual(self.sources, {})
        row, = await self.batch([[offline(), Reply(unsafe=True)]])
        self.assertFalse(row.contract_safe)
        self.assertEqual(row.audit_at, NOW)
        self.assertEqual(self.sources, {})

    async def test_refusals_never_retried(self):
        for reason in (403, 418, 429, 451, 500, 503, "malformed", "read", "stale"):
            self.feed.cooldown.clear()
            refusal = {"malformed": Reply(body=b"{"), "read": feeds.httpx.ReadTimeout("synthetic"),
                       "stale": Reply(age=["601"])}.get(reason, Reply(code=reason))
            rows = await self.batch([[offline()], [refusal]])
            self.assertEqual(len(self.feed.client.attempts), 2, reason)
            self.assertTrue(all(x.audit_at is None for x in rows))
            self.assertEqual(self.sources, {"RugCheck detail": "1 connection timeout"})
        self.feed.cooldown["api.rugcheck.xyz"] = 101
        row, = await self.batch([[]])
        self.assertFalse(self.feed.client.attempts)
        self.assertIsNone(row.audit_at)
        self.assertEqual(self.sources, {})

    async def test_retry_snapshot_and_body_guards(self):
        date = formatdate(NOW, usegmt=True)
        for bad in (Reply(date=[]), Reply(date=[date, date]), Reply(age=["1","2"]), Reply(age=["+1"]),
                    Reply(age=["601"]), Reply(date=[formatdate(NOW+1, usegmt=True)]),
                    Reply(MINTS[1]), Reply(body=b"{"), Reply(code=429), Reply(code=403),
                    Reply(body=b'{"mint":"wrong","mint":"'+MINTS[0].encode()+b'"}')):
            self.feed.cooldown.clear()
            self.feed._rug_retry_blocked = False
            row, = await self.batch([[offline(), bad]])
            self.assertIsNone(row.audit_at)
            self.assertEqual(len(self.feed.client.attempts), 2)
            self.assertEqual(self.sources, {})
        self.feed._rug_retry_blocked = False
        row, = await self.batch([[offline(), Reply(age=["600"])]])
        self.assertEqual(row.audit_at, NOW-600)

    async def test_no_direct_retry_or_insufficient_budget(self):
        self.feed.client.pending[MINTS[0]] = [offline()]
        row = await self.feed._inspect(Token(MINTS[0], audit_at=NOW))
        self.assertIsNone(row.audit_at)
        self.assertEqual(len(self.feed.client.attempts), 1)
        for room, ages in ((9, {}), (35, {1: 100}), (35, {1: -1})):
            await self.batch([[offline()], [Reply(MINTS[1])]], room=room, ages=ages)
            self.assertEqual(len(self.feed.client.attempts), 2)
            self.assertEqual(self.sources, {"RugCheck detail": "1 connection timeout"})

    async def test_local_deadline_and_late_refusal(self):
        tick = [100.]
        simulated = SimpleNamespace(
            get_running_loop=lambda: SimpleNamespace(time=lambda: tick[0]),
            Event=asyncio.Event, gather=asyncio.gather, create_task=asyncio.create_task,
            timeout=lambda seconds: nullcontext(), timeout_at=lambda deadline: nullcontext())
        self.enterContext(patch.object(feeds, "asyncio", simulated))
        for when, status, expected, missing in (
            (104.99, "OK", "OK", 2),
            (105., "OK", "ConnectTimeout", 3),
            (105.1, "OK", "ConnectTimeout", 3),
            (105., "local", "ConnectTimeout", 3),
            (105., "HTTP 429", "HTTP 429", 2),
            (105.1, "invalid report", "invalid report", 2),
        ):
            tick[0] = 100.
            calls = []

            async def call(url, age, *, recovery=False):
                calls.append((url, recovery))
                if not recovery:
                    tick[0] = 104.
                    return None, None, "ConnectTimeout"
                tick[0] = when
                if status == "local":
                    raise TimeoutError
                if status == "OK":
                    return {"mint": MINTS[2], "rugged": False}, NOW, status
                return None, None, status

            self.feed._fetch = call
            self.feed._rug_retry_blocked = False
            sources = {}
            rows = await self.feed._inspect_batch([Token(m) for m in MINTS], [2, 0, 1], 135., sources)
            self.assertEqual(len(calls), 4)
            self.assertEqual(calls[-1], (calls[0][0], True))
            self.assertEqual(sources, {"RugCheck detail": f"{missing} connection timeouts"})
            self.assertEqual(rows[0].audit_at, NOW if expected == "OK" else None)
            if expected != "OK":
                self.assertEqual(rows[0].notes, ("RugCheck: " + expected,))

    async def test_child_cancellation_drains_sibling(self):
        entered = asyncio.Event()
        released = asyncio.Event()

        async def call(url, age):
            if MINTS[0] in url:
                await entered.wait()
                raise asyncio.CancelledError
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                released.set()

        self.feed._fetch = call
        with self.assertRaises(asyncio.CancelledError):
            await self.batch([[], []])
        self.assertTrue(released.is_set())
        self.assertEqual(self.tapes, self.released)
        self.assertIsNone(self.feed._rug_active)
        self.assertEqual(self.enriched, 0)


if __name__ == "__main__":
    unittest.main()
