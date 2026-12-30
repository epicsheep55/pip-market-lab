"""Agent 13 monitors the worker from a separate process. It has no trading authority."""
from __future__ import annotations

import asyncio
from contextlib import ExitStack, contextmanager, suppress
import math
import multiprocessing as mp
import os
import signal
import threading
import time
import uuid
from pathlib import Path

import httpx

from core.models import AGENTS, Batch
from core.opportunities import next_delay
from core.pipeline import Pipeline
from core.portfolio import Portfolio
from core.storage import Busy, append, exclusive, locked, read, write, write_text
from core.voting_engine import VotingEngine
from core.workers import VoterPool, ballot_count, live_count
from data.feeds import MarketFeeds

HEARTBEAT = 2.0
# Allows a full sequence of bounded evidence requests. Market freshness
# checks and trading eligibility have their own, shorter deadlines.
SCAN_TIMEOUT = 100.0
MAX_FAULT_CYCLES = 3
MARK_INTERVAL = 10.0
RECOVERY_LIMIT = 45.0
SNAPSHOT_GRACE = 8.0


def finish_owned(child, grace=0.0):
    """Only signal a multiprocessing child handle we hold. Never a PID from disk."""
    if child is None:
        return
    child.join(grace)
    if child.is_alive():
        child.terminate()
        child.join(3)
    if child.is_alive():
        child.kill()
        child.join(3)
    if child.is_alive():
        raise RuntimeError("Child process did not exit")
    child.close()


def _watch_parent(parent, done: threading.Event, state: Path):
    """Don't leave a stuck network scan holding worker.lock after a parent crash."""
    while not done.wait(.5):
        if not parent.is_alive():
            with suppress(OSError):
                (state / "DISARM").touch()
            # No signing or ledger ownership in a watch-only scanner. OS release
            # of worker.lock lets the next generation take over promptly. The
            # twelve voters each monitor this process through a private handle.
            os._exit(74)


async def serve(pipeline: Pipeline, feeds: MarketFeeds, stopped, interval: int, limit: int):
    """Discovery and exit checks share one event loop. Ledger commits never await."""
    async def pause(seconds):
        deadline = time.monotonic() + seconds
        while not stopped() and time.monotonic() < deadline:
            await asyncio.sleep(max(.01, min(.50, deadline - time.monotonic())))

    async def watch_positions():
        while not stopped():
            tick = time.monotonic()
            await pipeline.check_positions(feeds, stopped)
            await pause(max(.01, MARK_INTERVAL - (time.monotonic() - tick)))

    async def publish_workers():
        while not stopped():
            if pipeline.workers.task.done():
                raise RuntimeError("Voter health monitoring stopped")
            pipeline.publish_workers()
            await pause(1)

    async with asyncio.TaskGroup() as group:
        group.create_task(watch_positions(), name="held-prices")
        if pipeline.workers:
            group.create_task(publish_workers(), name="agent-reports")
        while not stopped():
            start = time.monotonic()
            try:
                await pipeline.live_cycle(feeds, stopped, limit)
            except (httpx.HTTPError, ConnectionError, TimeoutError) as exc:
                if not pipeline.watching:
                    raise
                # Network failures don't warrant replacing healthy Python
                # processes or reusing earlier ballots. No live mock fallback.
                pipeline.totals["errors"] += 1
                await pipeline.process(Batch(source="live", sources={
                    "Market": f"Feed unavailable ({type(exc).__name__})"}), stopped=stopped)
            if pipeline.status["fault_streak"] >= MAX_FAULT_CYCLES:
                raise RuntimeError("repeated specialist fault")
            delay = (next_delay(interval, time.monotonic() - start,
                                outage=bool(pipeline.status.get("feed_outages")),
                                approved=any(row.get("approved") for row in pipeline.status.get("scans", ())))
                     if getattr(pipeline, "watching", False) else interval)
            await pause(delay)


async def work(state: Path, run_id: str, interval: int, limit: int, watch=False):
    parent = mp.parent_process()

    def stopped():
        return (state / "STOP").exists() or (parent is not None and not parent.is_alive())

    with exclusive(state / "worker.lock"):
        if watch:
            from live.watch import WatchAccount
            portfolio = WatchAccount(state)
        elif not (state / "paper.json").exists() and (
                (state / "account.created").exists() or (state / "decisions.jsonl").exists()):
            raise FileNotFoundError("Missing saved paper ledger")
        else:
            portfolio = Portfolio(state / "paper.json")
            if not (state / "paper.json").exists():
                portfolio.mark({}, time.time(), None)
            (state / "account.created").touch()
        pipeline = Pipeline(state, portfolio, interval, run_id,
                            local_profiles=watch and state.resolve() ==
                            Path(__file__).resolve().parents[1] / "runtime" / "mainnet")
        pipeline.publish("starting")
        async with VoterPool(state, run_id, disarm_on_fault=watch) as pool:
            pipeline.workers = pool
            pipeline.engine = VotingEngine(pool.voters, timeout=4)
            pipeline.publish("starting")
            async with MarketFeeds() as feeds:
                await serve(pipeline, feeds, stopped, interval, limit)
        pipeline.publish("stopped")


