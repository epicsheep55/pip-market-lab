"""Offline scanner scheduling and evidence isolation at the small-wallet limit."""
from __future__ import annotations

import asyncio
import itertools
import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from agents.common import number
from agents.market import ENTRY_READY, entry_signal
from core.models import Batch
from core.opportunities import next_delay, quote_order, trigger
from core.pipeline import Pipeline, x_slot
from core.storage import read
from dashboard.server import _scan, _status
from live.admission import TTL
from tests.test_quorum_path import BOOK, NOW, PRIVATE, token


class TimingAndPrice(TestCase):
    def test_no_catch_up_loop_and_no_early_replacement_of_approved_ballots(self):
        for duration in (0., 8.34, 25, 30, 45, 100):
            with self.subTest(duration=duration):
                self.assertEqual(next_delay(30, duration), max(5, 30-duration))
                self.assertEqual(next_delay(30, duration, outage=True), 30)
                self.assertGreaterEqual(next_delay(30, duration, approved=True), TTL)
        self.assertEqual(next_delay(170, 8.), 162)
        self.assertEqual(next_delay(60, -3), 60)
        self.assertEqual(next_delay(60, float("nan")), 60)

    def test_chart_labels_preserve_original_boundary_conditions(self):
        bars = [(), (1., 1.), (0., 1., 1.), (1., 1., 1.), (1., 1., 1.25),
                (1., 1., 1.250001), (1., 1., 1.1), (1., float("nan"), 1.1),
                (9., 9., 1., 1., 1., 1., 1., 1.04)]
        for series, change, price in itertools.product(
                bars, (None, -.1, 0., 12., 25., 25.1), (.9, 1., 1.1, 1.28, 1.28001)):
            c = token(closes=series, price=price, change_5m=change)
            b = series[-6:]
            good = (len(b) >= 3 and all(number(x, 1e-20) for x in (*b, price))
                    and 0 < (b[-1]/b[0]-1)*100 <= 25 and min(b) <= price <= min(b)*1.28
                    and price >= sum(b)/len(b) and number(change, 0, 25))
            self.assertEqual(entry_signal(c)[0] == ENTRY_READY, good, (series, change, price))
        self.assertEqual(trigger(token(closes=None)), "Invalid price history")
        self.assertEqual(trigger(token(closes=())), "Need recent closes")
        self.assertEqual(trigger(token(closes=(1.,1.,1.2), price=1.01)), "Below recent average")
        self.assertEqual(trigger(token(closes=(1.,1.,1.2), price=1.29)), "Outside support range")

    def test_route_priority_is_stable_and_never_discards_a_candidate(self):
        cs = [token(closes=()), token(), token(), token(dev_at=None), token(contract_safe=False)]
        self.assertEqual(quote_order(cs, {2}, NOW), [1, 3, 0, 2, 4])
        self.assertEqual(quote_order(cs, set(), NOW), [1, 2, 3, 0, 4])


