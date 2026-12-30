"""Deterministic HTTP and clock fixtures. No real network or wallet access."""
import asyncio
from collections import Counter
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

from data import evidence, feeds, gecko_window as gate
from tests.test_shrine import NOW, POOL


class Adaptive(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tick = 5.
        clock = SimpleNamespace(time=lambda: NOW + self.tick, monotonic=lambda: self.tick)
        for mod in (gate, evidence, feeds):
            self.enterContext(patch.object(mod, "time", clock))
        self.enterContext(patch.object(gate, "asyncio", SimpleNamespace(
            Lock=asyncio.Lock, sleep=self.advance)))
        self.feed = await self.enterAsyncContext(feeds.MarketFeeds(httpx.MockTransport(self.reply)))
        self.client = self.feed.client
        gate.enable(self.client)
        self.window = gate.budget(self.client)
        self.starts = []
        self.code = 200
        self.retry = "60"

    async def advance(self, seconds):
        self.tick += seconds
        await asyncio.sleep(0)

    def reply(self, request):
        self.assertEqual(request.url.host, "api.geckoterminal.com")
        self.assertEqual(request.method, "GET")
        self.starts.append((self.tick, request.url.path.split("/")[-1]))
        return httpx.Response(self.code, json={"data": []}, headers={"retry-after":self.retry})

    async def tape(self):
        return (await evidence._fetch(self.client, POOL))[1]

    async def batch(self):
        return await asyncio.gather(*(self.tape() for _ in range(3)))

    def assert_reduced(self, cutoff=0):
        last_listing = float("-inf")
        for i, (at, kind) in enumerate(self.starts):
            if i < cutoff:
                continue
            if i:
                self.assertGreaterEqual(at-self.starts[i-1][0], gate.GAP-1e-7)
            span = [at-t for t,_ in self.starts[:i+1]]
            self.assertLessEqual(sum(d < gate.WINDOW-1e-7 for d in span), 4)
            self.assertLessEqual(sum(d < gate.BURST_WINDOW-1e-7 for d in span), 2)
            if kind != "trades":
                self.assertGreaterEqual(at - last_listing, 180)
                last_listing = at

    async def test_trade_throttle_is_client_scoped_and_reenable_cannot_reset_it(self):
        self.code = 429
        self.retry = "123"
        self.assertEqual(await self.tape(), "HTTP 429")
        gate.enable(self.client)
        self.assertIs(gate.budget(self.client), self.window)
        self.tick += 122
        self.assertEqual(await self.tape(), gate.COOLING)
        self.assertEqual(await self.feed._gecko("trending_pools"), ({}, "cooldown"))
        self.tick += 1
        self.code = 200
        self.assertEqual(await self.batch(), ["ok", "ok", gate.LIMITED])
        at = self.tick
        self.assertEqual(await self.tape(), gate.LIMITED)
        self.assertEqual(self.tick, at)
        self.assertEqual(len(self.starts), 3)
        self.assert_reduced(1)
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.reply)) as other:
            gate.enable(other)
            self.assertEqual([(await evidence._fetch(other, POOL))[1] for _ in range(3)], ["ok"]*3)

    async def test_discovery_429_throttles_tape_and_listing_stays_optional(self):
        self.code = 429
        self.assertEqual(await self.feed._gecko("trending_pools"), ({}, "HTTP 429"))
        self.assertEqual(await self.tape(), gate.COOLING)
        self.tick += 61
        self.code = 200
        self.assertEqual(await self.feed._gecko("new_pools"), ({}, "deferred"))
        self.assertEqual(await self.batch(), ["ok", "ok", gate.LIMITED])
        self.tick += 30
        self.assertEqual(await self.batch(), ["ok", "ok", gate.LIMITED])
        self.assert_reduced(1)

    async def test_short_retry_retains_all_previously_booked_starts(self):
        self.retry = "1"
        for _ in range(6):
            self.assertEqual(await self.tape(), "ok")
        self.code = 429
        self.assertEqual(await self.tape(), "HTTP 429")
        self.code = 200
        self.tick += 23
        self.assertEqual(await self.tape(), gate.LIMITED)
        # The first of seven calls expiring is not enough. Four must expire.
        self.tick = self.starts[0][0] + gate.WINDOW - 1.5
        self.assertEqual(await self.tape(), gate.LIMITED)
        self.assertEqual(len(self.starts),7)
        release = self.starts[3][0] + gate.WINDOW
        self.tick = release - .5
        self.assertEqual(await self.tape(),"ok")
        self.assertGreaterEqual(self.tick, release)
        self.assert_reduced(7)

    async def test_other_errors_consume_the_window_without_reducing_it(self):
        self.code=503
        for _ in range(7):
            self.assertEqual(await self.tape(), "HTTP 503")
        self.assertEqual(await self.tape(), gate.LIMITED)
        self.tick += 70
        self.assertEqual(await self.batch(), ["HTTP 503"]*3)
        self.assertEqual(len(self.starts),10)

    async def test_failures_still_count_and_local_deferral_never_makes_a_retry(self):
        self.code=429
        await self.tape()
        self.tick+=62
        self.code=503
        self.assertEqual(await self.batch(), ["HTTP 503", "HTTP 503", gate.LIMITED])
        self.tick+=30
        self.assertEqual(await self.batch(), ["HTTP 503", "HTTP 503", gate.LIMITED])
        self.tick+=25
        before=self.tick
        self.assertEqual(await self.batch(), [gate.LIMITED]*3)
        self.assertEqual(self.tick,before)
        self.assertEqual(len(self.starts),5)
        self.assert_reduced(1)

    async def test_repeated_jitter_does_not_starve_trade_or_discovery(self):
        self.code=429
        await self.tape()
        self.code=200
        rounds = []
        for i in range(120):
            self.tick = 70 + 30*i + (0, .45, -.35, .25, 0)[i%5]
            await self.feed._gecko("new_pools")
            await self.feed._gecko("trending_pools")
            self.tick += (.9, .4, .7, 1, .5)[i%5]
            rounds.append(await self.batch())
        self.assert_reduced(1)
        kinds=Counter(k for _,k in self.starts[1:])
        self.assertGreaterEqual(kinds["trades"],190)
        self.assertGreaterEqual(kinds["trending_pools"],6)
        self.assertGreaterEqual(kinds["new_pools"],5)
        self.assertGreaterEqual(sum(r[0]=="ok" for r in rounds),112)
        self.assertTrue(all(r[2]==gate.LIMITED for r in rounds))

    async def test_excess_read_returns_before_queued_read_and_cancellation_frees_slot(self):
        self.window.throttled()
        self.assertEqual(await self.tape(), "ok")
        waiting = asyncio.Event()

        async def block(_):
            waiting.set()
            await asyncio.Event().wait()

        with patch.object(gate.asyncio, "sleep", block):
            second = asyncio.create_task(self.tape())
            try:
                await asyncio.wait_for(waiting.wait(), 1)
                self.assertEqual(await asyncio.wait_for(self.tape(), 1), gate.LIMITED)
                self.assertFalse(second.done())
            finally:
                second.cancel()
                await asyncio.gather(second, return_exceptions=True)
        self.assertEqual(len(self.starts), 1)
        self.assertEqual(await self.tape(), "ok")
        self.assertEqual(len(self.starts), 2)

    async def test_concurrent_secondary_limit_does_not_escape_cooldown(self):
        self.window.throttled()
        self.assertEqual(await self.tape(), "ok")
        async def concurrent_throttle(seconds):
            self.tick+=seconds
            evidence.gecko_backoff(self.client, "90")
            evidence.gecko_backoff(self.client, "2")
        with patch.object(gate.asyncio, "sleep", concurrent_throttle):
            self.assertEqual(await self.tape(), gate.COOLING)
        self.tick+=80.
        self.assertEqual(await self.tape(), gate.COOLING)
        self.assertEqual(len(self.starts),1)
        self.tick+=11.
        self.assertEqual(await self.batch(), ["ok", "ok", gate.LIMITED])

    async def simulate(self, *, adaptive, jitter=False, rounds=46):
        """Synthetic service allows five starts per rolling minute. No HTTP."""
        self.tick = 5.
        window = gate.GeckoWindow()
        starts=[]
        totals=Counter()
        cool_until=0.
        def request(kind):
            nonlocal cool_until
            self.assertGreaterEqual(self.tick, cool_until)
            starts.append((self.tick,kind))
            if sum(self.tick-t < 60 for t,_ in starts)>5:
                totals["429"]+=1
                cool_until=self.tick+60.
                if adaptive:
                    window.throttled()
                return False
            totals[kind]+=1
            return True
        for i in range(rounds):
            self.tick=5.+30*i
            if jitter:
                self.tick+=(0, .45, -.35, .25, 0)[i%5]
            for kind in ("new_pools","trending_pools"):
                if self.tick>=cool_until and window.discover(kind):
                    request("listing")
            self.tick+=(.9,.4,.7,1,.5)[i%5] if jitter else .5
            # A 46-scan fixture can represent 136 opportunities.
            for j in range(2 if i in (20,34) else 3):
                started=self.tick
                reason=await window.trade(lambda:self.tick<cool_until)
                self.assertLessEqual(self.tick-started,gate.WAIT+.001)
                if reason:
                    totals[reason]+=1
                elif request("sample") and j==0:
                    totals["first"]+=1
        return totals

    async def test_fixed_and_uneven_scans_under_five_per_minute(self):
        for jitter in (False,True):
            previous=await self.simulate(adaptive=False,jitter=jitter)
            reduced=await self.simulate(adaptive=True,jitter=jitter)
            self.assertEqual(reduced["429"],1)
            self.assertGreater(previous["429"],reduced["429"])
            self.assertGreater(reduced["sample"],previous["sample"])
            self.assertGreater(reduced["first"],previous["first"])
            self.assertGreater(reduced["listing"],1)
