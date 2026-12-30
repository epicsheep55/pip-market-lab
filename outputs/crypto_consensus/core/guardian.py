"""Host-local watchdog for the watch-only supervisor. No wallet or order API.

One explicit start is required per host session. Keep the dashboard alive while
recovering a supervisor, preserve STOP across every automatic retry and never
resume a signing session. The guardian is not a thirteenth vote.
"""
from __future__ import annotations

from contextlib import ExitStack, suppress
import multiprocessing as mp
import os
from pathlib import Path
import signal
import time
import uuid

from core.storage import Busy, append, exclusive, locked, read, write
from core.supervisor import Supervisor, finish_owned
from dashboard.server import serve_dashboard

PULSE = 1.0
SILENCE = 15.0
MAX_GAP = 10.0
HEALTHY_RUN = 300.0
MAX_BACKOFF = 60.0


def _supervise(state: Path, interval: int, limit: int, guardian_id: str):
    """Only the top-level foreground owner handles Ctrl+C."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        Supervisor(state, interval, limit, watch=True, guardian_id=guardian_id).run()
    except Exception as exc:
        # Exception messages can contain remote URLs and provider secrets.
        with suppress(OSError):
            append(state / "supervisor_errors.jsonl", {
                "at": time.time(), "guardian_id": guardian_id, "error": type(exc).__name__})
        raise SystemExit(1) from None


def current_pulse(info: dict, guardian_pid: int, supervisor_pid: int,
                  guardian_id: str, now: float) -> bool:
    """Require an advancing pulse from this very child, even if a PID is reused."""
    stamp = info.get("at")
    return (info.get("state") in ("starting", "running", "restarting")
            and info.get("pid") == supervisor_pid and info.get("guardian_pid") == guardian_pid
            and bool(guardian_id) and info.get("guardian_id") == guardian_id
            and type(stamp) in (float, int) and now - SILENCE <= stamp <= now + 2)


class Guardian:
    """Single owner of the local dashboard and one supervisor process handle."""

    def __init__(self, state: Path, interval: int = 60, limit: int = 3, *, watch_spot=False):
        self.state = Path(state)
        self.watch_spot = watch_spot
        self.interval, self.limit = interval, limit
        self.stop_path = self.state / "STOP"
        self.disarm_path = self.state / "DISARM"
        self.started = time.time()
        self.restarts = 0
        self.process = None
        self.guardian_id = ""
        self.last_event = None

    def _beat(self, phase: str, message: str):
        try:
            pid = getattr(self.process, "pid", None)
        except ValueError:
            pid = None  # A closed process handle cannot provide a PID.
        info = {"at": time.time(), "started_at": self.started, "state": phase,
                "pid": os.getpid(), "supervisor_pid": pid, "guardian_id": self.guardian_id,
                "restarts": self.restarts, "message": message}
        try:
            write(self.state / "guardian.json", info)
        except OSError:
            # A temporarily locked snapshot must not end monitoring. Withhold
            # signing and let the next pulse retry the atomic replacement.
            with suppress(OSError):
                self.disarm_path.touch()
            if phase not in ("restarting", "stopped"):
                return  # Still try to journal a failed recovery or shutdown.
        key = (phase, message, pid, self.restarts)
        if key != self.last_event:
            with suppress(OSError):
                append(self.state / "guardian_events.jsonl", info)
                self.last_event = key

    def _spawn(self):
        self.guardian_id = uuid.uuid4().hex
        child = mp.get_context("spawn").Process(
            name="Pip / supervisor", target=_supervise,
            args=(self.state, self.interval, self.limit, self.guardian_id))
        child.start()
        self.process = child

    def _monitor(self):
        last_seen = previous_tick = time.monotonic()
        previous_wall = time.time()
        last_stamp = None
        while not self.stop_path.exists():
            tick, now = time.monotonic(), time.time()
            if tick - previous_tick > MAX_GAP or not -2 <= now - previous_wall <= MAX_GAP:
                return "Host paused or clock changed"
            previous_tick, previous_wall = tick, now
            if not self.process.is_alive():
                return f"Supervisor ended (exit {self.process.exitcode})"
            pulse = read(self.state / "supervisor.json")
            if (current_pulse(pulse, os.getpid(), self.process.pid, self.guardian_id, now)
                    and (last_stamp is None or pulse["at"] > last_stamp)):
                last_stamp, last_seen = pulse["at"], tick
            if tick - last_seen > SILENCE:
                return "Supervisor heartbeat expired"
            self._beat("running", "Supervising market scanner" if last_stamp is not None
                       else "Waiting for supervisor heartbeat")
            self.process.join(PULSE)
        return "Stopped by request"

    def _recover(self, failures: int, reason: str):
        # Revoke authorization before another generation could publish ballots.
        # The signer also rejects stale or mismatched heartbeat generations.
        with suppress(OSError):
            self.disarm_path.touch()
        self._beat("restarting", f"{reason}, swaps disabled")
        while self.process is not None:
            if self.stop_path.exists():
                return
            try:
                finish_owned(self.process)
            except (OSError, ValueError, RuntimeError) as exc:
                # Keep the same handle and lock. A failed join or termination
                # never authorizes a replacement, even if heartbeat files vanish.
                self._beat("restarting", f"Supervisor cleanup failed ({type(exc).__name__}), swaps disabled")
                time.sleep(PULSE)
            else:
                self.process = None
        self.restarts += 1
        wait = min(MAX_BACKOFF, 2 ** (failures - 1))
        note = f"{reason}, retry in {wait:g}s with swaps disabled"
        until = time.monotonic() + wait
        while not self.stop_path.exists():
            self._beat("restarting", note)
            remaining = until - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(PULSE, remaining))

    def _loop(self):
        failures = 0
        while not self.stop_path.exists():
            born = time.monotonic()
            try:
                self.disarm_path.touch()
                if locked(self.state / "worker.lock") or locked(self.state / "supervisor.lock"):
                    # A prior scanner still owns the state. Never take it over
                    # or signal a process based on data in a status file.
                    reason = "Waiting for prior scanner to release state"
                else:
                    self._spawn()
                    reason = self._monitor()
            except (OSError, ValueError, TypeError, RuntimeError) as exc:
                reason = f"Supervisor unavailable ({type(exc).__name__})"
            if self.stop_path.exists():
                break
            failures = 1 if time.monotonic() - born >= HEALTHY_RUN else min(7, failures + 1)
            self._recover(failures, reason)

    def run(self, *, preserve_stop=False):
        """A detached launch clears stale STOP in its caller *before* spawning."""
        with exclusive(self.state / "guardian.lock"):
            if locked(self.state / "supervisor.lock") or locked(self.state / "worker.lock"):
                raise Busy("A scanner is already running")
            self.disarm_path.touch()
            if not preserve_stop:
                self.stop_path.unlink(missing_ok=True)
            if self.stop_path.exists():
                self._beat("stopped", "Stopped before launch")
                return
            self._beat("starting", "Starting watch-only supervisor")
            reason = "Guardian failed"
            try:
                with ExitStack() as resources:
                    # The dashboard is optional. Keep it across scanner crashes.
                    with suppress(OSError):
                        dashboard = (serve_dashboard(self.state, watch_spot=True) if self.watch_spot
                                     else serve_dashboard(self.state))
                        resources.enter_context(dashboard)
                    self._loop()
                reason = "Stopped by request"
            except KeyboardInterrupt:
                reason = "Stopped by keyboard"
                self.stop_path.touch()
            except Exception as exc:
                reason = f"Guardian failed ({type(exc).__name__})"
                raise
            finally:
                with suppress(OSError):
                    self.disarm_path.touch()
                try:
                    finish_owned(self.process, grace=8 if self.stop_path.exists() else 0)
                    self.process = None
                except Exception as exc:
                    reason += f", supervisor cleanup failed ({type(exc).__name__})"
                    with suppress(OSError):
                        self.stop_path.touch()
                    raise
                finally:
                    self._beat("stopped", reason)