class ScannerIntegration(IsolatedAsyncioTestCase):
    def setUp(self):
        self.state = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, PRIVATE, clear=True))
        self.account = SimpleNamespace(snapshot=lambda:dict(BOOK,mode="live",history=[],stale=[]),
                                       voting_snapshot=lambda:dict(BOOK,stale=[]))
        self.pipe = Pipeline(self.state, self.account, interval=30, run_id="isolated")
        self.pipe.status["scan_started_at"] = NOW-18
        self.client = object()

    async def test_x_eligibility_tracks_gap_without_spending_on_unreachable_tokens(self):
        offers = [token(dev_at=None), token(), token(volatility_pct=30), token(dev_at=None, closes=())]
        eligible = {99}
        self.assertEqual(await x_slot(offers, BOOK, NOW, eligible=eligible), 0)
        self.assertEqual(eligible, {0})
        self.assertIsNone(await x_slot(offers, BOOK | {"armed":False}, NOW, eligible=eligible))
        self.assertEqual(eligible, set())

    async def test_independent_checks_overlap_and_migration_cannot_undo_a_veto(self):
        rendezvous = asyncio.Barrier(2)
        async def rejected(client, c):
            await rendezvous.wait()
            return replace(c, contract_safe=False, notes=("audit veto",))
        async def observed(client, c):
            await rendezvous.wait()
            return replace(c, migration_verified=True, migration_status="observed")

        with (patch("core.pipeline.cross_check", rejected),
              patch("core.pipeline.enrich_migration", observed),
              patch("core.pipeline.time", SimpleNamespace(time=lambda:NOW))):
            async with asyncio.timeout(2):
                c = await self.pipe._complete(self.client, token())
        self.assertFalse(c.contract_safe)
        self.assertEqual(c.notes, ("audit veto",))
        self.assertTrue(c.migration_verified)
        self.assertEqual(c.migration_status, "observed")

    async def test_moved_pool_or_failed_migration_discards_older_positive(self):
        for moved in (AsyncMock(return_value=replace(token(),pair="unrelated")),
                      AsyncMock(side_effect=TimeoutError)):
            with (patch("core.pipeline.enrich_migration", moved),
                  patch("core.pipeline.time", SimpleNamespace(time=lambda:NOW))):
                c = await self.pipe._complete(self.client, token())
            self.assertIsNone(c.migration_verified)
            self.assertEqual((c.migration_pool, c.migration_mint, c.migration_source), ("", "", ""))
            self.assertTrue(c.contract_safe)

    async def test_public_growth_is_display_only_and_quotes_restore_ballot_order(self):
        first = token(symbol="FIRST", closes=(), tg_link="https://t.me/first_test")
        last = token(symbol="LAST", tg_link="https://t.me/last_test")
        checks = []
        async def keep(client, c, *args, **kwargs):
            return c
        async def quoted(client, c, *args, **kwargs):
            checks.append(c.symbol)
            return c
        async def public(client, c):
            return (41 if c.symbol == "FIRST" else 79, "public member count only")
        def growth(client, tokens):
            self.assertEqual([t.symbol for t in tokens], ["FIRST", "LAST"])
            return ({"Telegram growth":"2 tracking · 2 measured · 1 rising · 0 flagged"},
                    ["Group · Rising +8 · buying confirmed", "Channel · Flat · flow mixed"])

        with (patch.object(self.pipe, "_complete", keep), patch.object(self.pipe, "_routes", quoted),
              patch.object(self.pipe, "_social", keep), patch.object(self.pipe, "_public_size", public),
              patch("core.pipeline.tg_growth.observe", AsyncMock()) as observe,
              patch("core.pipeline.tg_growth.report", side_effect=growth),
              patch("core.pipeline.review", side_effect=lambda client,c,d,state:d)):
            await self.pipe.process(Batch(source="live", candidates=[first, last]), client=self.client, now=NOW)
        self.assertEqual(checks, ["LAST","FIRST"])
        observe.assert_awaited_once()
        status = read(self.state / "status.json")
        self.assertEqual(status["next_scan_at"], NOW+30)
        display = _status(status)
        self.assertEqual(display["next_scan_at"], NOW+30)
        self.assertIn("1 rising", display["sources"]["Telegram growth"])
        self.assertEqual(display["sources"]["Sniper entry"], "1/2 chart ready · 2 routes checked")
        self.assertEqual(display["sources"]["Scan timing"], "18.0s elapsed · 30s target · 2 reviews")
        self.assertEqual(display["sources"]["X selection"], "1/2 eligible · 2 veto-free quotes · best 10/10 before social")
        a, b = display["scans"]
        self.assertEqual((a["symbol"], b["symbol"]), ("FIRST","LAST"))
        self.assertEqual(a["sniper_trigger"], "Need recent closes")
        self.assertEqual(b["sniper_trigger"], ENTRY_READY)
        self.assertIn("Rising", a["tg_growth"])
        self.assertEqual((a["yes"], a["approved"], b["yes"], b["approved"]), (9,False,10,True))
        for scan in (a,b):
            self.assertEqual(len(scan["votes"]), 12)
            self.assertTrue(all(v["vote"]=="NO" for v in scan["votes"]
                                if v["agent"] in ("X_SENTIMENT", "TG_SCANNER")))
        forwarded = read(self.state / "signals.json")["candidates"]
        self.assertEqual([c["tg_members"] for c in forwarded], [41,79])
        self.assertNotIn("tg_growth", json.dumps(forwarded))
        self.assertNotIn("Rising", json.dumps(forwarded))
        self.assertNotIn("sniper_trigger", json.dumps(forwarded))

    async def test_count_is_prepared_while_auditing_before_quotes(self):
        gate = asyncio.Barrier(2)
        checked = []
        async def audit(client, c):
            await gate.wait()
            return c
        async def public(client, c):
            await gate.wait()
            checked.append(c.symbol)
            return 120, "public member count only"
        async def routed(client, c, *args, **kwargs):
            self.assertEqual(checked, [c.symbol])
            return replace(c, tg_link="https://t.me/other_link")
        sample = token(closes=(), tg_link="https://t.me/first_test")
        with (patch.object(self.pipe, "_complete", audit), patch.object(self.pipe, "_routes", routed),
              patch.object(self.pipe, "_public_size", public),
              patch("core.pipeline.tg_growth.observe", side_effect=TimeoutError),
              patch("core.pipeline.tg_growth.report", side_effect=ValueError),
              patch("core.pipeline.enrich_social", side_effect=lambda client,c,**kw:c)):
            async with asyncio.timeout(3):
                await self.pipe.process(Batch(source="live", candidates=[sample]), client=self.client, now=NOW)
        status = read(self.state / "status.json")
        self.assertEqual(status["next_scan_at"], NOW+12)
        self.assertFalse(status["scans"][0]["approved"])
        self.assertNotIn("Telegram growth",status["sources"])
        self.assertIsNone(read(self.state / "signals.json")["candidates"][0]["tg_members"])

    async def test_no_ballots_do_not_create_a_signal_and_untrusted_hints_are_filtered(self):
        with (patch("core.pipeline.tg_growth.observe", AsyncMock()) as observe,
              patch("core.pipeline.tg_growth.report", return_value=({"Telegram growth":"wrong"},[]))):
            await self.pipe.process(Batch(source="live"), client=self.client, now=NOW, telegram_pool=(token(),))
        self.assertEqual(len(observe.await_args.args[2]), 1)
        self.assertEqual(self.pipe.status["next_scan_at"], NOW + 30)
        self.assertNotIn("Telegram growth",self.pipe.status["sources"])
        self.assertEqual(read(self.state / "signals.json")["candidates"], [])
        view = _scan(dict(votes=[], vetoes=[], tg_growth="invalid", sniper_trigger="invalid"))
        self.assertNotIn("tg_growth", view)
        self.assertNotIn("sniper_trigger", view)