def _io_codes(exc):
    """Bounded numeric diagnostics only. Never serialize messages, paths or URLs."""
    result, queue = [], [exc]
    for _ in range(32):
        if not queue or len(result) >= 8:
            break
        current = queue.pop()
        if isinstance(current, BaseExceptionGroup):
            queue.extend(reversed(current.exceptions[:8]))
        elif isinstance(current, OSError):
            item = {}
            for key in ("errno", "winerror"):
                code = getattr(current, key, None)
                if type(code) is int and 0 < code < 100000:
                    item[key] = code
            name = getattr(current, "pip_pulse", None)
            if type(name) is str and name in ("status.json", "guardian.json", "supervisor.json"):
                item["snapshot"] = name
            if item:
                result.append(item)
    return result


def worker(state: Path, run_id: str, interval: int, limit: int, watch=False):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    done = threading.Event()
    parent = mp.parent_process()
    if watch and parent is not None:
        threading.Thread(target=_watch_parent, args=(parent, done, state),
                         name="scanner-parent", daemon=True).start()
    try:
        asyncio.run(work(state, run_id, interval, limit, watch))
    except Exception as exc:
        # Never log full URLs, keys, untrusted exception text, or an account file.
        if watch:
            with suppress(OSError):
                (state / "DISARM").touch()
        error = {"at": time.time(), "run_id": run_id, "error": type(exc).__name__}
        if isinstance(exc, BaseExceptionGroup):
            error["causes"] = [type(cause).__name__ for cause in exc.exceptions[:8]]
        if codes := _io_codes(exc):
            error["io"] = codes
        with suppress(OSError):
            append(state / "worker_errors.jsonl", error)
        raise SystemExit(1) from None
    finally:
        done.set()


def inspect_status(status: dict, run_id: str, elapsed: float, now: float,
                   interval: int) -> tuple[str, bool]:
    """Return (message, restart). A missing data source isn't a dead voter."""
    if status.get("run_id") != run_id:
        return "Waiting for first heartbeat", elapsed > SCAN_TIMEOUT
    phase = status.get("phase")
    reference = "scan_started_at" if phase == "scanning" else "at" if phase == "watching" else "progress_at"
    last = status.get(reference, 0)
    if (phase not in ("scanning", "starting", "watching") or
            type(last) not in (int, float) or not math.isfinite(last)):
        return "Invalid worker heartbeat", True
    age = now - last
    allowance = SCAN_TIMEOUT if phase in ("scanning", "starting") else interval + 25
    if age > allowance or age < -10:
        return "Worker heartbeat expired", True
    if status.get("fault_streak", 0) >= MAX_FAULT_CYCLES:
        return "Repeated agent failures", True
    if "workers" in status:
        online = live_count(status["workers"], now)
        if online < len(AGENTS):
            return f"{online}/12 connected, recovering voters, entries blocked", False
    scans = status.get("scans", [])
    if not scans:
        if status.get("feed_outages") and status.get("paper") is False:
            return "No live candidates, waiting for fresh market data", False
        return "Waiting for first ballot", False
    active = set(AGENTS)
    for s in scans:
        votes = s.get("votes", ())
        names = {v.get("agent") for v in votes if isinstance(v, dict)}
        if len(votes) != 12 or names != set(AGENTS):
            return "Incomplete voter set", True
        for fault in s.get("faults", ()):
            active.discard(fault.split(":")[0])
    if status.get("feed_outages"):
        return f"{len(active)}/12 responsive, mock preview only", False
    if status.get("portfolio", {}).get("stale"):
        return f"{len(active)}/12 responsive, stale holdings", False
    if status.get("portfolio", {}).get("halt_until"):
        return f"{len(active)}/12 responsive, 24h halt", False
    if status.get("risk_outage"):
        return f"{len(active)}/12 responsive, risk data missing", False
    if "workers" in status and len(active) == len(AGENTS):
        voted = ballot_count(status["workers"], now)
        if voted < len(AGENTS):
            return f"12/12 connected, {voted}/12 current workers have voted", False
    return f"{len(active)}/12 responsive" + (" (degraded)" if len(active) < 12 else ""), False


