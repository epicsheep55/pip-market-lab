"""Synthetic entry cycles. No clients, balances or live signing."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from agents.strength import MARKET
from core.models import Batch
from core.pipeline import Pipeline
from core.storage import read
from dashboard.server import _status
from core.quote_monitor import validated_monitor
from data.entry_quotes import clear_quote
from tests.test_market_queue_next import BOOK, NOW, candidate

ACTIVE = BOOK | dict(authorized=True, armed=True, mode="live", connected=True, funded=True,
                     history=[], stale=[], entry_strategy=MARKET, positions=[], pending=False,
                     usdc_price=.9998)


class MonitorIntegration(IsolatedAsyncioTestCase):
    async def test_original_pair_and_skip_then_empty_do_not_renew(self):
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
        status = read(state / "status.json")
        m = validated_monitor(status)
        self.assertEqual((m["skipped"], m["requested"], m["failed"], m["complete"]), (1, 1, 0, 1))
        self.assertEqual(m["fresh_until"], min(good.quote_at, good.exit_quote_at) + 60)
        self.assertEqual(m, _status(status)["quote_monitor"])
        self.assertNotIn("quote_at", _status(status)["scans"][1])
        self.assertNotIn("quote_monitor", read(state / "signals.json"))
        await scanner.process(Batch(source="live", candidates=[]), now=NOW+1)
        after = validated_monitor(read(state / "status.json"))
        self.assertEqual(after, dict(cycle=m["cycle"]+1, at=NOW+1, requested=0, skipped=0,
                                     failed=0, complete=0, fresh_until=0))

    async def test_planner_failure_vs_reader_failure(self):
        t = candidate(1)
        with patch("core.pipeline.time.time", return_value=NOW), \
                patch("core.pipeline.enrich_quotes", side_effect=RuntimeError("internal")) as reader:
            with patch("core.pipeline.make_plan", side_effect=RuntimeError("internal")):
                a = await Pipeline._routes(None, object(), t, ACTIVE)
                reader.assert_not_called()
            b = await Pipeline._routes(None, object(), t, ACTIVE)
            reader.assert_awaited_once()
        self.assertTrue(a.quote_status.startswith("Quote skipped "))
        self.assertEqual(b.quote_status, "Indicative route unavailable")
        for token in (a, b):
            self.assertFalse(token.quote_full)
            self.assertIsNone(token.quote_at)
            self.assertIsNone(token.exit_quote_at)

    async def test_missing_reader_and_safe_detail(self):
        state = Path(self.enterContext(TemporaryDirectory()))
        scanner = Pipeline(state, SimpleNamespace(snapshot=ACTIVE.copy, voting_snapshot=ACTIVE.copy))
        empty = clear_quote(candidate(1), "")
        await scanner.process(Batch(source="live", candidates=[empty]), now=NOW)
        status = read(state / "status.json")
        m = validated_monitor(status)
        self.assertEqual((m["skipped"], m["requested"]), (1, 0))
        status["sources"].update({"RugCheck": "0/1 reports", "RugCheck detail": "1 connection timeout"})
        self.assertEqual(_status(status)["sources"]["RugCheck detail"], "1 connection timeout")
        for invalid in ("2 connection timeouts", "1 connection timeouts", "1 connection timeout\n",
                        "0 connection timeouts", "debug output", True, {"value": "private"}):
            status["sources"]["RugCheck detail"] = invalid
            self.assertNotIn("RugCheck detail", _status(status)["sources"])
