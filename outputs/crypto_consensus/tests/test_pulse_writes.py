"""Fault injection on temporary files only. No app, credentials or real orders."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
from unittest import TestCase
from unittest.mock import patch

from core import storage, supervisor


def io(code):
    exc = OSError(12, "not for logging", "/private/details")
    exc.winerror = code
    return exc


class PulseWrites(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name)
        self.target = self.state / "status.json"

    def test_all_live_heartbeat_paths_recover_short_resource_error(self):
        original = storage._write_once
        for name in ("supervisor.json", "status.json", "guardian.json"):
            for code in (5, 8, 14, 32, 33, 1450, 1455):
                path = self.state / name
                attempts = []
                def emit(p, text):
                    attempts.append((p, text))
                    if len(attempts) == 1:
                        raise io(code)
                    original(p, text)
                with patch.object(storage, "_write_once", side_effect=emit), patch.object(storage.time, "sleep"):
                    storage.write(path, {"at": 1100, "ok": True})
                self.assertEqual(attempts, [(path, '{"at":1100,"ok":true}')] * 2)
                self.assertEqual(storage.read(path), {"at": 1100, "ok": True})

    def test_sharing_violation_keeps_previous_complete_snapshot_until_rename(self):
        storage.write(self.target, {"at": 4})
        raw = os.replace
        calls = []
        def swap(src, dst):
            self.assertEqual(storage.read(dst), {"at": 4})
            self.assertEqual(storage.read(src), {"at": 5})
            calls.append(src)
            if len(calls) == 1:
                raise io(32)
            raw(src, dst)
        with patch.object(storage.os, "replace", side_effect=swap), patch.object(storage.time, "sleep"):
            storage.write(self.target, {"at": 5})
        self.assertEqual(len(calls), 2)
        self.assertEqual(storage.read(self.target), {"at": 5})
        self.assertEqual(list(self.state.iterdir()), [self.target])

    def test_write_open_error_recovered_with_same_timestamp(self):
        original = storage.tempfile.NamedTemporaryFile
        attempts = 0
        def open_file(*args, **kw):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise io(1450)
            return original(*args, **kw)
        with patch.object(storage.tempfile, "NamedTemporaryFile", side_effect=open_file), patch.object(storage.time, "sleep"):
            storage.write(self.target, {"at": 222})
        self.assertEqual(attempts, 3)
        self.assertEqual(storage.read(self.target)["at"], 222)

    def test_repeated_error_never_returns_previous_value_as_a_success(self):
        storage.write(self.target, {"at": 2})
        with patch.object(storage, "_write_once", side_effect=io(1450)) as w, patch.object(
                storage.time, "sleep") as nap, patch.object(storage.time, "monotonic", return_value=10):
            with self.assertRaises(OSError) as occurred:
                storage.write(self.target, {"at": 3})
        self.assertEqual(w.call_count, 6)
        self.assertLess(sum(x.args[0] for x in nap.call_args_list), .35)
        self.assertEqual(occurred.exception.pip_pulse, "status.json")
        self.assertEqual(storage.read(self.target)["at"], 2)

    def test_delayed_error_exits_immediately_if_clock_expired(self):
        with patch.object(storage, "_write_once", side_effect=io(8)) as w, patch.object(
                storage.time, "sleep") as nap, patch.object(storage.time, "monotonic", side_effect=[1, 1.5]):
            with self.assertRaises(OSError):
                storage.write(self.target, {})
        self.assertEqual(w.call_count, 1)
        nap.assert_not_called()

    def test_disk_full_and_ambiguous_errors_propagate_once(self):
        for failure in (io(112), io(123), FileNotFoundError(), OSError()):
            with patch.object(storage, "_write_once", side_effect=failure) as w, patch.object(storage.time, "sleep") as nap:
                with self.assertRaises(OSError):
                    storage.write(self.target, {})
            self.assertEqual(w.call_count, 1)
            nap.assert_not_called()

    def test_no_repeat_on_accounts_orders_signals_or_warning_state(self):
        for filename in ("account-view.json", "orders.json", "signals.json", "market-warnings.json", "paper.json"):
            with patch.object(storage, "_write_once", side_effect=io(1455)) as w, patch.object(storage.time, "sleep") as nap:
                with self.assertRaises(OSError):
                    storage.write(self.state / filename, {})
            self.assertEqual(w.call_count, 1)
            nap.assert_not_called()

    def test_success_does_not_depend_on_an_extra_unlink(self):
        with patch.object(Path, "unlink", side_effect=io(1450)):
            storage.write(self.target, {"at": 3})
        self.assertEqual(storage.read(self.target)["at"], 3)

    def test_resource_recovery_read_does_not_fall_back_to_cached_pulse(self):
        with patch.object(Path, "read_text", side_effect=[io(1450), '{"at":80}']), patch.object(storage.time, "sleep"):
            self.assertEqual(storage.read(self.target), {"at": 80})
        with patch.object(Path, "read_text", side_effect=io(1450)), patch.object(storage.time, "sleep"):
            self.assertEqual(storage.read(self.target), {})
        with patch.object(Path, "read_text", side_effect=io(1450)) as w, patch.object(storage.time, "sleep"):
            self.assertEqual(storage.read(self.state/"account-view.json"), {})
            self.assertEqual(w.call_count, 1)

    def test_exception_detail_is_bounded_and_contains_no_path(self):
        failed = io(1450)
        failed.pip_pulse = "status.json"
        other = io(8)
        other.pip_pulse = "private-address"
        group = ExceptionGroup("details", [ExceptionGroup("secret", [failed, other]), ValueError("private")])
        summary = supervisor._io_codes(group)
        self.assertEqual(summary, [dict(errno=12, winerror=1450, snapshot="status.json"), dict(errno=12, winerror=8)])
        self.assertEqual(len(supervisor._io_codes(ExceptionGroup("", [failed]*50))), 8)
        self.assertNotIn("private", json.dumps(summary))

    def test_worker_still_disarms_on_final_resource_failure(self):
        failed = io(1455)
        failed.pip_pulse = "status.json"
        with patch.object(supervisor.signal, "signal"), patch.object(supervisor, "work",
                side_effect=ExceptionGroup("private", [failed])), self.assertRaises(SystemExit):
            supervisor.worker(self.state, "test", 30, 3, watch=True)
        self.assertTrue((self.state/"DISARM").is_file())
        content = (self.state/"worker_errors.jsonl").read_text("utf8")
        self.assertEqual(json.loads(content)["io"][0]["winerror"], 1455)
        self.assertNotIn("private", content)