def _render_snapshot(state, status, info, *, guarded):
    """This optional view never writes a heartbeat or controls the scanner."""
    try:
        from dashboard.report import report_html
        page = (report_html(status, info, read(state / "guardian.json"))
                if guarded else report_html(status, info))
        if guarded:
            # The renderer can lag the producer. Do not publish a view from
            # a prior owner, run or phase, or one that is already out of date.
            pulse = read(state / "supervisor.json")
            if (any(pulse.get(k) != info.get(k) for k in
                    ("pid", "guardian_pid", "guardian_id", "run_id", "state", "at"))
                    or not -2 <= time.time() - info["at"] <= 15
                    or (info["state"] != "stopped" and (state / "STOP").exists())):
                return
        write_text(state / "report.html", page)
    except Exception as exc:
        # A failed view must not end supervision or journal untrusted text.
        with suppress(OSError):
            append(state / "report_errors.jsonl", {"at": time.time(),
                                                   "error": type(exc).__name__})


class _ReportWriter:
    """One optional snapshot in flight, at most one newer one waiting."""
    def __init__(self, state):
        self.state = state
        self._wake = threading.Condition()
        self._pending = None
        self._closing = False
        self._thread = threading.Thread(target=self._serve, name="Pip / static report",
                                        daemon=True)

    def start(self):
        self._thread.start()

    def offer(self, status, info):
        # The supervisor passes a newly read snapshot and a fresh heartbeat
        # object each time. Neither is modified after this handoff.
        with self._wake:
            if not self._closing:
                self._pending = (status, info)
                self._wake.notify()

    def _serve(self):
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._pending is not None or self._closing)
                if self._pending is None:
                    return
                status, info = self._pending
                self._pending = None
            # No lock is held while importing, rendering, writing or logging.
            _render_snapshot(self.state, status, info, guarded=True)
            del status, info

    def close(self):
        with self._wake:
            self._closing = True
            self._wake.notify()
        # The parent still owns supervisor.lock. Bound the optional flush.
        self._thread.join(timeout=.25)
        with self._wake:
            self._pending = None


