"""Abrupt restart and failed launch checks. No subprocess, service or wallet."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from core import health
from core.models import AGENTS
from core.storage import exclusive, write
from live import watch
from live.admission import MonitorLost, monitor_identity


NOW = 1_800_000_000
OLD, NEW = "a" * 32, "b" * 32
LOCKS = ("guardian.lock", "supervisor.lock", "worker.lock")


class RestartSafety(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.stop = self.state / "STOP"
        self.disarm = self.state / "DISARM"
        self.enterContext(patch.object(main, "STATE", self.state))
        self.output = self.enterContext(patch("builtins.print"))
        self.launch = self.enterContext(patch.object(main.subprocess, "Popen"))
        self.url = self.enterContext(patch("dashboard.server.dashboard_url", return_value="fixture"))
        self.clock = SimpleNamespace(time=lambda: NOW, sleep=Mock())
        for module in (main, health, watch):
            self.enterContext(patch.object(module, "time", self.clock))
        self.publish(OLD)

    def publish(self, generation, *, online=12, restarts=0):
        common = dict(guardian_id=generation, state="running", started_at=NOW, at=NOW)
        write(self.state / "guardian.json", dict(common, pid=1, supervisor_pid=2))
        write(self.state / "supervisor.json", dict(common, pid=2, guardian_pid=1, worker_pid=3,
                                                  online=12, restarts=restarts, run_id=generation))
        workers = {name: dict(pid=i, state="ready", heartbeat=NOW)
                   for i, name in enumerate(AGENTS[:online], 10)}
        write(self.state / "status.json", dict(pid=3, run_id=generation, mode="live", paper=False,
                                               progress_at=NOW, phase="scanning", workers=workers))

    def claim(self, locks=LOCKS):
        for name in locks:
            self.enterContext(exclusive(self.state / name))

    def test_fresh_snapshots_after_crash_do_not_restore_session(self):
        write(self.state / "account-view.json", dict(wallet="fixture", as_of=NOW, cash=10,
              capital=10, budget=10, equity=10, positions=[], pending=False, armed=True,
              authorized=True, funded=True))
        account = watch.WatchAccount(self.state)
        with exclusive(self.state / "execution.lock"), exclusive(self.state / "active.lock"):
            self.assertTrue(account.snapshot()["armed"])
        self.assertFalse(account.snapshot()["authorized"])
        with self.assertRaises(MonitorLost):
            monitor_identity(self.state, NOW)

        def launch(*args, **kwargs):
            self.assertTrue(self.disarm.exists())
            self.claim()
            self.publish(NEW)
            return Mock(poll=Mock(return_value=None))

        self.launch.side_effect = launch
        self.assertTrue(main.start(30, 3))
        self.assertEqual(monitor_identity(self.state, NOW)[0], NEW)
        self.assertFalse(account.snapshot()["armed"])
        self.assertTrue(self.disarm.exists())
        self.url.assert_called_once()

    def test_old_generation_with_reused_pids_cannot_confirm_a_new_launch(self):
        self.publish(OLD, restarts=2)

        def launch(*args, **kwargs):
            self.claim()
            return Mock(poll=Mock(return_value=None))

        self.launch.side_effect = launch
        self.clock.sleep.side_effect = lambda _: self.publish(NEW)
        self.assertTrue(main.start(30, 3))
        self.clock.sleep.assert_called_once()

    def test_fresh_launch_requires_three_owners_and_all_voters(self):
        def launch(*args, **kwargs):
            self.claim(LOCKS[:2])
            self.publish(NEW)
            return Mock(poll=Mock(return_value=None))

        def advance(_):
            if self.clock.sleep.call_count == 1:
                self.claim(LOCKS[2:])
                self.publish(NEW, online=11)
            else:
                self.publish(NEW)

        self.launch.side_effect = launch
        self.clock.sleep.side_effect = advance
        self.assertTrue(main.start(30, 3))
        self.assertEqual(self.clock.sleep.call_count, 2)

    def test_stop_during_new_launch_blocks_ready_message(self):
        def launch(*args, **kwargs):
            self.claim()
            self.publish(NEW)
            self.stop.touch()
            return Mock(poll=Mock(return_value=None))

        self.launch.side_effect = launch
        self.assertFalse(main.start(30, 3))
        self.url.assert_not_called()
        self.assertTrue(self.stop.exists() and self.disarm.exists())

    def test_failed_spawn_restores_manual_stop_without_exposing_diagnostics(self):
        self.stop.touch()
        self.launch.side_effect = PermissionError("private diagnostic")
        self.assertFalse(main.start(30, 3))
        self.assertTrue(self.stop.exists() and self.disarm.exists())
        self.assertIn("PermissionError", str(self.output.call_args_list))
        self.assertNotIn("private diagnostic", str(self.output.call_args_list))
        self.assertFalse(main.start(30, 3, respect_stop=True))
        self.launch.assert_called_once()

    def test_guardian_exiting_before_handshake_restores_manual_stop(self):
        self.stop.touch()
        self.launch.return_value.poll.return_value = 1
        self.assertFalse(main.start(30, 3))
        self.assertTrue(self.stop.exists() and self.disarm.exists())
        self.assertIn("guardian_events.jsonl", str(self.output.call_args_list))
        self.url.assert_not_called()

    def test_worker_only_survivor_prevents_a_false_shutdown_confirmation(self):
        with exclusive(self.state / "worker.lock"):
            self.assertFalse(main.stop())
        self.assertTrue(self.stop.exists() and self.disarm.exists())
        self.assertTrue(main.stop())
