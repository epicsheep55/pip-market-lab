"""Tests run entirely in temporary state, with no wallet or external network."""
from __future__ import annotations

import asyncio
from contextlib import nullcontext
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import httpx

from core import guardian as guard
from core import supervisor as sv
from core.models import AGENTS, Batch
from core.pipeline import Pipeline
from core.storage import Busy, exclusive, locked, read, write
from data.mock import strong
from live.watch import WatchAccount


class Offline:
    """The worker's only quote provider in these tests."""
    client = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def scan(self, held, limit):
        return Batch(source="live", candidates=[
            strong(time.time(), symbol="TEST", source="live", mint="offline-test")])


async def _offline_screen(client, candidates, *args):
    return candidates, {"Jupiter": "fixture"}


def _offline_worker(state, run_id, interval, limit, watch):
    # Multiprocessing spawn imports a fresh module at each process boundary.
    with patch.object(sv, "MarketFeeds", Offline), \
            patch("data.local_access.refresh_query_access"), \
            patch("core.pipeline.screen", _offline_screen):
        sv.worker(state, run_id, interval, limit, watch)


def _offline_supervisor(state, interval, limit, guardian_id):
    with patch.object(sv, "worker", _offline_worker), patch.object(sv, "HEARTBEAT", .15):
        guard._supervise(state, interval, limit, guardian_id)


def _hung_once(state, interval, limit, guardian_id):
    """Publish a single valid pulse and then stop making progress."""
    with exclusive(state / "supervisor.lock"):
        if (state / "first.json").exists():
            (state / "STOP").touch()
            return
        pulse = dict(pid=os.getpid(), guardian_pid=os.getppid(), guardian_id=guardian_id,
                     at=time.time(), state="running")
        write(state / "first.json", pulse)
        write(state / "supervisor.json", pulse)
        time.sleep(30)


