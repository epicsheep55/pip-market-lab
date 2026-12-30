"""Recovery under a burst of real isolated child failures, with no live feeds."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from core import workers
from core.models import AGENTS
from core.portfolio import Portfolio
from core.voting_engine import VotingEngine
from data.mock import strong


class VoterResilience(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="pip-isolated-voters-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.pool = workers.VoterPool(self.root, "isolated", disarm_on_fault=True)

    async def test_one_monitor_tick_cannot_spawn_a_full_cohort(self):
        launches = []
        for name, member in self.pool.members.items():
            member.start = lambda n=name: launches.append(n)

        async def end_after_one_tick(seconds):
            self.pool.closed = True

        with patch.object(workers.asyncio, "sleep", end_after_one_tick):
            await self.pool.monitor()
        self.assertEqual(len(launches), workers.MAX_RESTARTS_PER_TICK)
        self.assertEqual(len(set(launches)), len(launches))

    async def test_child_last_pulse_has_resume_grace_but_cannot_vote(self):
        tracker = self.pool.members["WHALE_TRACKER"]
        proc = tracker.process = Mock(pid=17)
        proc.is_alive.return_value = True
        tracker.pulse = Mock(value=time.time() - 3600)
        tracker.check()
        self.assertTrue((self.root / "DISARM").exists())
        self.assertFalse(workers.healthy(tracker.snapshot(), time.time()))
        with self.assertRaises(RuntimeError):
            await tracker.vote(None)
        tracker.pulse.value = time.time()
        tracker.check()
        self.assertTrue(workers.healthy(tracker.snapshot(), time.time()))
        self.assertIsNone(tracker.silent_since)
        proc.terminate.assert_not_called()
        self.assertTrue((self.root / "DISARM").exists())

    async def test_eleven_lost_children_independently_rejoin_and_vote(self):
        loop = asyncio.get_running_loop()
        loop.slow_callback_duration = 2
        async with self.pool:
            book = Portfolio(None, "mock").snapshot()
            engine = VotingEngine(self.pool.voters, timeout=4)
            vote, _ = await engine.evaluate(strong(time.time()), book)
            self.assertEqual(vote.yes, 12)
            first = self.pool.snapshot()
            self.assertEqual(workers.ballot_count(first, time.time()), 12)
            survivor = self.pool.members["WHALE_TRACKER"].process
            self.assertFalse((self.root / "DISARM").exists())
            for name, member in self.pool.members.items():
                if name != "WHALE_TRACKER":
                    member.process.terminate()
            async with asyncio.timeout(20):
                while not (self.root / "DISARM").exists():
                    await asyncio.sleep(.02)
                while not self.pool.ready():
                    await asyncio.sleep(.05)
            second = self.pool.snapshot()
            self.assertEqual(workers.ballot_count(second, time.time()), 1)
            self.assertIs(self.pool.members["WHALE_TRACKER"].process, survivor)
            self.assertEqual(second["WHALE_TRACKER"]["pid"], first["WHALE_TRACKER"]["pid"])
            self.assertEqual(len({r["pid"] for r in second.values()}), len(AGENTS))
            self.assertEqual(second["WHALE_TRACKER"]["restarts"], 0)
            for name in set(AGENTS) - {"WHALE_TRACKER"}:
                self.assertGreaterEqual(second[name]["restarts"], 1)
                self.assertIsNone(second[name]["last_pid"])
                self.assertIsNone(second[name]["last_vote"])
            vote, _ = await engine.evaluate(strong(time.time(), symbol="AFTER"), book)
            self.assertEqual(vote.yes, 12)
            self.assertEqual(workers.ballot_count(self.pool.snapshot(), time.time()), 12)
            self.assertFalse(vote.faults)
            for row in self.pool.snapshot().values():
                self.assertEqual(row["last_symbol"], "AFTER")
                self.assertEqual(row["last_pid"], row["pid"])
            self.assertTrue((self.root / "DISARM").exists())
        events = [json.loads(line) for line in
                  (self.root / "voter_events.jsonl").read_text(encoding="utf-8").splitlines()]
        lost = [e for e in events if e["event"] == "lost"]
        self.assertEqual({e["agent"] for e in lost}, set(AGENTS) - {"WHALE_TRACKER"})
        self.assertTrue(all("exitcode" in e and "heartbeat" in e for e in lost))

    async def test_failed_spawn_retains_backoff_without_unsanitized_log(self):
        tracker = self.pool.members["WHALE_TRACKER"]
        with patch.object(tracker, "start", side_effect=OSError("discard these details")) as spawn:
            self.assertTrue(tracker.check())
            self.assertFalse(tracker.check())
            spawn.assert_called_once()
        row = json.loads((self.root / "voter_events.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(row["error"], "OSError")
        self.assertNotIn("discard", str(row))


class EnvironmentTests(unittest.TestCase):
    def test_voter_removes_inherited_network_credentials_before_evaluation(self):
        names = ("GMGN_API_KEY", "JUPITER_API_KEY", "X_BEARER_TOKEN", "X_DAILY_POST_LIMIT",
                 "CREATOR_RPC_URL", "SOLANA_RPC_URL", "XAI_API_KEY", "TELEGRAM_AUTH",
                 "TELEGRAM_CONSENT_CONFIRMED", "WEIR_API_KEY")
        remaining = []

        def inspect_then_close(coro):
            remaining.extend(n for n in names if n in os.environ)
            coro.close()

        with patch.dict(os.environ, {key: "test" for key in names}, clear=True), \
                patch.object(workers.signal, "signal"), \
                patch.object(workers.asyncio, "run", inspect_then_close):
            workers._voter("WHALE_TRACKER", Mock(), Mock())
        self.assertFalse(remaining)
