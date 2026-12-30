"""Extra public discovery uses IDs only and no additional Binance requests."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx

from agents.market import accumulation_signal, volume_signal
from core.models import Candidate
from data import public_context as pc
from data.discovery import SKIP
from tests.test_public_context import NOW, active, listing, mint, response


def ids(*rows):
    return pc._flow_ids(pc._index(rows))


class TrendReserve(unittest.TestCase):
    def test_deduplicate_before_filtering_and_reject_ambiguous_identifiers(self):
        good = active(mint(1))
        ambiguous = active(mint(2))
        bad = [ambiguous, dict(ambiguous, count5mBuy="invalid"),
               active(mint(3), chainId="56"), active(mint(4), protocols=[1001, 1009]),
               active(mint(5), protocols=["1001"]), active(mint(6), protocols=[1001.0]),
               active(mint(7), protocols=None), active(mint(8), protocols=[]),
               active(mint(9), protocols=[1009]), active(mint(10), protocols=[True]),
               active("0" * 44), active("1" * 43), {}, None, *map(active, SKIP)]
        self.assertEqual(ids(good, *bad), (mint(1),))
        self.assertFalse(pc._flow_ids({mint(3): good}))
        self.assertFalse(ids(good, good))

    def test_rejects_malformed_or_inconsistent_aggregates(self):
        for field in ("count5m", "count5mBuy", "count5mSell", "uniqueTrader5m",
                      "volume5m", "volume5mBuy", "volume5mSell", "liquidity", "percentChange5m"):
            for value in (None, True, {}, [], "-nan", float("nan"), float("inf"),
                          "0x100", "1e5", "-" * 5, 10**100, "9" * 75):
                with self.subTest(field=field, value=value):
                    self.assertFalse(ids(active(**{field: value})))
        for diff in (dict(count5m=101), dict(count5mBuy=0, count5mSell=100),
                     dict(count5m="19", count5mBuy=13, count5mSell=6, uniqueTrader5m=10),
                     dict(uniqueTrader5m=9), dict(uniqueTrader5m=101),
                     dict(uniqueTrader5m="50.1"), dict(volume5m="4000.02"),
                     dict(volume5m="999", volume5mBuy=751, volume5mSell=248),
                     dict(volume5mBuy=749, volume5mSell=3251),
                     dict(volume5mSell=0, volume5mBuy=4000),
                     dict(liquidity="24999.99"), dict(percentChange5m="-101"),
                     dict(percentChange5m=-101)):
            with self.subTest(diff):
                self.assertFalse(ids(active(**diff)))
        borderline = active(mint(8), liquidity="25000", volume5m=1000, volume5mBuy=750,
                            volume5mSell=250, count5m=20, count5mBuy=11, count5mSell=9,
                            uniqueTrader5m=10)
        self.assertEqual(ids(borderline), (mint(8),))

    def test_temporarily_declining_or_off_band_leads_yield_to_current_participation(self):
        low = active(mint(1), count5mBuy=50, count5mSell=50)
        falling = active(mint(2), percentChange5m="-2.17")
        moving = active(mint(3))
        falling_number = active(mint(4), percentChange5m=-2.17)
        self.assertEqual(ids(low, falling, moving, falling_number),
                         (mint(3), mint(2), mint(4), mint(1)))
        self.assertIsNone(pc._flow_rank(falling))
        self.assertIsNone(pc._flow_rank(low))

    def test_size_breadth_match_and_depth_priorities_are_bounded(self):
        concentrated = active(mint(1), uniqueTrader5m=10)
        broad = active(mint(2), uniqueTrader5m=60)
        deep = active(mint(3), liquidity="120000")
        small = active(mint(4), volume5mBuy=2100, volume5mSell=1900)
        self.assertEqual(ids(small, concentrated, broad, deep),
                         (mint(3), mint(2), mint(1), mint(4)))
        many = [active(mint(i)) for i in range(1, 91)]
        self.assertEqual(ids(*many), tuple(mint(i) for i in range(1, 31)))
        # A duplicate row invalidates the first occurrence too.
        self.assertEqual(ids(*many, deep),
                         tuple(mint(i) for i in range(1, 32) if i != 3))

    def test_only_a_current_unambiguous_bounded_tuple_can_be_retrieved(self):
        watch = pc.PublicContext(_expires=280, flow_ids=(mint(1),))
        with patch.object(pc, "time", SimpleNamespace(monotonic=lambda: 100)):
            self.assertEqual(watch.fresh_flow_ids(), (mint(1),))
            self.assertNotIn(mint(1), repr(watch))
            for bad in (0, 100, 281, 10**500, False, float("inf"), float("nan"), "200"):
                self.assertFalse(replace(watch, _expires=bad).fresh_flow_ids())
            for bad in ([], [mint(1)], (None,), (mint(1), mint(1)), ("invalid",),
                        (mint(1), next(iter(SKIP))), tuple(map(mint, range(1, 32)))):
                self.assertFalse(replace(watch, flow_ids=bad).fresh_flow_ids())
        with patch.object(pc, "time", SimpleNamespace(monotonic=lambda: 280)):
            self.assertFalse(watch.fresh_flow_ids())


class TrendPanel(unittest.IsolatedAsyncioTestCase):
    async def test_fresh_ids_beyond_standard_discovery_do_not_supply_evidence(self):
        trends = [active(mint(i)) for i in range(1, 31)]
        launches = [listing(mint(i)) for i in range(101, 121)]
        seen = []
        def dispatch(request):
            seen.append(request)
            return response(request, launches=launches, trending=trends)

        with patch.object(pc, "time") as clock:
            clock.time.return_value, clock.monotonic.return_value = NOW, 100
            async with httpx.AsyncClient(transport=httpx.MockTransport(dispatch),
                                         trust_env=False) as client:
                ctx = await pc.market_context(client)
                prior = pc._leads(list(pc._index(launches)), pc._index(trends), {}, (),
                                  list(pc._index(trends)))
                self.assertEqual(ctx.leads, prior)
                self.assertEqual(ctx.baseline, pc._leads(list(pc._index(launches)),
                                                         pc._index(trends), {}, (), ()))
                self.assertEqual(len(seen), 4)
                self.assertEqual(len(ctx.fresh_flow_ids()), 30)
                tail = mint(30)
                self.assertIn(tail, ctx.fresh_flow_ids())
                self.assertNotIn(tail, ctx.leads)
                self.assertNotIn(tail, ctx.status + repr(ctx))
                candidate = Candidate(tail, "TEST", 1.0, NOW)
                self.assertEqual(ctx.apply(candidate), candidate)
                self.assertFalse(accumulation_signal(ctx.apply(candidate)))
                self.assertFalse(volume_signal(ctx.apply(candidate)))
                clock.monotonic.return_value += 179
                self.assertIs(await pc.market_context(client), ctx)
                self.assertEqual(len(seen), 4)
                clock.monotonic.return_value += 1
                self.assertFalse(ctx.fresh_flow_ids())

    async def test_oversized_or_failed_panel_cannot_retain_extra_leads(self):
        for bad in ([active(mint(i)) for i in range(1, 102)], [], None):
            with self.subTest(rows=len(bad or [])):
                def dispatch(req):
                    if bad is None and "unified" in req.url.path:
                        return httpx.Response(429, headers={"retry-after": "600"})
                    return response(req, trending=bad)
                async with httpx.AsyncClient(transport=httpx.MockTransport(dispatch),
                                             trust_env=False) as client:
                    ctx = await pc.market_context(client)
                    self.assertFalse(ctx.fresh_flow_ids())