class TemporaryState:
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="pip-offline-guardian-")
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.guard = guard.Guardian(self.state, 30, 3)
        self.dashboard = self.enterContext(patch.object(
            guard, "serve_dashboard", side_effect=lambda _state: nullcontext()))

    def events(self):
        path = self.state / "guardian_events.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class GuardSafety(TemporaryState, unittest.TestCase):
    def test_reject_previous_process_or_generation_and_expired_heartbeat(self):
        now = 1_800_000_000
        pulse = dict(at=now, state="running", guardian_id="abc", pid=901, guardian_pid=88)
        self.assertTrue(guard.current_pulse(pulse, 88, 901, "abc", now))
        for change in ({"at": now - guard.SILENCE - 1}, {"at": now + 3}, {"at": False},
                       {"at": float("nan")}, {"at": "yesterday"}, {"pid": 99},
                       {"guardian_pid": 7}, {"guardian_id": "old"}, {"state": "stopped"}):
            with self.subTest(change=change):
                self.assertFalse(guard.current_pulse(pulse | change, 88, 901, "abc", now))

    def test_duplicate_launch_does_not_modify_stop_or_disarm(self):
        self.guard.stop_path.touch()
        for lock in ("guardian.lock", "supervisor.lock", "worker.lock"):
            with self.subTest(lock=lock), exclusive(self.state / lock):
                with self.assertRaises(Busy):
                    self.guard.run()
                self.assertTrue(self.guard.stop_path.exists())
                self.assertFalse(self.guard.disarm_path.exists())
        with exclusive(self.state / "guardian.lock"):
            with self.assertRaises(Busy):
                sv.Supervisor(self.state, watch=True).run()
        self.assertTrue(self.guard.stop_path.exists())
        self.dashboard.assert_not_called()

    def test_emergency_stop_during_launch_is_durable(self):
        self.guard.stop_path.touch()
        with patch.object(self.guard, "_spawn") as start:
            self.guard.run(preserve_stop=True)
            start.assert_not_called()
        self.assertTrue(self.guard.stop_path.exists())
        self.assertTrue(self.guard.disarm_path.exists())
        self.assertEqual(read(self.state / "guardian.json")["state"], "stopped")
        self.dashboard.assert_not_called()

    def test_separate_heartbeat_survives_diagnostic_file_locks(self):
        with patch.object(guard, "append", side_effect=PermissionError):
            self.guard._beat("starting", "Fixture")
        self.assertEqual(read(self.state / "guardian.json")["state"], "starting")
        with patch.object(guard, "write", side_effect=PermissionError):
            self.guard._beat("running", "Pulse unavailable")
        self.assertTrue(self.guard.disarm_path.exists())
        self.guard._beat("running", "Pulse restored")
        self.assertEqual(read(self.state / "guardian.json")["message"], "Pulse restored")
        self.assertTrue(self.guard.disarm_path.exists())

    def test_backoff_capped_stop_takes_priority(self):
        with patch.object(guard.time, "sleep", side_effect=lambda n: self.guard.stop_path.touch()):
            self.guard._recover(7, "Fault")
        self.assertIn("60s", self.events()[-1]["message"])
        self.assertTrue(self.guard.disarm_path.exists())
        self.assertTrue(self.guard.stop_path.exists())
        with patch.object(self.guard, "_spawn") as start:
            self.guard._loop()
            start.assert_not_called()

    def test_clock_advance_and_rollback_invalidate_current_generation(self):
        for jump in (3600, -30):
            with self.subTest(jump=jump), patch.object(guard, "time") as clock:
                clock.monotonic.side_effect = (100, 101)
                clock.time.side_effect = (1000, 1000 + jump)
                self.assertIn("clock", self.guard._monitor())

    def test_spawn_failure_sanitized_and_keyboard_stop_disarms(self):
        error = OSError("must not appear in diagnostics")
        with patch.object(self.guard, "_spawn", side_effect=[error, KeyboardInterrupt]), \
                patch.object(guard, "MAX_BACKOFF", .01):
            self.guard.run()
        self.assertEqual(self.guard.restarts, 1)
        self.assertIn("OSError", str(self.events()))
        self.assertNotIn("must not appear", str(self.events()))
        self.assertTrue(self.guard.disarm_path.exists())
        self.assertTrue(self.guard.stop_path.exists())
        self.assertFalse(locked(self.state / "guardian.lock"))

    def test_unresponsive_supervisor_replaced_even_if_process_is_alive(self):
        deadline = threading.Timer(18, self.guard.stop_path.touch)
        deadline.start()
        try:
            with patch.object(guard, "_supervise", _hung_once), patch.object(guard, "PULSE", .1), \
                    patch.object(guard, "SILENCE", 3), patch.object(guard, "MAX_BACKOFF", .2):
                self.guard.run()
        finally:
            deadline.cancel()
            deadline.join()
        self.assertEqual(self.guard.restarts, 1)
        first = read(self.state / "first.json")
        self.assertNotEqual(first["guardian_id"], self.guard.guardian_id)
        self.assertTrue(any("heartbeat expired" in row["message"] for row in self.events()))
        self.assertFalse(locked(self.state / "supervisor.lock"))
        self.assertTrue(self.guard.disarm_path.exists())

    def test_kill_owned_supervisor_then_twelve_new_voters_complete_new_ballot(self):
        observations, errors = [], []

        def wait_for_two_generations():
            try:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    time.sleep(.05)
                    g = read(self.state / "guardian.json")
                    p = read(self.state / "supervisor.json")
                    s = read(self.state / "status.json")
                    child = self.guard.process
                    if (child is None or g.get("state") != "running" or p.get("online") != 12
                            or p.get("voted") != 12
                            or p.get("run_id") != s.get("run_id") or s.get("phase") != "watching"
                            or p.get("cycle") != s.get("cycle")
                            or g.get("supervisor_pid") != p.get("pid") or child.pid != p.get("pid")
                            or p.get("guardian_id") != g.get("guardian_id")
                            or observations and p["guardian_id"] == observations[0]["guardian_id"]):
                        continue
                    self.assertEqual(len({v["pid"] for v in s["workers"].values()}), 12)
                    self.assertEqual(set(s["workers"]), set(AGENTS))
                    self.assertTrue(all(v["ballots"] and v["last_pid"] == v["pid"]
                                        for v in s["workers"].values()))
                    votes = s["scans"][0]["votes"]
                    self.assertEqual(len(votes), 12)
                    self.assertEqual(tuple(v["agent"] for v in votes), AGENTS)
                    self.assertFalse(s["scans"][0]["faults"])
                    self.assertTrue(all(s["workers"][v["agent"]]["last_vote"] == v["vote"]
                                        for v in votes))
                    self.assertFalse(s["portfolio"]["armed"])
                    self.assertFalse(s["scans"][0]["entered"])
                    self.assertTrue(self.guard.disarm_path.exists())
                    observations.append(p)
                    if len(observations) == 2:
                        return
                    # Only a temporary flag and the direct child handle created
                    # by this test. No application accounts or PID lookups.
                    self.guard.disarm_path.unlink()
                    child.terminate()
                raise TimeoutError("The isolated guardian did not recover")
            except BaseException as exc:
                errors.append(exc)
            finally:
                self.guard.stop_path.touch()

        observer = threading.Thread(target=wait_for_two_generations, daemon=True)
        with patch.object(guard, "_supervise", _offline_supervisor), \
                patch.object(guard, "PULSE", .1), patch.object(guard, "MAX_BACKOFF", .8):
            observer.start()
            try:
                self.guard.run()
            finally:
                self.guard.stop_path.touch()
                observer.join(timeout=5)
        if errors:
            raise errors[0]
        self.assertEqual(len(observations), 2)
        for name in ("guardian_id", "run_id"):
            self.assertNotEqual(observations[0][name], observations[1][name])
        self.assertLess(observations[0]["cycle"], observations[1]["cycle"])
        self.assertTrue(any("Supervisor ended" in r["message"] for r in self.events()))
        self.dashboard.assert_called_once_with(self.state)
        self.assertEqual(read(self.state / "guardian.json")["state"], "stopped")
        self.assertTrue(self.guard.stop_path.exists())
        self.assertTrue(self.guard.disarm_path.exists())
        self.assertFalse((self.state / "paper.json").exists())
        self.assertFalse((self.state / "execution.lock").exists())
        for lock in ("guardian.lock", "supervisor.lock", "worker.lock"):
            self.assertFalse(locked(self.state / lock))


