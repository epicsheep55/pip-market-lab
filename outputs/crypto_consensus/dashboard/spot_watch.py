"""One public spot reader per running dashboard, independent of wallet and launch scans.

Only explicit application startup can begin work. HTTP clients merely read the
last completed in-memory snapshot and cannot schedule downloads or choose a URL.
"""
from __future__ import annotations

import json
import os
import re
import stat
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from core.spot_research import CYCLE, EXPIRY, MARK_DEADLINE, Cue, Research, TRACK_ONLY, finite
from data.spot_public import PublicError, PublicSpot
from data.spot_teams import TEAM_IDS, team_for


def _json(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def _notice(state, retry=0, **counts):
    return _json(dict(state=state, retry=retry, research=True, trading=False, teams=[], **counts))


def _pending(doc):
    for team in doc["teams"]:
        marks = team["marks"]
        if marks and marks["pending"]:
            for event in marks["recent"]:
                if event["state"] == "waiting":
                    yield marks, event


def _current(raw, now):
    """Age flags and pending observations without refreshing the public source."""
    doc = json.loads(raw)
    expired = 0
    for team in doc["teams"]:
        good = []
        for row in team["rows"]:
            if now <= row["valid_until"]:
                good.append(row)
            else:
                expired += 1
                row.update(passed=False, expired=True)
        team.update(lead=good[0]["symbol"] if good else None,
                    flagged=sum(r["passed"] for r in good))
    for marks, event in _pending(doc):
        if now > event["at"] + MARK_DEADLINE:
            event["state"] = "missing"
            marks["pending"] -= 1
            marks["missed"] += 1
    doc.update(expired=expired, flagged=sum(t["flagged"] for t in doc["teams"]))
    return _json(doc)


class ObservationLog:
    """Persist only bounded, public marks in a dedicated directory.

    Never restore a portfolio, a current decision, the reading window or the
    live quote. Missing follow-ups remain missing after a long interruption.
    """
    def __init__(self, directory: Path):
        self.directory = directory
        self.dest = directory / "signals-v1.json"
        self.last = None
        self.usable = True

    def _checked(self):
        if (self.directory.resolve() != self.directory or self.dest.resolve() != self.dest
                or self.directory.is_symlink() or self.dest.is_symlink()):
            raise ValueError("Not a local log")
        if self.dest.exists():
            info = self.dest.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_size > 384 * 1024
                    or getattr(info, "st_file_attributes", 0) & 0x400):
                raise ValueError("Unexpected log")
        return self.dest

    def load(self, research, now):
        try:
            p = self._checked()
            if not p.exists():
                return
            raw = p.read_bytes()
            values = json.loads(raw)
            if (not isinstance(values, dict) or values.get("schema") != 1
                    or set(values) != {"schema", "teams"} or not isinstance(values["teams"], dict)
                    or not set(values["teams"]) <= set(TEAM_IDS) - TRACK_ONLY):
                raise ValueError("Unexpected observations")
            checked = {}
            for team, saved in values["teams"].items():
                if not isinstance(saved, list) or len(saved) > 73:
                    raise ValueError("Unexpected history length")
                current = []
                previous = None
                for item in saved:
                    cue = Cue(**item)
                    if (not finite(cue.at) or not cue.valid(cue.at + min(MARK_DEADLINE, max(0, now - cue.at)))
                            or cue.at > now or team_for(cue.symbol[:-4]) != team
                            or previous is not None and cue.at - previous < 1200):
                        raise ValueError("Invalid observation")
                    if cue.valid(now):
                        current.append(cue)
                    previous = cue.at
                checked[team] = current
            for k, items in checked.items():
                research.teams[k].cues = items
            self.last = raw
        except (OSError, ValueError, RuntimeError, OverflowError, RecursionError, TypeError):
            self.usable = False

    def persist(self, research):
        if not self.usable:
            return False
        temp = None
        try:
            output = {k: [asdict(c) for c in t.cues] for k, t in research.teams.items()
                      if t.cues and k not in TRACK_ONLY}
            raw = _json(dict(schema=1, teams=output))
            p = self._checked()
            # Do not overwrite another writer or a file supplied during runtime.
            if ((p.exists() and (self.last is None or p.read_bytes() != self.last))
                    or (not p.exists() and self.last is not None)):
                raise ValueError("Observation file changed")
            if self.last == raw or self.last is None and not output:
                return True
            self.directory.mkdir(exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.directory, prefix="watch-", delete=False) as f:
                temp = Path(f.name)
                f.write(raw)
            os.replace(temp, self._checked())
            self.last = raw
            return True
        except (OSError, ValueError, RuntimeError):
            self.usable = False
            return False
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass


