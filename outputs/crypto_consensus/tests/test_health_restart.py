"""Synthetic public status while the scanner or a voter restarts."""
import unittest
from unittest.mock import patch

from core import health as reader
from core.quote_monitor import summarize_quotes


NOW = 1_800_000_000
OK = "Two-way quote checked"
SKIP = "Quote skipped after a failed safety check"
FAIL = "exit quote timed out"


class Memory:
    def __init__(self, name=""):
        self.name = name

    def __truediv__(self, name):
        return Memory(name)

    def exists(self):
        return self.name == "DISARM"


class HealthRestart(unittest.TestCase):
    def setUp(self):
        self.guard = dict(pid=1, supervisor_pid=2, guardian_id="g", state="running", at=NOW-1)
        self.pulse = dict(pid=2, guardian_pid=1, guardian_id="g", worker_pid=3,
                          run_id="run", state="running", at=NOW-1)
        self.workers = {name: dict(pid=i, last_pid=i, started_at=NOW-200, state="ready",
                                   heartbeat=NOW-1, ballots=1, last_source="live",
                                   last_vote="NO", last_at=NOW-21)
                        for i, name in enumerate(reader.AGENTS, 100)}
        self.status = dict(pid=3, run_id="run", mode="live", paper=False, interval=30,
                           workers=self.workers, sources={}, risk_outage=False, fault_streak=0)
        records = {"status.json": self.status, "supervisor.json": self.pulse, "guardian.json": self.guard}
        self.enterContext(patch.object(reader, "read", lambda p: records[p.name]))
        self.publish(8, NOW-20, [OK], NOW-50)

    def publish(self, cycle, reviewed, labels, begin=None):
        rows = []
        for label in labels:
            row = dict(source="live", cycle=cycle, at=reviewed, quote_status=label, quote_coverage=label==OK)
            if label == OK:
                row.update(quote_at=begin, exit_quote_at=begin+2)
            rows.append(row)
        self.status.pop("reserved_cycle", None)
        self.status.update(phase="watching", cycle=cycle, at=reviewed+1, scans=rows,
                           feed_outages=int(not rows))
        self.status["quote_monitor"] = summarize_quotes(self.status)
        self.assertTrue(self.status["quote_monitor"])

    def report(self, now=NOW):
        return reader.health(Memory(), now=now)

    def test_first_return_precedes_the_first_published_review(self):
        worker = next(iter(self.workers.values()))
        for pid in (100, 500):
            with self.subTest(pid=pid):
                self.publish(8, NOW-20, [OK], NOW-50)
                for voter in self.workers.values():
                    voter["last_at"] = NOW-21
                worker.update(pid=100, last_pid=100, started_at=NOW-200)
                self.assertTrue(self.report()["healthy"])
                self.status.update(phase="scanning", reserved_cycle=9, scan_started_at=NOW-8)
                worker.update(pid=pid, started_at=NOW-10, last_pid=None,
                              last_vote=None, last_at=0, last_source="")
                first = self.report()
                self.assertEqual(first["workers_with_recent_ballots"], 11)
                self.assertFalse(first["healthy"])
                worker.update(last_pid=pid, last_vote="NO", last_at=NOW-4, last_source="live")
                pending = self.report()
                self.assertEqual(pending["workers_with_recent_ballots"], 12)
                self.assertTrue(pending["recent_market_batch"])
                self.assertTrue(pending["jupiter_recent_quotes"])
                self.assertFalse(pending["healthy"])
                for voter in self.workers.values():
                    voter["last_at"] = NOW-4
                self.publish(9, NOW-3, [OK], NOW-7)
                self.assertTrue(self.report()["healthy"])

    def test_changed_scanner_or_guardian_rejects_old_status(self):
        for record, field, value in ((self.pulse, "worker_pid", 4), (self.pulse, "run_id", "new"),
                                     (self.guard, "guardian_id", "replacement")):
            with self.subTest(field=field), patch.dict(record, {field:value}):
                out = self.report()
                self.assertFalse(out["connected"] or out["healthy"] or out["jupiter_recent_quotes"])

    def test_replacement_scanner_waits_for_its_own_publication(self):
        self.pulse.update(worker_pid=4, run_id="new")
        self.status.update(pid=4, run_id="new", phase="scanning", scans=[], sources={},
                           reserved_cycle=9, progress_at=NOW, workers={})
        self.status.pop("quote_monitor")
        for age in (19, 150):
            self.status["at"] = NOW-age
            out = self.report()
            self.assertEqual(out["jupiter_quote_state"], "pending")
            self.assertFalse(out["recent_market_batch"] or out["healthy"] or out["jupiter_recent_quotes"])
        self.publish(9, NOW-6, [])
        empty = self.report()
        self.assertEqual(empty["jupiter_quote_state"], "no_candidates")
        self.assertFalse(empty["recent_market_batch"] or empty["healthy"])
        for voter in self.workers.values():
            voter.update(started_at=NOW-9, last_at=NOW-4)
        self.status["workers"] = self.workers
        self.publish(10, NOW-3, [OK], NOW-7)
        self.assertTrue(self.report()["healthy"])

    def test_mixed_batch_expires_during_scan(self):
        self.publish(8, NOW-20, [FAIL, OK, SKIP], NOW-60)
        self.status.update(phase="scanning", reserved_cycle=9, progress_at=NOW-1)
        for offset, recent in ((-.125,True),(0,True),(.125,False)):
            with self.subTest(age=60+offset):
                out = self.report(NOW+offset)
                self.assertIs(out["jupiter_recent_quotes"], recent)
                self.assertEqual(out["jupiter_quote_state"], "recent" if recent else "expired")

    def test_failing_or_skipped_batch_cannot_inherit_recent_pair(self):
        for labels, state in (([FAIL, SKIP], "failed"), ([SKIP], "safety_skipped")):
            with self.subTest(state=state):
                self.publish(8, NOW-20, [OK], NOW-50)
                for voter in self.workers.values():
                    voter["last_at"] = NOW-21
                self.assertTrue(self.report(NOW-1)["jupiter_recent_quotes"])
                for voter in self.workers.values():
                    voter["last_at"] = NOW-1
                self.publish(9, NOW-1, labels)
                out = self.report()
                self.assertTrue(out["healthy"])
                self.assertFalse(out["jupiter_recent_quotes"])
                self.assertEqual(out["jupiter_quote_state"], state)

    def test_old_linked_snapshots_end_at_their_own_heartbeat_limits(self):
        for age in (8, 8.125, 10, 10.125):
            with self.subTest(age=age):
                self.guard["at"] = self.pulse["at"] = NOW-age
                for voter in self.workers.values():
                    voter["heartbeat"] = NOW-age
                out = self.report()
                self.assertIs(out["healthy"], age <= 8)
                self.assertIs(out["connected"], age <= 10)
                self.assertIs(out["jupiter_recent_quotes"], age <= 10)
