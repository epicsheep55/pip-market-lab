"""Offline watchdog tests. Every writer, including spawned test workers, uses a temporary directory."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agents.registry import VOTERS
from core import supervisor as sv
from core.models import AGENTS, Batch
from core.pipeline import Pipeline
from core.portfolio import Portfolio
from core.storage import Busy, exclusive, locked, read, write
from core.voting_engine import VotingEngine
from data.mock import strong


def _quote(at):
    token = strong(at)
    return Batch(source="mock", candidates=[token], marks={token.mint: token.price},
                 marks_at=at)


def _status(now, run_id="current"):
    votes = [dict(agent=a, vote="NO", confidence=0, reason="offline") for a in AGENTS]
    return {"run_id": run_id, "at": now, "progress_at": now, "phase": "watching",
            "cycle": 1, "scans": [{"votes": votes, "faults": []}]}


def _crash_then_recover(state: Path, run_id: str, interval: int, limit: int):
    """A spawn-safe, test-only worker. Exit abruptly while holding our own lock."""
    with exclusive(state / "worker.lock"):
        book = Portfolio(state / "paper.json", "mock")
        first = state / "first.json"
        if not first.exists():
            book.mark({}, time.time(), None)
            write(first, {"run_id": run_id, "pid": os.getpid()})
            os._exit(23)
        status = _status(time.time(), run_id)
        status.update(portfolio=book.snapshot(), pid=os.getpid())
        write(state / "status.json", status)
        # Let the real supervisor observe the fresh worker before asking it to stop.
        until = time.monotonic() + 5
        while time.monotonic() < until:
            heartbeat = read(state / "supervisor.json")
            if heartbeat.get("run_id") == run_id and heartbeat.get("cycle") == 1:
                break
            time.sleep(.02)
        (state / "STOP").touch()


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_800_000_000
        self.status = _status(self.now)

    def check(self, elapsed=1):
        return sv.inspect_status(self.status, "current", elapsed, self.now, 60)

    def test_waits_only_for_current_worker_until_startup_timeout(self):
        self.status["run_id"] = "old"
        self.assertFalse(self.check(sv.SCAN_TIMEOUT)[1])
        self.assertTrue(self.check(sv.SCAN_TIMEOUT + 1)[1])
        self.status = {"run_id": "current", "phase": "starting", "progress_at": self.now}
        message, restart = self.check()
        self.assertIn("first ballot", message)
        self.assertFalse(restart)

    def test_fresh_price_updates_cannot_mask_a_stalled_discovery(self):
        self.status.update(phase="scanning", scan_started_at=self.now - sv.SCAN_TIMEOUT)
        self.assertFalse(self.check()[1])
        self.status["scan_started_at"] -= 1
        self.assertTrue(self.check()[1])
        self.status.update(phase="watching", at=self.now - 86)
        self.assertTrue(self.check()[1])
        self.status.update(phase="starting", progress_at=self.now - sv.SCAN_TIMEOUT - 1)
        self.assertTrue(self.check()[1])
        self.status["progress_at"] = self.now + 11
        self.assertTrue(self.check()[1])

    def test_agent_faults_have_a_grace_period_but_missing_voter_does_not(self):
        self.assertIn("12/12", self.check()[0])
        self.status["scans"][0]["faults"] = ["RUG_GUARD: TimeoutError"]
        self.status["fault_streak"] = sv.MAX_FAULT_CYCLES - 1
        message, restart = self.check()
        self.assertIn("11/12", message)
        self.assertFalse(restart)
        self.status["fault_streak"] += 1
        self.assertTrue(self.check()[1])
        self.status["fault_streak"] = 0
        votes = self.status["scans"][0]["votes"]
        votes[-1] = votes[0]
        self.assertTrue(self.check()[1])
        votes.pop()
        self.assertTrue(self.check()[1])

    def test_degraded_data_and_breaker_are_reported_without_restart(self):
        for changes, phrase in [
            ({"feed_outages": 1}, "preview"),
            ({"portfolio": {"stale": ["demo"]}}, "stale"),
            ({"portfolio": {"halt_until": self.now + 100}}, "halt"),
            ({"risk_outage": True}, "risk data"),
        ]:
            with self.subTest(phrase):
                self.status = _status(self.now) | changes
                message, restart = self.check()
                self.assertIn(phrase, message)
                self.assertFalse(restart)


class TemporaryState:
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="paper-watchdog-")
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)


class WorkerTests(TemporaryState, unittest.IsolatedAsyncioTestCase):
    async def test_start_preview_and_clean_stop_preserve_budget_and_release_lock(self):
        class Offline:
            client = None

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def scan(self, held, limit):
                return Batch(source="live")

        with patch.object(sv, "MarketFeeds", Offline):
            task = asyncio.create_task(sv.work(self.state, "temp", 60, 3))
            try:
                async with asyncio.timeout(15):
                    while read(self.state / "status.json").get("phase") != "watching":
                        if task.done():
                            await task
                            self.fail("worker exited before stop request")
                        await asyncio.sleep(.01)
                self.assertTrue(locked(self.state / "worker.lock"))
            finally:
                (self.state / "STOP").touch()
                await asyncio.wait_for(task, timeout=5)
        status = read(self.state / "status.json")
        self.assertEqual(status["phase"], "stopped")
        self.assertEqual(status["totals"]["entries"], 0)
        self.assertEqual(status["totals"]["previews"], 1)
        self.assertEqual(set(status["agents"]), set(AGENTS))
        self.assertEqual(set(status["workers"]), set(AGENTS))
        self.assertTrue(status["scans"])
        for scan in status["scans"]:
            self.assertEqual(tuple(v["agent"] for v in scan["votes"]), AGENTS)
            self.assertFalse(scan["faults"])
        self.assertEqual(Portfolio(self.state / "paper.json").snapshot()["cash"], 10)
        self.assertFalse(locked(self.state / "worker.lock"))

    async def test_missing_established_ledger_never_gets_refunded(self):
        for marker in ("account.created", "decisions.jsonl"):
            with self.subTest(marker):
                (self.state / marker).touch()
                with patch.object(sv, "MarketFeeds", side_effect=AssertionError("unexpected feed")):
                    with self.assertRaises(FileNotFoundError):
                        await sv.work(self.state, "temp", 60, 3)
                self.assertFalse((self.state / "paper.json").exists())
                (self.state / marker).unlink()

    async def test_lagging_discovery_does_not_prevent_a_hard_stop(self):
        p = Pipeline(self.state, Portfolio(self.state / "paper.json", "mock"))
        await p.process(_quote(time.time() - 1))
        self.assertEqual(p.account.held(), ["demo-river"])
        discovery = asyncio.Event()
        release = asyncio.Event()
        repriced = asyncio.Event()
        stop = asyncio.Event()

        class Stalled:
            client = None

            async def scan(self, held, limit):
                discovery.set()
                await release.wait()
                return Batch(source="mock")

            async def reprice(self, held):
                await discovery.wait()
                repriced.set()
                return Batch(source="mock", marks={held[0]: .70}, marks_at=time.time())

        task = asyncio.create_task(sv.serve(p, Stalled(), stop.is_set, 60, 3))
        try:
            await asyncio.wait_for(repriced.wait(), timeout=5)
            self.assertFalse(release.is_set())
            status = read(self.state / "status.json")
            self.assertEqual(status["phase"], "scanning")
            self.assertEqual(status["portfolio"]["positions"], [])
            self.assertEqual(status["portfolio"]["history"][-1]["action"], "HARD_STOP")
            self.assertFalse(task.done())
        finally:
            stop.set()
            release.set()
            await asyncio.wait_for(task, timeout=5)

    async def test_repeated_agent_crashes_request_a_clean_worker_replacement(self):
        async def broken(_):
            raise RuntimeError("offline fault")

        class Offline:
            client = None

            async def scan(self, held, limit):
                return _quote(time.time())

        engine = VotingEngine({**VOTERS, "WHALE_TRACKER": broken})
        p = Pipeline(self.state, Portfolio(None, "mock"), engine=engine)
        with self.assertRaises(ExceptionGroup) as failure:
            await asyncio.wait_for(sv.serve(p, Offline(), lambda: False, 0, 3), timeout=15)
        self.assertTrue(any("specialist fault" in str(e) for e in failure.exception.exceptions))
        self.assertEqual(p.status["fault_streak"], sv.MAX_FAULT_CYCLES)
        self.assertEqual(p.account.held(), [])


class SupervisorProcessTests(TemporaryState, unittest.TestCase):
    def test_old_worker_gets_same_bounded_snapshot_grace_after_hours_online(self):
        watch = sv.Supervisor(self.state, watch=True)
        watch.run_id = "current"
        watch.process = SimpleNamespace(pid=490)
        age, now = 43_200, time.time()
        status = _status(now) | {"pid": 490}
        self.assertFalse(watch._inspect(status, age, now)[1])
        self.assertTrue(watch._inspect(status | {"pid": 491}, age, now)[1])
        message, restart = watch._inspect({}, age + sv.HEARTBEAT, now)
        self.assertFalse(restart)
        self.assertIn("blocked", message)
        self.assertFalse((self.state / "DISARM").exists())
        write(self.state / "status.json", status | {"cycle": 900})
        watch._beat("running", message, status={})
        pulse = read(self.state / "supervisor.json")
        self.assertEqual((pulse["cycle"], pulse["online"], pulse["voted"]), (0, 0, 0))
        self.assertFalse(watch._inspect(status, age + 3, now)[1])
        self.assertFalse(watch._inspect({}, age + 3 + 2 * sv.HEARTBEAT, now)[1])
        self.assertTrue((self.state / "DISARM").exists())
        self.assertTrue(watch._inspect({}, age + 4 + sv.SNAPSHOT_GRACE, now)[1])

    def test_guarded_pulse_write_failure_disarms_and_next_tick_can_recover(self):
        watch = sv.Supervisor(self.state, watch=True, guardian_id="abc")
        watch.parent = SimpleNamespace(pid=45)
        watch.run_id = "current"
        with patch.object(sv, "write", side_effect=PermissionError("fixture")):
            watch._beat("running", "Fixture")
        self.assertTrue((self.state / "DISARM").exists())
        self.assertFalse((self.state / "supervisor.json").exists())
        watch._beat("running", "Recovered")
        pulse = read(self.state / "supervisor.json")
        self.assertEqual(pulse["message"], "Recovered")
        self.assertEqual(pulse["guardian_id"], "abc")
        self.assertTrue((self.state / "DISARM").exists())

    def test_group_failure_records_sanitized_types_and_revokes_authorization(self):
        incident = ExceptionGroup("private context", [RuntimeError("private text"),
                                                        TypeError("private token")])
        with patch.object(sv.signal, "signal"), patch.object(sv, "work", side_effect=incident):
            with self.assertRaises(SystemExit):
                sv.worker(self.state, "fixture", 30, 1, watch=True)
        self.assertTrue((self.state / "DISARM").exists())
        line = (self.state / "worker_errors.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("private", line)
        self.assertEqual(json.loads(line)["causes"], ["RuntimeError", "TypeError"])

    def test_duplicate_supervisor_cannot_clear_stop_signal(self):
        watch = sv.Supervisor(self.state)
        watch.stop_path.touch()
        with exclusive(self.state / "supervisor.lock"), patch.object(watch, "_spawn") as spawn:
            with self.assertRaises(Busy):
                watch.run()
            spawn.assert_not_called()
        self.assertTrue(watch.stop_path.exists())

    def test_worker_error_logged_without_exception_contents(self):
        with patch.object(sv.signal, "signal"), patch.object(sv, "work", side_effect=ValueError("private text")):
            with self.assertRaises(SystemExit) as exit_status:
                sv.worker(self.state, "temp", 60, 3)
        self.assertEqual(exit_status.exception.code, 1)
        line = (self.state / "worker_errors.jsonl").read_text(encoding="utf-8")
        self.assertEqual(json.loads(line)["error"], "ValueError")
        self.assertNotIn("private text", line)

    def test_heartbeat_does_not_reuse_previous_worker_equity(self):
        write(self.state / "status.json", _status(time.time(), "old") | {"portfolio": {"equity": 700}})
        watch = sv.Supervisor(self.state)
        watch.run_id = "new"
        watch._beat("running", "Waiting")
        self.assertIsNone(read(self.state / "supervisor.json")["equity"])

    def test_optional_report_failure_does_not_stop_heartbeat_or_emit_untrusted_data(self):
        watch = sv.Supervisor(self.state)
        watch.run_id = "fresh"
        with patch("dashboard.report.report_html", side_effect=RuntimeError("private text")):
            watch._beat("running", "Healthy")
        self.assertEqual(read(self.state / "supervisor.json")["state"], "running")
        line = (self.state / "report_errors.jsonl").read_text(encoding="utf-8")
        self.assertEqual(json.loads(line)["error"], "RuntimeError")
        self.assertNotIn("private text", line)
        watch._beat("running", "Healthy again")
        self.assertTrue((self.state / "report.html").is_file())

    def test_abnormal_supervisor_exit_is_not_labeled_as_a_stop_request(self):
        watch = sv.Supervisor(self.state)
        with patch.object(watch, "_spawn", side_effect=ArithmeticError("fixture")):
            with self.assertRaises(ArithmeticError):
                watch.run()
        self.assertEqual(read(self.state / "supervisor.json")["message"], "Supervisor failed")
        self.assertFalse(locked(self.state / "supervisor.lock"))

    def test_real_child_crash_restarts_with_fresh_identity_then_stops(self):
        # Real OS-level crash, actual lock cleanup and real spawn, no production worker.
        watch = sv.Supervisor(self.state)
        deadline = threading.Timer(25, watch.stop_path.touch)
        deadline.start()
        try:
            with patch.object(sv, "worker", _crash_then_recover), patch.object(sv, "HEARTBEAT", .05):
                watch.run()
        finally:
            deadline.cancel()
            deadline.join()
        first = read(self.state / "first.json")
        current = read(self.state / "status.json")
        beats = [json.loads(line) for line in
                 (self.state / "progress.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertNotEqual(first["run_id"], current["run_id"])
        self.assertTrue(any(row["state"] == "restarting" and "exit 23" in row["message"]
                            for row in beats))
        self.assertTrue(any(row["worker_pid"] == current["pid"] and row["equity"] == 10
                            and "12/12" in row["message"] for row in beats))
        self.assertEqual(current["phase"], "stopped")
        self.assertEqual(beats[-1]["state"], "stopped")
        self.assertEqual(beats[-1]["restarts"], 1)
        self.assertTrue(watch.stop_path.exists())
        self.assertFalse(locked(self.state / "worker.lock"))
        self.assertFalse(locked(self.state / "supervisor.lock"))