class Supervisor:
    """A bounded restart loop with a durable stop signal and local progress reports."""
    def __init__(self, state: Path, interval: int = 60, limit: int = 3, watch=False,
                 *, guardian_id: str = ""):
        self.state = Path(state)
        self.watch = watch
        self.guardian_id = guardian_id
        self.parent = mp.parent_process() if guardian_id else None
        self.stop_path = self.state / "STOP"
        self.interval, self.limit = interval, limit
        self.started = time.time()
        self.restarts = 0
        self.run_id = ""
        self.process = None
        self.last_record = None
        self.last_page = 0.0
        self.degraded_at = None
        self.last_snapshot = None
        self._pages = None

    @contextmanager
    def _reporting(self):
        if not self.guardian_id:
            yield
            return
        try:
            pages = _ReportWriter(self.state)
            pages.start()
        except (OSError, RuntimeError):
            # No synchronous fallback on the heartbeat thread. The local
            # dashboard and progress stream read their own fresh snapshots.
            pages = None
        self._pages = pages
        try:
            yield
        finally:
            self._pages = None
            if pages is not None:
                pages.close()

    def _stopped(self):
        return self.stop_path.exists() or bool(self.guardian_id and not (
            self.parent and self.parent.is_alive()))

    def _disarm(self):
        if self.watch:
            (self.state / "DISARM").touch()

    def _inspect(self, status, elapsed, now):
        # On Windows another reader can momentarily deny access. After the
        # first heartbeat, use time since the last readable snapshot instead
        # of process uptime. Never republish cached votes during this gap.
        if status.get("run_id") == self.run_id:
            if self.watch and self.process and status.get("pid") != self.process.pid:
                return "Scanner identity mismatch", True
            self.last_snapshot = elapsed
        elif self.last_snapshot is not None:
            silence = elapsed - self.last_snapshot
            if silence >= 2 * HEARTBEAT:
                self._disarm()
            return "Scanner status unavailable, entries blocked", silence > SNAPSHOT_GRACE
        return inspect_status(status, self.run_id, elapsed, now, self.interval)

    def _beat(self, phase, message, record=False, *, status=None):
        if status is None:
            status = read(self.state / "status.json")
        if not self.run_id or status.get("run_id") != self.run_id:
            status = {}
        p = status["portfolio"] if isinstance(status.get("portfolio"), dict) else {}
        workers = status["workers"] if isinstance(status.get("workers"), dict) else {}
        stamp = time.time()
        info = {
            "at": stamp, "started_at": self.started, "worker_pid": getattr(self.process, "pid", None),
            "pid": os.getpid(), "state": phase, "run_id": self.run_id,
            "restarts": self.restarts, "message": message, "cycle": status.get("cycle", 0),
            "equity": p.get("equity"), "positions": len(p.get("positions", [])),
            "halt_until": p.get("halt_until", 0), "totals": status.get("totals", {}),
            "online": live_count(workers, stamp) if phase == "running" else 0,
            "voted": ballot_count(workers, stamp) if phase == "running" else 0,
            "voter_restarts": sum(w["restarts"] for w in workers.values()
                                  if isinstance(w, dict) and type(w.get("restarts")) is int),
        }
        if self.guardian_id:
            info.update(guardian_pid=self.parent.pid, guardian_id=self.guardian_id)
        try:
            write(self.state / "supervisor.json", info)
        except OSError:
            if not self.guardian_id or phase != "running":
                raise
            # The independent guardian will replace this supervisor on a
            # sustained outage. A single write failure should spare voters.
            self._disarm()
            return
        key = (phase, info["cycle"], message, info["positions"], info["halt_until"],
               info["online"], info["voted"], info["voter_restarts"])
        changed = record or key != self.last_record
        if changed:
            with suppress(OSError):
                append(self.state / "progress.jsonl", info)
                self.last_record = key
        if changed or time.monotonic() - self.last_page >= 10:
            self.last_page = time.monotonic()
            if self.guardian_id:
                if self._pages is not None:
                    self._pages.offer(status, info)
            else:
                _render_snapshot(self.state, status, info, guarded=False)

    def _spawn(self):
        self.run_id = uuid.uuid4().hex
        self.degraded_at = None
        self.last_snapshot = None
        child = mp.get_context("spawn").Process(
            name="Pip / market scanner", target=worker,
            args=(self.state, self.run_id, self.interval, self.limit, *((True,) if self.watch else ())))
        child.start()
        self.process = child

    def _finish(self, grace=0.0):
        finish_owned(self.process, grace)
        self.process = None

    def run(self):
        with exclusive(self.state / "supervisor.lock"), ExitStack() as lifetime:
            if self.guardian_id:
                if not self.parent or not self.watch:
                    raise RuntimeError("Guarded supervisors require a watch-only parent")
                if self._stopped():
                    return
            else:
                if locked(self.state / "guardian.lock"):
                    raise Busy("A guardian already owns this scanner")
                self._disarm()
                self.stop_path.unlink(missing_ok=True)
            lifetime.enter_context(self._reporting())
            self._beat("starting", "Launching twelve agents", True)
            failures = 0
            end_reason = "Supervisor failed"
            try:
                while not self._stopped():
                    born = time.monotonic()
                    try:
                        self._spawn()
                        while not self._stopped():
                            elapsed = time.monotonic() - born
                            if not self.process.is_alive():
                                message = f"Worker ended (exit {self.process.exitcode})"
                                break
                            status = read(self.state / "status.json")
                            message, restart = self._inspect(status, elapsed, time.time())
                            if (status.get("run_id") == self.run_id and "workers" in status
                                    and live_count(status["workers"], time.time()) < len(AGENTS)):
                                self.degraded_at = self.degraded_at or time.monotonic()
                                self._disarm()
                                if time.monotonic() - self.degraded_at > RECOVERY_LIMIT:
                                    message, restart = "Specialist recovery timed out", True
                            else:
                                self.degraded_at = None
                            if restart:
                                break
                            self._beat("running", message, status=status)
                            self.process.join(HEARTBEAT)
                        if self._stopped():
                            break
                    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
                        message = "Worker could not run (" + type(exc).__name__ + ")"
                    self._disarm()
                    self._finish()
                    self.restarts += 1
                    failures = 1 if time.monotonic() - born > 300 else min(6, failures + 1)
                    wait = min(60, 2 ** failures)
                    note = f"{message}, retry in {wait}s"
                    self._beat("restarting", note, True)
                    until = time.monotonic() + wait
                    next_beat = time.monotonic() + HEARTBEAT
                    while not self._stopped() and time.monotonic() < until:
                        if time.monotonic() >= next_beat:
                            self._beat("restarting", note)
                            next_beat = time.monotonic() + HEARTBEAT
                        time.sleep(.25)
                end_reason = ("Stopped by request" if self.stop_path.exists()
                              else "Guardian unavailable, swaps disabled")
            except KeyboardInterrupt:
                end_reason = "Stopped by keyboard"
                self.stop_path.touch()
            finally:
                try:
                    self._disarm()
                    if not self.guardian_id:
                        self.stop_path.touch()
                finally:
                    self._finish(grace=5 if self.stop_path.exists() else 0)
                state = read(self.state / "status.json")
                if state and state.get("run_id") == self.run_id:
                    state.update(phase="stopped", progress_at=time.time())
                    write(self.state / "status.json", state)
                self._beat("stopped", end_reason, True)
