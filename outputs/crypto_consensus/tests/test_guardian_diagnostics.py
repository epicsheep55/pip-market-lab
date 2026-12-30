"""Offline launcher and guardian failure paths. No child processes or services."""
import json
import tempfile
import unittest
from contextlib import ExitStack, nullcontext
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from core import guardian, health
from core.models import AGENTS
from core.storage import exclusive, locked, read, write

NOW = 1_800_000_000
LOCKS = ("guardian.lock", "supervisor.lock", "worker.lock")


class OfflineState(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))


class LaunchChecks(OfflineState):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(main, "STATE", self.state))
        self.enterContext(patch("builtins.print"))
        self.launch = self.enterContext(patch.object(
            main.subprocess, "Popen", side_effect=AssertionError("Unexpected launch")))
        self.pause = Mock()
        self.enterContext(patch.object(main, "time", SimpleNamespace(time=lambda: NOW, sleep=self.pause)))
        self.enterContext(patch.object(health, "time", SimpleNamespace(time=lambda: NOW)))
        self.guard = dict(state="running", at=NOW, guardian_id="a"*32, pid=1, supervisor_pid=2)
        self.supervisor = dict(state="running", at=NOW, guardian_id="a"*32, pid=2,
                               guardian_pid=1, worker_pid=3, run_id="run", online=12)
        self.worker = dict(pid=3, run_id="run", mode="live", paper=False, phase="scanning",
                           workers={name: dict(pid=i, heartbeat=NOW, state="ready")
                                    for i, name in enumerate(AGENTS, start=100)})
        write(self.state / "guardian.json", self.guard)
        write(self.state / "supervisor.json", self.supervisor)
        write(self.state / "status.json", self.worker)
        (self.state / "DISARM").touch()

    def tearDown(self):
        self.launch.assert_not_called()
        self.assertTrue((self.state / "DISARM").exists())

    def test_incomplete_ownership_never_reports_success_or_starts_another_owner(self):
        for size in (1, 2):
            for owners in combinations(LOCKS, size):
                with self.subTest(owners=owners), ExitStack() as stack:
                    for name in owners:
                        stack.enter_context(exclusive(self.state / name))
                    self.assertFalse(main.start(60, 3))

    def test_stale_mismatched_or_incomplete_generations_fail_closed(self):
        for name in LOCKS:
            self.enterContext(exclusive(self.state / name))
        for file, row, change in (
            ("guardian", self.guard, {"at": NOW - 11}),
            ("supervisor", self.supervisor, {"at": NOW - 11}),
            ("supervisor", self.supervisor, {"guardian_id": "b"*32}),
            ("status", self.worker, {"run_id": "old"}),
            ("status", self.worker, {"workers": {}}),
        ):
            with self.subTest(file=file, change=change):
                target = self.state / (file + ".json")
                write(target, row | change)
                self.assertFalse(main.start(60, 3))
                write(target, row)

    def test_one_late_heartbeat_can_confirm_the_existing_scanner(self):
        for name in LOCKS:
            self.enterContext(exclusive(self.state / name))
        path = self.state / "supervisor.json"
        write(path, self.supervisor | {"state": "starting"})
        self.pause.side_effect = lambda _: write(path, self.supervisor)
        self.assertTrue(main.start(60, 3))
        self.pause.assert_called_once()

    def test_stop_wins_during_the_bounded_wait(self):
        with exclusive(self.state / "supervisor.lock"):
            self.pause.side_effect = lambda _: (self.state / "STOP").touch()
            self.assertFalse(main.start(60, 3))
        self.pause.assert_called_once()
        self.assertTrue((self.state / "STOP").exists())

    def test_stop_arriving_during_health_read_cannot_report_success(self):
        for name in LOCKS:
            self.enterContext(exclusive(self.state / name))
        snapshot = health.health

        def stop_after_read(path):
            view = snapshot(path)
            (path / "STOP").touch()
            return view

        with patch.object(health, "health", side_effect=stop_after_read):
            self.assertFalse(main.start(60, 3))


class CleanupChecks(OfflineState):
    def setUp(self):
        super().setUp()
        self.watch = guardian.Guardian(self.state)
        self.child = SimpleNamespace(pid=42)
        self.enterContext(patch.object(guardian, "serve_dashboard", return_value=nullcontext()))

    def events(self):
        text = (self.state / "guardian_events.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("private diagnostic", text)
        return [json.loads(line) for line in text.splitlines()]

    def test_transient_error_retries_the_same_handle_after_recording_the_reason(self):
        self.watch.process = self.child
        calls = []

        def cleanup(child):
            self.assertIs(child, self.child)
            self.assertTrue(self.watch.disarm_path.exists())
            self.assertTrue(locked(self.state / "guardian.lock"))
            calls.append(child)
            if len(calls) == 1:
                self.assertIn("heartbeat expired", self.events()[-1]["message"])
                raise PermissionError("private diagnostic")
            self.assertIn("PermissionError", self.events()[-1]["message"])

        with exclusive(self.state / "guardian.lock"), patch.object(guardian, "MAX_BACKOFF", 0), \
                patch.object(guardian, "finish_owned", side_effect=cleanup), \
                patch.object(guardian.time, "sleep") as pause:
            self.watch._recover(1, "Supervisor heartbeat expired")
        pause.assert_called_once()
        self.assertEqual(len(calls), 2)
        self.assertIsNone(self.watch.process)
        self.assertEqual(self.watch.restarts, 1)
        self.assertTrue(self.watch.disarm_path.exists())

    def test_failed_cleanup_cannot_spawn_a_replacement_or_hide_the_final_state(self):
        def start():
            self.watch.process = self.child

        with patch.object(self.watch, "_spawn", side_effect=start) as spawn, \
                patch.object(self.watch, "_monitor", return_value="Supervisor heartbeat expired"), \
                patch.object(guardian, "finish_owned", side_effect=RuntimeError("private diagnostic")), \
                patch.object(guardian.time, "sleep", side_effect=lambda _: self.watch.stop_path.touch()), \
                self.assertRaises(RuntimeError):
            self.watch.run()
        spawn.assert_called_once()
        end = self.events()[-1]
        self.assertEqual(end["state"], "stopped")
        self.assertIn("cleanup failed (RuntimeError)", end["message"])
        self.assertEqual(read(self.state / "guardian.json"), {k: v for k, v in end.items() if k != "utc"})
        self.assertTrue(self.watch.stop_path.exists() and self.watch.disarm_path.exists())

    def test_failed_shutdown_still_journals_when_snapshot_is_locked(self):
        with patch.object(self.watch, "_loop", side_effect=ArithmeticError("private diagnostic")), \
                patch.object(guardian, "write", side_effect=PermissionError), \
                self.assertRaises(ArithmeticError):
            self.watch.run()
        self.assertEqual(self.events()[-1]["state"], "stopped")
        self.assertIn("ArithmeticError", self.events()[-1]["message"])
        self.assertTrue(self.watch.disarm_path.exists())

    def test_closed_handle_does_not_mask_final_diagnostic(self):
        class Closed:
            @property
            def pid(self):
                raise ValueError("private diagnostic")

        self.watch.process = Closed()
        self.watch._beat("stopped", "Cleanup unavailable")
        end = self.events()[-1]
        self.assertEqual(end["message"], "Cleanup unavailable")
        self.assertIsNone(end["supervisor_pid"])
