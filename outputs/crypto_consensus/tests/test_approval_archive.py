"""No external endpoints. Revalidate stored decisions independently from live orders."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

from agents.strength import ORIGINAL
from core.storage import append
from dashboard import approval_archive, execution_notes, server
from live import session
from tests import test_market_entry as market
from tests.test_execution_notes import POOL, STALE
from tests.test_observations import decision, encoded, T, NOW
from tests.test_quote_units import PLAN, TOKEN, NOW as QUOTE_TIME


def passed(at=T, **changes):
    return decision(at=at, market=7, wallets=3) | dict(
        cycle=18, approved=True, entered=False, event="approval", roster=ORIGINAL,
        reference_only=False, amount=.72, action="Awaiting wallet checks") | changes


class RetainedVotes(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.state / "decisions.jsonl"
        self.cache = approval_archive.ApprovalArchive(self.state, server._scan)
        self.enterContext(patch("dashboard.approval_archive.time.time", return_value=NOW))

    def test_pass_outside_recent_80_is_visible_without_raw_evidence(self):
        old = self.state / "decisions.2.jsonl"
        old.write_bytes(encoded(passed()) + b"\n")
        self.path.write_bytes((encoded(decision()) + b"\n") * 90)
        self.assertEqual(len(server.recent(self.state)), 80)
        rows = self.cache.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["yes"], 10)
        self.assertIs(rows[0]["entered"], False)
        for field in ("evidence", "evidence_hash", "blocked_ballot", "market_hash", "plan"):
            self.assertNotIn(field, rows[0])
        self.assertNotIn("private field", json.dumps(rows))
        self.assertNotIn("entry_block", rows[0])

    def test_no_review_from_partial_duplicates_damaged_votes_or_paper(self):
        bad = [passed(mode="paper"), passed(source="mock"), passed(yes=11), passed(approved=False),
               passed(entered=True), passed(cycle=False), passed(reference_only=True),
               passed(at=NOW), passed(event="skip"), passed(evidence_hash="0"*64),
               passed(faults=["broken"]), passed(vetoes=["RUG_GUARD"]),
               passed(votes=passed()["votes"][:-1]), passed(roster="unrecognized")]
        duplicate = encoded(passed()).replace(b'{"event":', b'{"event":"approval","event":')
        self.path.write_bytes(b"\n".join([b"bad", duplicate, *(encoded(r) for r in bad), encoded(passed())]))
        self.assertEqual(self.cache.rows(), [])

    def test_changes_and_rotation_only_invalidate_the_affected_files(self):
        self.path.write_bytes(encoded(passed()) + b"\n")
        with patch.object(approval_archive, "_segment", wraps=approval_archive._segment) as read:
            self.assertEqual(self.cache.rows(), self.cache.rows())
            self.assertEqual(read.call_count, 1)
            old = self.state / "decisions.1.jsonl"
            self.path.rename(old)
            self.path.write_bytes(encoded(passed()) + b"\n")
            self.assertEqual(len(self.cache.rows()), 1)
            self.assertEqual(read.call_count, 3)
            append(self.path, passed(at=T + 17))
            self.assertEqual([r["at"] for r in self.cache.rows()], [T + 19, T + 2])
            self.assertEqual(read.call_count, 4)
            old.rename(self.state / "decisions.4.jsonl")
            self.path.write_bytes(b"")
            self.assertEqual(self.cache.rows(), [])

    def test_hard_limit_on_results(self):
        self.path.write_bytes(b"".join(encoded(passed(at=T+n))+b"\n" for n in range(53)))
        self.assertEqual(len(self.cache.rows()), 32)
        self.assertEqual(self.cache.rows()[0]["at"], T+54)

    def test_historical_cost_recheck_includes_network_cost_once_per_leg(self):
        c = replace(TOKEN, quote_usdc_price=.9998, return_quote_raw=405210)
        sample = dict(amount=.42, at=QUOTE_TIME, evidence=asdict(c), plan=asdict(PLAN))
        check = approval_archive._quoted_replay(sample)
        self.assertAlmostEqual(check["net_usd"], .398928958, places=9)
        self.assertAlmostEqual(check["fees_usd"], .0062)
        self.assertAlmostEqual(check["gap_pct"], 5.0169147619)
        self.assertTrue(check["exceeds"])
        par = sample | dict(evidence=asdict(replace(c, quote_usdc_price=1.0)))
        self.assertFalse(approval_archive._quoted_replay(par)["exceeds"])
        for update in (dict(amount=.41), dict(at=QUOTE_TIME+90),
                       dict(evidence=asdict(replace(c, quote_usdc_price=None))),
                       dict(plan={"amount":.42, "slippage_pct":.1}),
                       dict(evidence=asdict(replace(c, quote_full=False)))):
            self.assertIsNone(approval_archive._quoted_replay(sample | update))

    def test_nearby_wallet_messages_are_never_joined_by_time(self):
        self.path.write_bytes(encoded(passed()) + b"\n")
        append(self.state / "execution.jsonl", dict(at=T+4, armed=False, pending=False, message=POOL))
        self.assertNotIn("entry_block", self.cache.rows()[0])

    def test_known_notice_requires_exact_unambiguous_reference_and_pre_submit_state(self):
        item = dict(at=NOW-4, armed=False, pending=False, message=STALE,
                    blocked_ballot="a"*64, blocked_cycle=10)
        path = self.state / "execution.jsonl"
        for delta in (dict(armed=True), dict(pending=True), dict(at=NOW+1), dict(at=NOW-86400),
                      dict(blocked_cycle=True), dict(message="Sensitive"), dict(blocked_ballot="bad"),
                      dict(message="Sell route blocked. Estimated impact above 1%.")):
            path.write_bytes(encoded(item | delta)+b"\n")
            self.assertFalse(any(execution_notes.linked_blocks(self.state, NOW).values()))
        path.write_bytes((encoded(item)+b"\n") * 2)
        self.assertFalse(any(execution_notes.linked_blocks(self.state, NOW).values()))


class MarketReference(unittest.IsolatedAsyncioTestCase):
    """Use the in-memory market fixture and a blocked, inert submitter."""
    def setUp(self):
        self.case = market.MarketFlow(methodName="runTest")
        self.case.enterContext = self.enterContext
        self.case.addCleanup = self.addCleanup
        self.case.setUp()
        self.root = self.case.root
        self.archive = approval_archive.ApprovalArchive(self.root, server._scan)

    async def stop_at(self, stage):
        instance = self.case.fx.session
        original = instance.publish

        def finish(message, **kwargs):
            original(message, **kwargs)
            if message == POOL:
                (self.root / "DISARM").touch()

        with patch.object(instance, "publish", side_effect=finish), \
                patch.object(session, stage, side_effect=session.Blocked(POOL)) as blocked:
            await asyncio.wait_for(instance.run(), timeout=3)
            blocked.assert_awaited_once()
        self.case.fx._never_submitted()
        self.assertEqual(instance._notice_link, {})

    async def test_market_refusal_is_tied_to_review_and_survives_cached_segment(self):
        review = await self.case.prepare()
        self.assertTrue(review["approved"])
        self.assertNotIn("entry_block", self.archive.rows()[0])
        await self.stop_at("check_order")
        rows = self.archive.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["entry_block"]["category"], "pool")
        self.assertNotIn("blocked_ballot", json.dumps(rows))
        self.assertNotIn("market_hash", json.dumps(rows))
        log = self.root / "execution.jsonl"
        entries = [json.loads(line) for line in log.read_bytes().splitlines()]
        linked = [e for e in entries if "blocked_ballot" in e]
        self.assertEqual(len(linked), 1)
        item = linked[0]
        for changes in (dict(blocked_cycle=item["blocked_cycle"]+1),
                        dict(blocked_ballot="3"*64), dict(at=review["at"]-1),
                        dict(at=review["at"]+121)):
            log.write_bytes(encoded(item | changes)+b"\n")
            self.assertNotIn("entry_block", self.archive.rows()[0])

    async def test_submission_failure_is_never_presented_as_safe_pre_submit_rejection(self):
        await self.case.prepare()
        await self.stop_at("submit")
        self.assertNotIn("entry_block", self.archive.rows()[0])
        self.assertNotIn(b"blocked_ballot", (self.root / "execution.jsonl").read_bytes())
