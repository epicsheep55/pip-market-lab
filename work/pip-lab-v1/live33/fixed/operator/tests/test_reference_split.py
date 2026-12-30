"""The dashboard may clarify a verified split refusal, never invent a reason."""
import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from core.models import Batch
from core.pipeline import Pipeline
from core.quote_monitor import summarize_quotes
from core.storage import read
from dashboard.server import _status
from data.entry_quotes import _route, capture_split, clear_quote, Unavailable
from live.tokens import USDC
from tests.test_market_queue_next import BOOK, NOW, candidate


def refuse(token, entry, bps, choices):
    src, dst = (USDC, token.mint) if entry else (token.mint, USDC)
    item = {"swapInfo": {"inputMint": src, "outputMint": dst},
            "bps": bps, "candidateSwaps": choices}
    _route(token, {"routePlan": [item]}, src, dst, 500_000, 139)


class SplitTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_first_cause_stays_bound(self):
        async def record(entry, weight, options):
            with capture_split() as seen:
                await asyncio.sleep(0)
                with self.assertRaisesRegex(Unavailable, "^unsupported route split$"):
                    refuse(candidate(1), entry, weight, options)
                with self.assertRaises(Unavailable):
                    refuse(candidate(2), not entry, 10001, None)
            return seen
        with capture_split() as outside:
            groups = await asyncio.gather(record(True, 10000, [{}, {}, {}]),
                                          record(False, -1, []),
                                          record(False, 0, [{}]))
        self.assertEqual(outside, [])
        self.assertEqual(groups, [["entry_candidate_alternatives3"], ["exit_candidate_bad_bps"],
                                  ["exit_candidate_both_other"]])

    async def test_pipeline_keeps_codes_out_of_ballots_and_signals(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        book = BOOK | dict(armed=False, connected=False, authorized=False, pending=False,
                           mode="live", reference_only=True, positions=[], stale=[], history=[])
        scanner = Pipeline(folder, SimpleNamespace(snapshot=book.copy, voting_snapshot=book.copy))
        async def routes(client, token, view, **kw):
            await asyncio.sleep(0)
            entry = token.symbol == "T1"
            with self.assertRaises(Unavailable):
                refuse(token, entry, 10000 if entry else -1, [{}] if entry else None)
            side = "entry" if entry else "exit"
            return clear_quote(token, side + " unsupported route split")
        with patch.object(scanner, "_routes", routes), \
                patch("core.pipeline.time.time", return_value=NOW):
            await scanner.process(Batch(source="live", candidates=[candidate(1), candidate(2)]), now=NOW)
        status = read(folder/"status.json")
        self.assertEqual(status["quote_monitor"]["failed"], 2)
        view = _status(status)
        self.assertEqual([x.get("quote_split_cause") for x in view["scans"]], ["alternatives","allocation"])
        self.assertTrue(all(x.get("reference_only") is True for x in view["scans"]))
        for field in ["reference_split", "entry_candidate_alternatives_other", "exit_candidate_bad_bps"]:
            self.assertNotIn(field, json.dumps(view))
            for path in ["signals.json", "decisions.jsonl"]:
                self.assertNotIn(field, (folder/path).read_text(encoding="utf8"))
        first, other = status["scans"]
        first["reference_split"], other["reference_split"] = other["reference_split"], first["reference_split"]
        self.assertFalse(any("quote_split_cause" in x for x in _status(status)["scans"]))

    def test_unknown_and_detached_detail_is_not_published(self):
        raw = dict(cycle=6, at=NOW, mint="example", votes=[], vetoes=[], source="live",
                   reference_only=True, entered=False, approved=False, evidence_hash="d"*64,
                   quote_coverage=False, quote_status="entry unsupported route split")
        def detail(code="entry_candidate_alternatives3", **changes):
            row=raw | {"reference_split":[6,"d"*64,code]} | changes
            status=dict(cycle=6,at=NOW,scans=[row],mode="live",paper=False,portfolio=dict(mode="live"))
            status["quote_monitor"]=summarize_quotes(status)
            return _status(status)["scans"][0].get("quote_split_cause")
        self.assertEqual(detail("entry_bridge_both_other"),"both")
        for code in ("entry_candidate_malformed","entry_candidate_unknown", "entry_x_both3",
                     "exit_bridge_bad_bps", "attempt\n", None, [],{}, True):
            self.assertIsNone(detail(code))
        for change in [dict(reference_only=False),dict(approved=True),dict(entered=True),
                       dict(evidence_hash="e"*64),dict(reference_split=[7,"d"*64,"entry_bridge_both3"]),
                       dict(quote_status="exit unsupported route split"),dict(quote_status="not checked")]:
            self.assertIsNone(detail(**change))