class SpotWatch:
    def __init__(self, directory=None, *, source=None, clock=time.time):
        self.source = source if source is not None else PublicSpot()
        self.engine = Research()
        self._log = ObservationLog(directory) if directory is not None else None
        self._clock = clock
        self._stopped = threading.Event()
        self._thread = None
        self._snapshot = (_notice("starting"), 0, 0, 0)
        self._next = 0
        self._faults = 0

    def body(self):
        # One atomic object replacement, no locks shared with network traffic.
        raw, at, until, first_expiry = self._snapshot
        now = self._clock()
        if self._stopped.is_set():
            return _notice("offline")
        if at and not 0 <= now - at <= EXPIRY:
            return _notice("stale", until)
        if at and now > first_expiry:
            return _current(raw, now)
        return raw

    def cycle(self, executor=None):
        start = self._clock()
        if start < self._next or self._stopped.is_set():
            return
        try:
            spots = self.source.read(start)
            now = self._clock()
            if self._stopped.is_set():
                return
            doc = self.engine.review(spots, now, executor)
            if self._stopped.is_set():
                return
            stored = self._log.persist(self.engine) if self._log else False
            due = max(now + CYCLE, self.source.retry_at)
            doc.update(state="ready", retry=due, saved=stored, faults_since_start=self._faults,
                       stale_pairs=self.source.stale_count)
            raw = _json(doc)
            if len(raw) > 6 * 1024 * 1024:
                raise ValueError("Unexpected payload size")
            first_expiry = min(r["valid_until"] for t in doc["teams"] for r in t["rows"])
            for _, event in _pending(doc):
                first_expiry = min(first_expiry, event["at"] + MARK_DEADLINE)
            self._snapshot = (raw, now, due, first_expiry)
            self._next = due
        except PublicError as e:
            self._faults += 1
            self._next = max(self._clock() + CYCLE, e.retry_at)
            match = re.fullmatch(r"Public spot feed returned HTTP ([1-5][0-9]{2})", str(e))
            note = _notice("cooling", self._next, http=int(match[1]) if match else None,
                           faults_since_start=self._faults, last_success=self.engine.last,
                           stale_pairs=self.source.stale_count)
            self._snapshot = (note, 0, self._next, 0)
        except Exception:
            self._faults += 1
            self._next = max(self._clock() + 180, self.source.retry_at)
            self._snapshot = (_notice("retrying", self._next, faults_since_start=self._faults,
                                      last_success=self.engine.last), 0, self._next, 0)

    def _run(self):
        if self._log:
            self._log.load(self.engine, self._clock())
        while not self._stopped.is_set():
            try:
                # No network calls from evaluators. Limit parallel work on the host.
                with ThreadPoolExecutor(max_workers=4, thread_name_prefix="Market desk") as pool:
                    while not self._stopped.is_set():
                        self.cycle(pool)
                        delay = max(1., min(300., self._next - self._clock()))
                        if self._stopped.wait(delay):
                            return
            except Exception:
                self._faults += 1
                self._next = self._clock() + 180
                self._snapshot = (_notice("retrying", self._next), 0, self._next, 0)
                self._stopped.wait(180)

    def start(self):
        if self._thread is not None or self._stopped.is_set():
            raise RuntimeError("Already started")
        self._thread = threading.Thread(target=self._run, name="Public spot monitor", daemon=True)
        self._thread.start()

    def close(self):
        self._stopped.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=.15)