class WarmPrices(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import httpx
        from data import feeds
        from tests.test_actionable_rank import pool
        self.t = NOW
        self.sample = replace(pool(8), price=1., observed_at=NOW)
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: self.t)))
        self.market = await self.enterAsyncContext(feeds.MarketFeeds(
            httpx.MockTransport(lambda req: self.fail("Unexpected network access"))))
        self.market._macros = AsyncMock(return_value=((None, "offline", []),)*2)
        self.market._inspect = AsyncMock(side_effect=lambda c:c)
        c = self.sample
        self.market._watched[c.mint] = feeds._WatchedPool(
            (c.pair, c.dex_id, c.quote_mint), NOW, NOW, NOW)

    async def scan(self, offset, price=None, **changes):
        self.t = NOW + offset
        tick = replace(self.sample, observed_at=self.t, price=price, **changes)
        data = {tick.mint:tick} if price is not None else {}
        self.market._market = AsyncMock(return_value=(data,"offline"))
        return (await self.market.scan([])).candidates

    async def test_rotation_does_not_add_or_erase_valid_chart_samples(self):
        self.assertEqual((await self.scan(0, 1.))[0].closes, (1.,))
        self.assertEqual(await self.scan(30), [])
        self.assertEqual(await self.scan(60), [])
        self.assertEqual((await self.scan(90, 1.01))[0].closes, (1.,1.01))
        self.assertEqual(await self.scan(120), [])
        self.assertEqual(await self.scan(150), [])
        third = (await self.scan(180, 1.02))[0]
        self.assertEqual(third.closes, (1.,1.01,1.02))
        self.assertEqual(trigger(third), ENTRY_READY)
        self.assertEqual(await self.scan(281), [])
        self.assertEqual((await self.scan(300, 1.04))[0].closes, (1.04,))

    async def test_changed_venue_or_asset_starts_its_own_series(self):
        from live.tokens import USDC
        await self.scan(0,1.)
        self.assertEqual((await self.scan(30, 1.01, dex_id="pumpswap"))[0].closes, (1.01,))
        self.assertEqual((await self.scan(60, 1.02, dex_id="pumpswap", quote_mint=USDC))[0].closes,
                         (1.02,))

    async def test_chart_breaks_activity_ties_without_fabricating_a_quote(self):
        from data.feeds import _shortlist
        from tests.test_actionable_rank import pool
        ready = replace(self.sample, price=1.03, closes=(1.,1.01,1.03))
        bigger = replace(pool(9), price=1., observed_at=NOW, volume_5m=3400, closes=(1.03,1.01,1.))
        pick = _shortlist([bigger,ready], 1, 1, {})[0]
        self.assertEqual(pick,ready)
        self.assertFalse(pick.quote_full)
        self.assertIsNone(pick.flow_at)
