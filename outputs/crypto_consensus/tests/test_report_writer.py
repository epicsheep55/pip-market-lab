"""Exercises the guarded optional HTML path only, without prices or wallets."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core import supervisor as sv
from core.storage import read, write


class StaticReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.st = Path(temp.name)
        self.page = self.st / "report.html"
        self.watch = sv.Supervisor(self.st, watch=True, guardian_id="test")
        self.watch.run_id = "A"
        self.watch.parent = SimpleNamespace(pid=104, is_alive=lambda: True)
        self.waiting = threading.Event()
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        self.calls = []

    def pulse(self, cycle, state="running", owner=None):
        self.watch._beat(state, "sample", status={
            "run_id": owner or self.watch.run_id, "cycle": cycle,
            "portfolio": {"positions": [], "equity": 8.0}})

    @staticmethod
    def html(status, info, guardian):
        return str(info["cycle"])

    def blocking(self, target):
        self.waiting.set()
        if not self.release.wait(4):
            raise RuntimeError("stuck test fixture")
        return target()

    def test_report_delay_coalesces_without_stopping_guarded_pulses(self):
        def slow(path, page):
            self.assertEqual(path, self.page)
            self.calls.append(page)
            if page == "1":
                self.blocking(lambda: None)
            return saved(path, page)

        saved = sv.write_text
        with patch("dashboard.report.report_html", self.html), patch.object(sv, "write_text", slow):
            with self.watch._reporting():
                self.pulse(1)
                self.assertTrue(self.waiting.wait(2))
                try:
                    first = read(self.st / "supervisor.json")
                    for k in range(2, 18):
                        self.pulse(k)
                    last = read(self.st / "supervisor.json")
                    self.assertEqual(last["cycle"], 17)
                    self.assertGreater(last["at"], first["at"])
                    self.assertEqual(self.calls, ["1"])
                    self.assertTrue(self.watch._pages._thread.daemon)
                    self.assertFalse((self.st / "DISARM").exists())
                finally:
                    self.release.set()
            self.assertEqual(self.calls, ["1", "17"])
            self.assertEqual(self.page.read_text(), "17")

    def test_slow_render_loses_ownership_and_never_writes(self):
        def slow(*args):
            return self.blocking(lambda: "obsolete")

        for change in ("owner", "STOP", "timestamp", "run", "phase"):
            (self.st / "STOP").unlink(missing_ok=True)
            self.waiting.clear()
            self.release.clear()
            with self.subTest(change=change), patch("dashboard.report.report_html", slow):
                with self.watch._reporting():
                    self.watch.last_record = None
                    self.pulse(3)
                    self.assertTrue(self.waiting.wait(2))
                    try:
                        info = read(self.st / "supervisor.json")
                        if change == "owner":
                            info["guardian_id"] = "another"
                        elif change == "STOP":
                            (self.st / "STOP").touch()
                        elif change == "timestamp":
                            info["at"] += .01
                        elif change == "run":
                            info["run_id"] = "replacement"
                        else:
                            info["state"] = "restarting"
                        write(self.st / "supervisor.json", info)
                    finally:
                        self.release.set()
                self.assertFalse(self.page.exists())

    def test_stale_stamp_does_not_refresh_itself(self):
        pulse = dict(at=time.time()-32, state="running", run_id="x")
        write(self.st / "supervisor.json", pulse)
        with patch("dashboard.report.report_html", self.html):
            sv._render_snapshot(self.st, {}, {**pulse, "cycle": 5}, guarded=True)
        self.assertFalse(self.page.exists())
        self.assertEqual(read(self.st / "supervisor.json"), pulse)
        self.assertFalse((self.st / "report_errors.jsonl").exists())

    def test_guarded_thread_failure_never_falls_back_to_inline_write(self):
        with patch.object(sv._ReportWriter, "start", side_effect=RuntimeError("fixture")), \
                patch.object(sv, "_render_snapshot") as render:
            with self.watch._reporting():
                self.pulse(12)
            render.assert_not_called()
        self.assertEqual(read(self.st / "supervisor.json")["cycle"], 12)

    def test_pulse_write_failure_still_revokes_swaps(self):
        with self.watch._reporting(), patch.object(sv, "write", side_effect=PermissionError()):
            self.pulse(2)
        self.assertTrue((self.st / "DISARM").exists())
        self.assertFalse(self.page.exists())
        self.assertFalse((self.st / "supervisor.json").exists())

    def test_old_worker_snapshot_replaced_with_empty_mapping(self):
        captured = []
        def html(status, info, guardian):
            captured.append((status, info["cycle"], info["equity"]))
            return "redacted"
        with patch("dashboard.report.report_html", html), self.watch._reporting():
            self.pulse(5, owner="wrong")
        self.assertEqual(captured, [({}, 0, None)])

    def test_report_exceptions_do_not_expose_private_text(self):
        with patch("dashboard.report.report_html", side_effect=ValueError("do not record")):
            with self.watch._reporting():
                self.pulse(8)
        entries = (self.st / "report_errors.jsonl").read_text()
        self.assertNotIn("do not record", entries)
        self.assertEqual(json.loads(entries)["error"], "ValueError")
        self.assertEqual(read(self.st / "supervisor.json")["cycle"], 8)

    def test_shutdown_cannot_wait_indefinitely_for_html(self):
        def slow(*_):
            return self.blocking(lambda: "old")

        with patch("dashboard.report.report_html", slow):
            try:
                with self.watch._reporting():
                    reporter = self.watch._pages
                    self.pulse(9)
                    self.assertTrue(self.waiting.wait(2))
                    self.watch._disarm()
                    self.pulse(10, "stopped")
                    t = time.monotonic()
                self.assertLess(time.monotonic()-t, 1.5)
                self.assertIsNone(self.watch._pages)
                self.assertEqual(read(self.st / "supervisor.json")["state"], "stopped")
                self.assertTrue((self.st / "DISARM").exists())
                self.assertIsNone(reporter._pending)
            finally:
                self.release.set()
                reporter._thread.join(2)
            self.assertFalse(reporter._thread.is_alive())
            self.assertFalse(self.page.exists())

    def test_owned_lifecycle_releases_worker_on_failure(self):
        def boom():
            self.assertTrue(self.watch._pages._thread.is_alive())
            raise ArithmeticError("fixture")
        with patch("dashboard.report.report_html", self.html), \
             patch.object(self.watch, "_spawn", side_effect=boom):
            with self.assertRaises(ArithmeticError):
                self.watch.run()
        self.assertIsNone(self.watch._pages)
        self.assertTrue((self.st / "DISARM").exists())
        self.assertEqual(read(self.st / "supervisor.json")["state"], "stopped")

    def test_no_reporter_for_missing_parent(self):
        self.watch.parent = None
        with patch.object(sv._ReportWriter, "start") as start, self.assertRaises(RuntimeError):
            self.watch.run()
        start.assert_not_called()

    def test_unguarded_behaviour_is_synchronous(self):
        self.watch.guardian_id = ""
        with self.watch._reporting(), patch("dashboard.report.report_html", return_value="direct"):
            self.pulse(1)
            self.assertEqual(self.page.read_text(), "direct")


if __name__ == "__main__":
    unittest.main()
