"""Unprivileged, temporary Windows snapshots. No live monitor or wallet process."""
import ctypes
import errno
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from core import storage
from live.admission import MonitorLost, monitor_identity


def conflict():
    return PermissionError(errno.EACCES,"private details")


class PulseErrors(TestCase):
    def test_explicit_unexpected_native_code_fails_once(self):
        error=conflict()
        error.winerror=123
        target=Path("supervisor.json")
        self.assertFalse(storage._brief_pulse_read_error(target,error))
        with patch.object(Path,"read_text",side_effect=error) as source, patch.object(storage.time,"sleep") as nap:
            self.assertEqual(storage.read(target),{})
            self.assertEqual(source.call_count,1)
            nap.assert_not_called()

    def test_scope_and_writes_unchanged(self):
        error=conflict()
        for name in ("supervisor.json","guardian.json","status.json"):
            p=Path(name)
            self.assertFalse(storage._brief_pulse_error(p,error))
            self.assertFalse(storage._brief_pulse_read_error(p,FileNotFoundError(errno.ENOENT,"missing")))
            self.assertFalse(storage._brief_pulse_read_error(p,PermissionError(errno.EPERM,"unrelated")))
            self.assertEqual(storage._brief_pulse_read_error(p,error),os.name=="nt")
            with patch.object(storage,"_write_once",side_effect=error)as attempt:
                with self.assertRaises(PermissionError):
                    storage.write(p,{"at":1})
                self.assertEqual(attempt.call_count,1)
        for name in ("signals.json","account-view.json","orders.json","market-warnings.json",
                     "progress.jsonl","guardian.lock","supervisor.lock","DISARM"):
            self.assertFalse(storage._brief_pulse_read_error(Path(name),error))
            with patch.object(Path,"read_text",side_effect=error)as source,patch.object(storage.time,"sleep")as nap:
                self.assertEqual(storage.read(Path(name)),{})
                self.assertEqual(source.call_count,1)
                nap.assert_not_called()

    def test_non_windows_refuses_unclassified_permission_error(self):
        target=Path("supervisor.json")
        with patch.object(storage.os,"name","posix"):
            self.assertFalse(storage._brief_pulse_read_error(target,conflict()))


@skipUnless(os.name=="nt","Windows file sharing")
class WindowsSnapshots(TestCase):
    def test_short_conflict_uses_only_new_bytes(self):
        for name in ("supervisor.json","guardian.json","status.json"):
            p=Path(name)
            with patch.object(Path,"read_text",side_effect=['{"at":1}',conflict(),conflict(),'{"at":9}'])as raw, \
                 patch.object(storage.time,"sleep")as nap:
                self.assertEqual(storage.read(p),{"at":1})
                self.assertEqual(storage.read(p),{"at":9})
                self.assertEqual(raw.call_count,4)
                self.assertEqual([c.args[0] for c in nap.call_args_list],[.01,.025])

    def test_real_windows_exclusive_read_during_publication(self):
        from ctypes import wintypes as w
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        create=kernel.CreateFileW
        create.argtypes=(w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE)
        create.restype=w.HANDLE
        close=kernel.CloseHandle
        close.argtypes=(w.HANDLE,)
        close.restype=w.BOOL
        with TemporaryDirectory()as td:
            p=Path(td)/"supervisor.json"
            storage.write(p,{"at":11})
            handle=create(str(p),0x80000000,0,None,3,0x80,None)
            if handle==w.HANDLE(-1).value:raise ctypes.WinError(ctypes.get_last_error())
            try:
                with self.assertRaises(PermissionError):
                    p.read_text(encoding="utf-8")
                def publish(delay):
                    nonlocal handle
                    self.assertEqual(delay,.01)
                    self.assertTrue(close(handle))
                    handle=None
                    storage.write(p,{"at":12})
                with patch.object(storage.time,"sleep",side_effect=publish)as nap:
                    self.assertEqual(storage.read(p),{"at":12})
                self.assertEqual(nap.call_count,1)
            finally:
                if handle is not None:close(handle)

    def test_persistent_denial_and_invalid_next_read_close(self):
        p=Path("supervisor.json")
        with patch.object(Path,"read_text",side_effect=conflict())as raw,patch.object(storage.time,"sleep")as nap:
            self.assertEqual(storage.read(p),{})
            self.assertEqual(raw.call_count,4)
            self.assertEqual([c.args[0] for c in nap.call_args_list],[.01,.025,.05])
        for invalid in (FileNotFoundError(),"", "{}", "[]", '{"at":'):
            with patch.object(Path,"read_text",side_effect=[conflict(),invalid,'{"at":14}'])as source, \
                 patch.object(storage.time,"sleep")as nap:
                self.assertEqual(storage.read(p),{})
                self.assertEqual(source.call_count,2)
                self.assertEqual(nap.call_count,1)

    def test_failed_read_never_reuses_a_previous_supervisor(self):
        with TemporaryDirectory()as base:
            root=Path(base)
            guard=root/"guardian.json"
            pulse=root/"supervisor.json"
            storage.write(guard,dict(state="running",at=100,pid=501,supervisor_pid=502,guardian_id="a"*32))
            valid=dict(state="running",at=100,pid=502,guardian_pid=501,guardian_id="a"*32,run_id="trial")
            storage.write(pulse,valid)
            read=Path.read_text
            with storage.exclusive(root/"guardian.lock"),storage.exclusive(root/"supervisor.lock"):
                self.assertEqual(monitor_identity(root,100),("a"*32,501,502,"trial"))
                for st,code in (([conflict()]*4,"supervisor_read"),
                        ([conflict(),json.dumps(valid|dict(at=30))],"supervisor_time"),
                        ([conflict(),json.dumps(valid|dict(pid=909))],"ownership"),
                        ([conflict(),json.dumps(valid|dict(state="stopped"))],"state")):
                    results=iter(st)
                    def access(path,*args,**kwargs):
                        if path!=pulse:return read(path,*args,**kwargs)
                        value=next(results)
                        if isinstance(value,Exception):raise value
                        return value
                    with patch.object(Path,"read_text",access),patch.object(storage.time,"sleep"):
                        with self.assertRaises(MonitorLost)as err:
                            monitor_identity(root,100)
                        self.assertEqual(err.exception.category,code)
