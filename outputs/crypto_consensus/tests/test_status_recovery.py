"""Isolated scanner faults, with in-memory votes and temporary Windows files only."""
import asyncio
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core import pipeline as pp, storage
from core.models import Batch
from data.mock import strong
from live.watch import WatchAccount


def denial(code=5):
    e = PermissionError(13, "simulated")
    e.winerror = code
    e.pip_pulse = "status.json"
    e.pip_atomic_replace = True
    return e


def idle():
    return dict(mode="live", phase="watching", paper=False, cycle=3, at=7654,
                portfolio=dict(connected=False, authorized=False, armed=False,
                               positions=[], pending=False),
                scans=[dict(approved=False, entered=False)])


class Recovery(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="pip-test-status-")
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.path = self.dir / "status.json"
        self.off = self.dir / "DISARM"
        self.off.touch()

    def test_no_extra_attempt_if_state_uncertain_or_approval_published(self):
        amendments = [dict(mode="paper"), dict(phase="stopped"), dict(phase="starting"),
                      dict(phase=None), dict(paper=0), dict(portfolio={}), dict(scans=None),
                      dict(scans=[{}]), dict(scans=[dict(entered=False,approved=True)]),
                      dict(scans=[dict(entered=True,approved=False)])]
        for k, v in (("connected", True), ("connected", 0), ("armed", True), ("pending", None),
                     ("positions", [1]), ("pending", True), ("authorized", True)):
            amendments.append(dict(portfolio={**idle()["portfolio"], k:v}))
        for change in amendments:
            with self.subTest(change=change):
                with patch.object(pp,"write",side_effect=denial())as w, patch.object(pp.time,"sleep")as nap:
                    with self.assertRaises(PermissionError):
                        pp._write_status(self.path, idle() | change)
                    self.assertEqual(w.call_count,1)
                    nap.assert_not_called()

    def test_extra_attempt_never_applies_to_another_file_or_invalid_os_error(self):
        for name in ("signals.json","supervisor.json","guardian.json","account-view.json","orders.json",
                     "market-warnings.json","decisions.jsonl"):
            with patch.object(pp,"write",side_effect=denial())as w:
                with self.assertRaises(PermissionError):
                    pp._write_status(self.dir/name,idle())
                self.assertEqual(w.call_count,1)
        failed=denial()
        failed.pip_atomic_replace=False
        for error in [denial(code)for code in (8,14,112,1450,1455)]+[OSError(),failed]:
            with patch.object(pp,"write",side_effect=error)as w:
                with self.assertRaises(OSError):
                    pp._write_status(self.path,idle())
                self.assertEqual(w.call_count,1)

    def test_ordinary_permission_failure_without_disarm_propagates(self):
        self.off.unlink()
        with patch.object(pp,"write",side_effect=denial())as w, patch.object(pp.time,"sleep")as nap:
            with self.assertRaises(PermissionError):
                pp._write_status(self.path,idle())
            self.assertEqual(w.call_count,1)
            nap.assert_not_called()

    @unittest.skipUnless(os.name=="nt","Windows status publication")
    def test_repeat_is_exact_and_only_one(self):
        for code in (5,32,33):
            with patch.object(pp,"write",side_effect=[denial(code),None])as w, patch.object(pp.time,"sleep")as nap:
                p=idle()
                pp._write_status(self.path,p)
                nap.assert_called_once_with(.1)
                self.assertEqual(w.call_count,2)
                self.assertEqual(w.call_args_list[0],w.call_args_list[1])
                self.assertEqual(p,idle())
            with patch.object(pp,"write",side_effect=denial(code))as w,patch.object(pp.time,"sleep"):
                with self.assertRaises(PermissionError):
                    pp._write_status(self.path,idle())
                self.assertEqual(w.call_count,2)

    @unittest.skipUnless(os.name=="nt","Windows status publication")
    def test_backoff_respects_stop_and_disarm_changes_and_deadlines(self):
        stop=self.dir/"STOP"
        for change in (lambda:stop.touch(),lambda:self.off.unlink()):
            with patch.object(pp,"write",side_effect=denial())as w,patch.object(pp.time,"sleep",side_effect=lambda s:change()):
                with self.assertRaises(PermissionError):
                    pp._write_status(self.path,idle())
                self.assertEqual(w.call_count,1)
            stop.unlink(missing_ok=True)
            self.off.touch()
        for stamps in ([1.,1.58],[1.,1.4,1.71]):
            with patch.object(pp,"write",side_effect=denial())as w,patch.object(pp,"_elapsed_clock",side_effect=stamps),patch.object(pp.time,"sleep"):
                with self.assertRaises(PermissionError):
                    pp._write_status(self.path,idle())
                self.assertEqual(w.call_count,1)

    @unittest.skipUnless(os.name=="nt","Windows status publication")
    def test_real_windows_read_handle_briefly_blocks_atomic_swap(self):
        storage.write(self.path,dict(at=1))
        before=self.path.open("rb")
        original=pp.write
        attempts=[]
        def publish(path,data):
            attempts.append(data["at"])
            if len(attempts)==2:
                self.assertEqual(json.loads(before.read()),{"at":1})
                before.close()
            original(path,data)
        try:
            with patch.object(pp,"write",side_effect=publish):
                pp._write_status(self.path,idle())
        finally:
            before.close()
        self.assertEqual(attempts,[7654,7654])
        self.assertEqual(storage.read(self.path),idle())
        self.assertEqual(list(self.dir.glob("status.json.*")),[])

    def test_only_a_watching_scanner_can_consume_a_single_reservation(self):
        base=idle() | dict(phase="scanning",reserved_cycle=4)
        self.assertEqual(pp._next_cycle_base(base,True),4)
        self.assertEqual(pp._next_cycle_base(base,False),3)
        for change in (dict(phase="watching"),dict(paper=True),dict(mode="test"),dict(reserved_cycle=6666),
                       dict(reserved_cycle=4.0),dict(reserved_cycle="4"),dict(reserved_cycle=None)):
            self.assertEqual(pp._next_cycle_base(base|change,True),3)

    def test_kill_after_journaling_does_not_repeat_previous_cycle(self):
        class PublicData:
            client=None
            async def scan(self,held,limit):
                return Batch(source="live",candidates=[
                    strong(time.time(),symbol="TEST",source="live",mint="offline-test")])
        async def offline_screen(client,candidates,*args):
            return candidates,{"Jupiter":"offline"}
        def simulate_crash(path,report):
            if path==self.path and report.get("phase")=="watching":
                raise OSError("staged status failure")
            storage.write(path,report)
        def cycle(r):
            with patch.object(pp,"screen",side_effect=offline_screen),patch.object(pp,"enabled",return_value=False):
                asyncio.run(r.live_cycle(PublicData()))
        def run(name):
            return pp.Pipeline(self.dir,WatchAccount(self.dir),30,name)
        p=run("A")
        with patch.object(pp,"write",side_effect=simulate_crash):
            with self.assertRaisesRegex(OSError,"staged status failure"):
                cycle(p)
        pending=storage.read(self.path)
        self.assertEqual((pending["cycle"],pending["reserved_cycle"],pending["phase"]),(0,1,"scanning"))
        self.assertTrue(p.log.exists())
        new=run("B")
        self.assertEqual(new.cycle,1)
        self.assertEqual(new.status["scans"],[])
        cycle(new)
        final=storage.read(self.path)
        self.assertNotIn("reserved_cycle",final)
        self.assertEqual((final["cycle"],final["phase"]),(2,"watching"))
        rows=[json.loads(b)for b in p.log.read_bytes().splitlines()]
        self.assertEqual([x["cycle"] for x in rows],[1,2])
        self.assertTrue(all(x["entered"]is False and x["approved"] is False for x in rows))
        self.assertEqual(run("C").cycle,2)
