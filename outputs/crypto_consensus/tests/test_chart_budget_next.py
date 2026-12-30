"""Synthetic entry cycles. No clients, balances or live signing."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from agents.strength import MARKET, ORIGINAL
from core.models import Batch
from core.pipeline import Pipeline, CHART_DEFERRED, chart_blocks_entry
from core.storage import read
from core.voting_engine import VotingEngine
from dashboard.server import _scan
from data.entry_quotes import clear_quote
from tests.test_market_queue_next import BOOK, NOW, candidate, history

ACTIVE = BOOK | dict(authorized=True, armed=True, mode="live", connected=True, funded=True,
                     history=[], stale=[], entry_strategy=MARKET, positions=[], pending=False,
                     usdc_price=.9998)


class ChartBudget(IsolatedAsyncioTestCase):
    async def test_each_chart_failure_forces_a_no_with_or_without_two_valid_quotes(self):
        for c in (candidate(1, change_5m=26), candidate(1, closes=()),
                  candidate(1, closes=(1., 1.15, 1.17)), candidate(1, closes=(.5, .51, .52))):
            with self.subTest(closes=c.closes):
                self.assertTrue(chart_blocks_entry(c, ACTIVE))
                with patch("core.pipeline.enrich_quotes") as network, patch("core.pipeline.time.time", return_value=NOW):
                    result = await Pipeline._routes(None, object(), c, ACTIVE)
                network.assert_not_called()
                self.assertEqual(result, clear_quote(c, CHART_DEFERRED))
                for token in (c, result):
                    d, _ = await VotingEngine().evaluate(token, BOOK, NOW, market=history(token, NOW))
                    self.assertFalse(d.approved)
                    self.assertEqual(len(d.votes), 12)
                    self.assertEqual(next(v["vote"] for v in d.votes if v["agent"]=="SNIPER_EXEC"), "NO")

    async def test_no_cooldown_or_price_reuse_when_the_chart_recovers(self):
        token = candidate(2)
        with patch("core.pipeline.enrich_quotes", return_value=token) as provider, \
                patch("core.pipeline.time.time", return_value=NOW):
            blocked = await Pipeline._routes(None, object(), replace(token, closes=()), ACTIVE)
            provider.assert_not_called()
            result = await Pipeline._routes(None, object(), replace(blocked, closes=token.closes), ACTIVE)
            provider.assert_awaited_once()
        self.assertEqual(result, token)

    def test_never_applies_to_positions_or_reference_scans(self):
        t = candidate(3, closes=())
        for change in (dict(positions=[{"mint": t.mint}]), dict(connected=False), dict(armed=False),
                       dict(entry_strategy=ORIGINAL), dict(stale=["M"]), dict(pending=True),
                       dict(mode="paper"), dict(reference_only=True), dict(funded=False),
                       dict(authorized=False), dict(halt_until=1)):
            self.assertFalse(chart_blocks_entry(t, ACTIVE | change))
        self.assertFalse(chart_blocks_entry(replace(t, source="mock"), ACTIVE))
        self.assertFalse(chart_blocks_entry(replace(t, migration_verified=False), ACTIVE))

    async def test_blocked_safety_and_missing_sale_keep_primary_reason(self):
        with patch("core.pipeline.time.time", return_value=NOW), patch("core.pipeline.enrich_quotes") as net:
            for k, cause in ((dict(contract_safe=False), "safety"), (dict(sale_at=None), "independent sale")):
                t = candidate(1, closes=(), **k)
                r = await Pipeline._routes(None, object(), t, ACTIVE)
                self.assertIn(cause, r.quote_status)
        net.assert_not_called()

    async def test_bound_preview_reaches_dashboard_only_after_a_complete_ballot(self):
        state = Path(self.enterContext(TemporaryDirectory()))
        account = SimpleNamespace(snapshot=ACTIVE.copy, voting_snapshot=ACTIVE.copy)
        scanner = Pipeline(state, account)
        good = candidate(1, quote_usdc_price=.9998)
        cold = candidate(2, closes=())
        async def route(_, token, book, *, defer):
            return await Pipeline._routes(scanner, object(), token, book, defer=defer)
        with patch.object(scanner, "_routes", route), patch("core.pipeline.time.time", return_value=NOW), \
                patch("core.pipeline.enrich_quotes", return_value=good) as provider:
            await scanner.process(Batch(source="live", candidates=[cold, good]), now=NOW)
            provider.assert_awaited_once()
        rows = read(state/"status.json")["scans"]
        self.assertEqual([r["symbol"] for r in rows], ["T2", "T1"])
        self.assertTrue(all(len(r["votes"])==12 and r["faults"]==[] for r in rows))
        self.assertNotIn("cost_preview", rows[0])
        view = _scan(rows[1])
        self.assertEqual(view["cost_preview"]["usdc_price"], .9998)
        self.assertNotIn("entry_raw", view["cost_preview"])
        self.assertNotIn("cost_preview", _scan(rows[1] | {"yes": -1}))
        self.assertNotIn("cost_preview", _scan(rows[1] | {"reference_only": True}))
        signals = read(state/"signals.json")["candidates"]
        self.assertTrue(all("cost_preview" not in t for t in signals))
        self.assertIsNone(signals[0]["return_quote_raw"])
        self.assertEqual(signals[1]["return_quote_raw"], good.return_quote_raw)
