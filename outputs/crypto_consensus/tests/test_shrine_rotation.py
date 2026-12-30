"""Offline fallback timing and subscription isolation. All exchanges are local."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import json
import re
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch

import httpx

from data import shrine
from tests.test_shrine import NOW, TOKEN, MINT, POOL, SOL, MARK, address, packet, trade


OTHER = replace(TOKEN, pair=address(111), mint=address(112))


def evidence(token, start, stamp=NOW):
    return "\x1e".join([
        f'43{start}' + '[{"ok":true}]', f'43{start+1}' + '[{"ok":true}]',
        packet("token_update", dict(MARK, pool=token.pair, time=stamp)),
        *(packet("trade", trade(i, pool=token.pair, mint=token.mint, timestamp=stamp))
          for i in range(1, 11))])


SOL_ACK = "431" + json.dumps([{"ok": True, "snapshot": SOL}])


class ControlledPoll:
    """No external transport. The reader blocks until the test feeds it packets."""

    def __init__(self):
        self.handshakes = self.closed = self.reads = 0
        self.active = {"POST": 0, "GET": 0}
        self.peaks = {"POST": 0, "GET": 0}
        self.posts = asyncio.Queue()
        self.replies = asyncio.Queue()
        self.reading = asyncio.Event()
        self.can_write = asyncio.Event()
        self.can_write.set()

    async def __call__(self, req):
        method = req.method
        self.active[method] += 1
        self.peaks[method] = max(self.active[method], self.peaks[method])
        try:
            if "sid" not in req.url.params:
                self.handshakes += 1
                return httpx.Response(200, text='0{"sid":"fixture"}')
            if method == "POST":
                body = req.content.decode()
                if body == "41\x1e1":
                    self.closed += 1
                elif body != "40":
                    self.posts.put_nowait(body)
                    await self.can_write.wait()
                return httpx.Response(200, text="ok")
            if self.handshakes > getattr(self, "accepted", 0):
                self.accepted = self.handshakes
                return httpx.Response(200, text='40{"sid":"fixture"}')
            self.reads += 1
            self.reading.set()
            return httpx.Response(200, text=await self.replies.get())
        finally:
            self.active[method] -= 1

    async def topics(self):
        body = await asyncio.wait_for(self.posts.get(), 1.)
        return [json.loads(re.sub(r"^42\d*", "", p))[0] for p in body.split("\x1e")]


class RollingFallback(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.enabled = True
        self.enterContext(patch.object(shrine, "_enabled", lambda: self.enabled))
        self.enterContext(patch.object(shrine, "time", SimpleNamespace(
            time=lambda: self.now, monotonic=time.monotonic)))
        self.link = ControlledPoll()
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            trust_env=False, transport=httpx.MockTransport(self.link)))
        self.addAsyncCleanup(shrine.close_shrine, self.client)
        self.stage(TOKEN)
        self.feed = shrine._feeds[self.client]

    def stage(self, *tokens):
        shrine.watch_pools(self.client, list(tokens))

    async def start(self):
        self.assertIsNone(shrine.warm_fallback(self.client, TOKEN))
        self.assertEqual(await self.link.topics(), [shrine.SOL, shrine.PRICE, shrine.TRADES])
        await asyncio.wait_for(self.link.reading.wait(), 1.)
        self.assertEqual(self.link.active, {"GET": 1, "POST": 0})

    def test_no_start_on_unrelated_or_invalid_inputs(self):
        for c in (None, object(), OTHER, replace(TOKEN, observed_at=NOW-121),
                  replace(TOKEN, quote_mint=MINT), replace(TOKEN, source="mock")):
            self.assertIsNone(shrine.warm_fallback(self.client, c))
        self.assertIsNone(shrine.warm_fallback([], TOKEN))
        self.enabled = False
        shrine.warm_fallback(self.client, TOKEN)
        self.enabled = True
        self.feed.resume = time.monotonic() + 300
        shrine.warm_fallback(self.client, TOKEN)
        self.assertIsNone(self.feed.task)
        self.assertEqual(self.link.handshakes, 0)

    async def test_warm_only_starts_once_and_collects_during_slow_audit(self):
        await self.start()
        for _ in range(5):
            self.stage(TOKEN)
            self.assertIsNone(shrine.warm_fallback(self.client, TOKEN))
        arrived = self.feed.changed
        self.link.replies.put_nowait(SOL_ACK + "\x1e" + evidence(TOKEN, 2))
        await asyncio.wait_for(arrived.wait(), 1.)
        self.assertEqual(len(self.feed.rows(TOKEN)), 10)
        rows = await shrine.fallback(self.client, TOKEN, budget=.01)
        self.assertEqual(len(rows), 10)
        self.assertEqual((self.link.handshakes, self.link.reads), (1, 1))
        self.assertTrue(self.link.posts.empty())

    async def test_rotation_subscribes_before_a_quiet_get_returns(self):
        await self.start()
        self.stage(OTHER)
        self.assertEqual(await self.link.topics(),
                         ["unsubscribe", "unsubscribe_trades", shrine.PRICE, shrine.TRADES])
        self.assertEqual((self.link.handshakes, self.link.reads), (1, 1))
        self.assertTrue(self.link.replies.empty())
        self.link.replies.put_nowait("\x1e".join([SOL_ACK, evidence(TOKEN, 2), evidence(OTHER, 4)]))
        rows = await shrine.fallback(self.client, OTHER, budget=1.)
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(t["attributes"]["pool_address"] == OTHER.pair for t in rows))
        self.assertEqual(await shrine.fallback(self.client, TOKEN), [])
        self.assertFalse(any(pool == POOL for _, pool in self.feed.approved))
        self.assertEqual(self.link.peaks, {"GET": 1, "POST": 1})

    async def test_remove_and_readd_in_same_tick_invalidates_old_epoch(self):
        await self.start()
        before = asyncio.create_task(shrine.fallback(self.client, TOKEN, 2.7))
        await asyncio.sleep(0)
        self.stage(OTHER)
        self.stage(TOKEN)
        self.assertEqual(await asyncio.wait_for(before, 1.), [])
        self.assertEqual(await self.link.topics(),
                         ["unsubscribe", "unsubscribe_trades", shrine.PRICE, shrine.TRADES])
        # Old acks and trades, followed by valid new acks carrying stale trades.
        arrived = self.feed.changed
        self.link.replies.put_nowait("\x1e".join([SOL_ACK, evidence(TOKEN, 2),
                                                  evidence(TOKEN, 4, NOW - 1)]))
        await asyncio.wait_for(arrived.wait(), 1.)
        self.assertEqual(self.feed.rows(TOKEN), [])
        self.assertEqual(len(self.feed.pools[POOL].trades), 0)
        self.link.replies.put_nowait(evidence(TOKEN, 4))
        self.assertEqual(len(await shrine.fallback(self.client, TOKEN)), 10)

    async def test_writer_serializes_ping_and_rotation_and_drains_on_close(self):
        await self.start()
        self.link.can_write.clear()
        self.stage(OTHER)
        await self.link.topics()
        self.link.replies.put_nowait("2")
        self.stage(TOKEN, OTHER)
        await asyncio.sleep(0)
        self.assertEqual(self.link.active["POST"], 1)
        self.link.can_write.set()
        self.assertEqual(await asyncio.wait_for(self.link.posts.get(), 1.), "3")
        self.assertEqual(await self.link.topics(), [shrine.PRICE, shrine.TRADES])
        await shrine.close_shrine(self.client)
        self.assertEqual(self.link.active, {"GET": 0, "POST": 0})
        self.assertEqual(self.link.peaks, {"GET": 1, "POST": 1})
        self.assertEqual(self.link.closed, 1)

    async def test_pause_on_retired_topic_prohibits_further_writes(self):
        await self.start()
        self.stage(OTHER)
        await self.link.topics()
        self.link.replies.put_nowait('432[{"error":"rate_limited","retryAfterMs":180000}]')
        await asyncio.wait_for(self.feed.task, 1.)
        self.assertGreater(self.feed.resume - time.monotonic(), 175)
        self.assertEqual(self.link.closed, 0)
        self.assertEqual(await shrine.fallback(self.client, OTHER), [])
        self.assertIsNone(shrine.warm_fallback(self.client, OTHER))
        self.assertEqual(self.link.handshakes, 1)

    async def test_shutdown_during_rotation_honors_pause_and_drains_pending_write(self):
        await self.start()
        self.link.can_write.clear()
        self.stage(OTHER)
        await self.link.topics()
        paused = self.feed.changed
        self.link.replies.put_nowait(packet("subscription_error", {"retryAfterMs": 220000}))
        await asyncio.wait_for(paused.wait(), 1.)
        self.assertGreater(self.feed.resume - time.monotonic(), 215)
        self.assertEqual(self.link.active, {"GET": 0, "POST": 1})
        self.assertFalse(await shrine.fallback(self.client, OTHER))
        await asyncio.wait_for(shrine.close_shrine(self.client), 1.)
        self.assertEqual(self.link.active, {"GET": 0, "POST": 0})
        self.assertEqual(self.link.closed, 0)
        self.assertTrue(self.link.posts.empty())

    async def test_idle_timer_and_empty_list_close_no_extra_poll(self):
        with patch.object(shrine, "IDLE_SECONDS", .12):
            await self.start()
            await asyncio.wait_for(self.feed.task, 1.)
        self.assertEqual((self.link.reads, self.link.closed), (1, 1))
        self.assertEqual(self.feed.status, "standby")
        self.assertEqual(self.feed.resume, 0)
        self.link.reading.clear()
        await self.start()
        self.stage()
        await asyncio.wait_for(self.feed.task, 1.)
        self.assertEqual((self.link.reads, self.link.closed), (2, 2))
        self.assertEqual(self.link.active, {"GET": 0, "POST": 0})

    async def test_reconnect_cannot_replay_a_previous_sample(self):
        await self.start()
        self.link.replies.put_nowait(SOL_ACK + "\x1e" + evidence(TOKEN, 2))
        self.assertEqual(len(await shrine.fallback(self.client, TOKEN)), 10)
        self.stage()
        await asyncio.wait_for(self.feed.task, 2.)
        self.now += 30
        self.stage(TOKEN)
        self.link.reading.clear()
        await self.start()
        self.assertFalse(self.feed.rows(TOKEN))
        arrived = self.feed.changed
        self.link.replies.put_nowait(SOL_ACK + "\x1e" + evidence(TOKEN, 2))
        await asyncio.wait_for(arrived.wait(), 1.)
        self.assertFalse(self.feed.rows(TOKEN))
        self.assertEqual(self.link.handshakes, 2)
