"""Exercise the reference-only deadlines with deterministic in-memory quote replies."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core.models import Candidate, Plan
from data import entry_quotes as q


class ReferenceTiming(unittest.IsolatedAsyncioTestCase):
    async def screen(self, *, queue=0, service=100, lag=(0, 0), early=0,
                     frozen=False, refuse=None, block=None, guarded=True):
        tick = checks = 0
        calls, waits = [], []
        client = Mock(params={}, auth=None, headers={})
        client.build_request.return_value.headers = {}
        c = Candidate("test-mint", "SIM", .01, 1000, pair="test-pool", dex_id="pumpswap",
                      quote_mint=q.USDC, quote_status="verified", quote_full=True,
                      quote_at=998, exit_quote_at=999, tokens_quote_raw=8, return_quote_raw=9,
                      entry_quote_raw=7, quote_usdc_price=1., impact_pct=.1,
                      quote_pool="old", quote_mint_in_scope="old")

        @asynccontextmanager
        async def lock():
            nonlocal tick
            tick += queue
            yield

        async def advance(seconds):
            nonlocal tick
            ms = round(seconds * 1000)
            waits.append(ms)
            tick += max(0, ms - int(len(waits) <= early))

        def guard(token, rate):
            nonlocal tick, checks
            checks += 1
            if checks == lag[0]:
                tick += lag[1]
            if block and checks == block[0]:
                if isinstance(block[1], Exception):
                    raise block[1]
                return block[1]
            return token is c and rate == 1.

        async def respond(obj, method, url, *, ttl, auth, params):
            nonlocal tick
            self.assertIs(obj, client)
            self.assertEqual((method, url, ttl, auth), ("GET", q.route_preview.BUILD, 8, None))
            self.assertLess(len(calls), 2)
            leg = len(calls)
            src, dst, amount = [(q.USDC, c.mint, "500000"), (c.mint, q.USDC, "456789")][leg]
            self.assertEqual((params["inputMint"], params["outputMint"], params["amount"]),
                             (src, dst, amount))
            calls.append(tick)
            tick += service
            if refuse and len(calls) == refuse[0]:
                raise q.Unavailable(refuse[1])
            return {"outAmount": "500000"}

        def measure(data, point, candidate, src, dst, raw, *, usdc):
            return (456789 if src == q.USDC else 499999), 0.

        # Only module-local clock and transport bindings change. No actual wait or I/O.
        clock = SimpleNamespace(monotonic=lambda: tick / 1000,
                                time=lambda: 1000 if frozen else 1000 + tick / 1000)
        timers = SimpleNamespace(sleep=advance, timeout=Mock(wraps=asyncio.timeout))
        preview = SimpleNamespace(BUILD=q.route_preview.BUILD, params=q.route_preview.params,
                                  ImpactLimit=q.route_preview.ImpactLimit, measure=measure,
                                  eligible=lambda *_: True, priced=lambda *_: True,
                                  placeholder=lambda: "synthetic")
        with patch.multiple(q, _PACING={client: q._Pace(lock=lock())}, _COOL={}, time=clock,
                            asyncio=timers, _request=respond, _route=lambda *_: None,
                            mint_address=lambda _: True, route_preview=preview):
            options = {"reference_guard": guard} if guarded else {}
            result = await q.enrich_quotes(client, c, Plan(.50, .1), preview=True, usdc=1., **options)
        timers.timeout.assert_called_once_with(20)
        if not result.quote_full:
            self.assertIs(result.quote_full, False)
            self.assertEqual((result.quote_pool, result.quote_mint_in_scope), ("", ""))
            for field in ("quote_at", "exit_quote_at", "entry_quote_raw", "tokens_quote_raw",
                          "return_quote_raw", "quote_usdc_price", "impact_pct"):
                self.assertIsNone(getattr(result, field), field)
            self.assertNotEqual(result.quote_status, "verified")
        else:
            self.assertEqual((result.entry_quote_raw, result.tokens_quote_raw, result.return_quote_raw),
                             (500000, 456789, 499999))
        return result, calls, waits, checks

    async def test_processing_must_finish_before_twenty_seconds(self):
        # Four earlier 3.32 s legs consumed 13.28 s while this pair waited for the lock.
        for tail in (79, 80, 81, 100):
            with self.subTest(ms=19920 + tail):
                row, calls, _, _ = await self.screen(queue=13280, service=3320, lag=(6, tail))
                self.assertEqual(calls, [13280, 16600])
                self.assertEqual(row.quote_full, tail < 80)
                if tail >= 80:
                    self.assertIn("timed out", row.quote_status)

    async def test_deadline_inside_reverse_preflight(self):
        for lag in (99, 100, 101):
            with self.subTest(ms=19900 + lag):
                row, calls, _, _ = await self.screen(queue=15920, service=3980, lag=(4, lag))
                self.assertFalse(row.quote_full)
                self.assertEqual(calls, [15920, 19999] if lag == 99 else [15920])

    async def test_round_trip_clock_survives_frozen_wall(self):
        for lag in (9799, 9800, 9801):
            with self.subTest(ms=2200 + lag):
                row, calls, _, _ = await self.screen(lag=(6, lag), frozen=True)
                self.assertEqual(calls, [0, 2100])
                self.assertEqual(row.quote_full, lag <= 9800)
        for lag in (9900, 9901):
            with self.subTest(exit_at_ms=2100 + lag):
                row, calls, _, _ = await self.screen(lag=(4, lag), frozen=True)
                self.assertFalse(row.quote_full)
                self.assertEqual(calls, [0, 12000] if lag == 9900 else [0])
                self.assertIn("expired round trip", row.quote_status)

    async def test_spacing_is_measured_from_dispatch(self):
        row, calls, _, checks = await self.screen(lag=(2, 250))
        self.assertEqual((calls, checks), ([250, 2350], 6))
        self.assertEqual((row.quote_at, row.exit_quote_at), (1000.25, 1002.35))
        for early in (1, 2):
            with self.subTest(early=early):
                row, calls, waits, _ = await self.screen(early=early)
                self.assertEqual(waits, [2000, 1])
                self.assertEqual(calls, [0, 2100] if early == 1 else [0])
                self.assertEqual(row.quote_full, early == 1)

    async def test_guard_fails_closed_at_each_boundary(self):
        for site, count in enumerate([0, 0, 1, 1, 2, 2], start=1):
            for denial in (False, None, 1, RuntimeError()):
                with self.subTest(site=site, denial=repr(denial)):
                    row, calls, _, checked = await self.screen(block=(site, denial))
                    self.assertFalse(row.quote_full)
                    self.assertEqual((len(calls), checked), (count, site))
                    self.assertIn("expired market evidence", row.quote_status)

    async def test_no_fallback_or_partial_quote_after_refusal(self):
        for leg in (1, 2):
            for reason in ("HTTP 400", "rate limited"):
                with self.subTest(leg=leg, reason=reason):
                    row, calls, _, _ = await self.screen(refuse=(leg, reason))
                    self.assertFalse(row.quote_full)
                    self.assertEqual(len(calls), leg)
                    self.assertIn(reason, row.quote_status)

    async def test_existing_preview_without_reference_guard(self):
        row, calls, _, checks = await self.screen(guarded=False)
        self.assertTrue(row.quote_full)
        self.assertEqual((calls, checks), ([0, 2100], 0))