class DisconnectTests(TemporaryState, unittest.IsolatedAsyncioTestCase):
    async def test_feed_connection_failure_invalidates_old_signals_then_recovers(self):
        self.enterContext(patch("data.local_access.refresh_query_access"))
        self.enterContext(patch("core.pipeline.screen", _offline_screen))
        class Reconnecting(Offline):
            calls = 0

            async def scan(self, held, limit):
                self.calls += 1
                if self.calls == 1:
                    raise httpx.ConnectError("private failure")
                self.after = read(state / "signals.json")
                self.snapshot = read(state / "status.json")
                return await super().scan(held, limit)

        state = self.state
        write(state / "signals.json", {"cycle": 98, "candidates": [{"mint": "prior"}]})
        pipe = Pipeline(state, WatchAccount(state), run_id="fixture")
        feeds = Reconnecting()
        await asyncio.wait_for(sv.serve(pipe, feeds, lambda: pipe.status["cycle"] >= 2, 0, 3), 5)
        self.assertEqual(feeds.after["candidates"], [])
        self.assertEqual(feeds.snapshot["feed_outages"], 1)
        self.assertNotIn("private failure", str(feeds.snapshot))
        self.assertEqual(pipe.status["feed_outages"], 0)
        votes = pipe.status["scans"][0]["votes"]
        self.assertEqual(len(votes), 12)
        self.assertEqual(tuple(v["agent"] for v in votes), AGENTS)
        self.assertEqual(pipe.status["scans"][0]["faults"], ())
        self.assertEqual(pipe.totals["errors"], 1)
        self.assertEqual(pipe.totals["entries"], 0)
        self.assertEqual(pipe.totals["previews"], 0)
