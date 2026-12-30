"""One long-lived, isolated Python process for each of the twelve voters.

The child computes only its own vote. Account writes, secrets, network requests,
and tallying belong to the coordinator. A heartbeat is written by the voter
itself, even while idle. The coordinator cannot fake liveness by polling a file.
"""
from __future__ import annotations

import asyncio
import math
import multiprocessing as mp
import os
import signal
import time
from pathlib import Path

from agents.common import Context
from agents.registry import VOTERS
from core.models import AGENTS
from core.storage import append
from core.voting_engine import valid

SPAWN = mp.get_context("spawn")
MAX_SILENCE = 8.0
STARTUP_LIMIT = 18.0
VOTE_TIMEOUT = 1.5
MONITOR_INTERVAL = .25
MAX_RESTARTS_PER_TICK = 3
RESUME_GRACE = 2.0


def healthy(row: dict, now: float) -> bool:
    return (isinstance(row, dict) and type(row.get("pid")) is int and row["pid"] > 0
            and row.get("state") in ("ready", "voting")
            and type(row.get("heartbeat")) in (float, int)
            and -5 <= now - row["heartbeat"] <= MAX_SILENCE)


def live_count(workers: dict, now: float) -> int:
    if not isinstance(workers, dict):
        return 0
    return len({workers[name]["pid"] for name in AGENTS if healthy(workers.get(name), now)})


def ballot_count(workers: dict, now: float) -> int:
    """How many currently connected, distinct processes have cast a real ballot?"""
    if not isinstance(workers, dict):
        return 0
    return len({row["pid"] for name in AGENTS if healthy(row := workers.get(name), now)
                and row.get("last_pid") == row["pid"] and row.get("last_vote") in ("YES", "NO")
                and type(row.get("ballots")) is int and row["ballots"] > 0})


def _voter(name, channel, pulse):
    """Only our own coordinator can use this private multiprocessing pipe."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    # Voters are pure rules. No provider credentials belong in their environment.
    for key in tuple(os.environ):
        if (key in {"X_BEARER_TOKEN", "SOLANA_RPC_URL", "CREATOR_RPC_URL", "X_DAILY_POST_LIMIT"} or
                key.startswith(("XAI_", "GMGN_", "JUP_", "JUPITER_", "BIRDEYE_", "TELEGRAM_", "WEIR_"))):
            os.environ.pop(key, None)
    parent = mp.parent_process()
    evaluate = VOTERS[name]

    async def loop():
        while parent is None or parent.is_alive():
            pulse.value = time.time()
            if not channel.poll(.8):
                continue
            job = channel.recv()
            if job is None:
                break
            serial, ctx = job
            if not isinstance(ctx, Context):
                break
            result = await evaluate(ctx)
            pulse.value = time.time()
            channel.send((serial, os.getpid(), result))

    try:
        asyncio.run(loop())
    except (EOFError, BrokenPipeError, OSError):
        pass
    except Exception:
        # Never expose untrusted feed data or credentials via a traceback.
        raise SystemExit(2) from None
    finally:
        pulse.value = 0
        channel.close()


class Member:
    def __init__(self, pool, name):
        self.pool, self.name = pool, name
        self.process = self.channel = self.pulse = None
        self.lock = asyncio.Lock()
        self.born = self.retry_at = self.seq = self.failures = 0
        self.silent_since = None
        self.busy = self.failed = False
        self.stats = {"restarts": 0, "ballots": 0, "errors": 0, "last_vote": None,
                      "last_at": 0, "last_symbol": "", "last_mint": "", "last_source": "",
                      "last_pid": None, "started_at": 0, "last_restart": 0}

    def start(self):
        parent, child = SPAWN.Pipe()
        pulse = SPAWN.RawValue("d", 0)
        proc = SPAWN.Process(name=f"Pip / {self.name}", target=_voter,
                             args=(self.name, child, pulse), daemon=True)
        try:
            proc.start()
        except BaseException:
            parent.close()
            raise
        finally:
            child.close()
        self.pulse, self.channel, self.process = pulse, parent, proc
        self.born = time.monotonic()
        # Keep cumulative counters, but an old process's last ballot does
        # not represent the replacement process's work.
        self.stats.update(started_at=time.time(), last_pid=None, last_vote=None,
                          last_at=0, last_symbol="", last_mint="", last_source="")
        self.silent_since = None
        self.failed = False
        self.pool.log(self.name, "spawn", proc.pid)

    def snapshot(self):
        proc = self.process
        beat = self.pulse.value if self.pulse is not None else 0
        if self.pool.closed:
            state = "stopped"
        elif self.failed or proc is None:
            state = "restarting"
        elif not proc.is_alive():
            state = "offline"
        elif not beat:
            state = "starting"
        elif not -5 <= time.time() - beat <= MAX_SILENCE:
            state = "offline"
        else:
            state = "voting" if self.busy else "ready"
        return {**self.stats, "state": state, "heartbeat": beat if math.isfinite(beat) else 0,
                "pid": proc.pid if proc else None}

    def retire(self):
        proc, self.process = self.process, None
        if self.channel:
            self.channel.close()
        self.channel, self.pulse = None, None
        if proc:
            if proc.is_alive():
                proc.terminate()
                proc.join(.35)
            if proc.is_alive():
                proc.kill()
                proc.join(.5)
            proc.join(0)
            proc.close()

    async def vote(self, ctx):
        async with self.lock:
            if not healthy(self.snapshot(), time.time()):
                self.stats["errors"] += 1
                self.pool.fault()
                raise RuntimeError("Voter unavailable")
            self.busy = True
            self.seq += 1
            conn = self.channel
            try:
                # Only one bounded, immutable context is in flight on this pipe.
                async with asyncio.timeout(VOTE_TIMEOUT):
                    conn.send((self.seq, ctx))
                    while not conn.poll():
                        await asyncio.sleep(.005)
                    serial, pid, result = conn.recv()
                if (self.process is None or serial != self.seq or pid != self.process.pid
                        or not valid(result, self.name)):
                    raise ValueError("Invalid or mismatched voter response")
                self.stats.update(ballots=self.stats["ballots"] + 1, last_vote=result["vote"],
                                  last_symbol=ctx.token.symbol, last_mint=ctx.token.mint,
                                  last_source=ctx.token.source, last_at=time.time(), last_pid=pid)
                return result
            except (Exception, asyncio.CancelledError):
                self.failed = True
                self.stats["errors"] += 1
                self.pool.fault()
                raise
            finally:
                self.busy = False

    def check(self, *, allow_start=True):
        """Maintain one process. Return True for a respawn attempt, even on failure."""
        if self.pool.closed or self.busy:
            return False
        now = time.monotonic()
        row = self.snapshot()
        if row["state"] == "ready":
            self.silent_since = None
            if now - self.born > 60:
                self.failures = 0
            return False
        if row["state"] == "starting" and now - self.born < STARTUP_LIMIT:
            return False
        if self.process:
            self.pool.fault()
            if row["state"] == "offline" and self.process.is_alive():
                # On resume the scanner may run before all its siblings. A stale
                # process cannot vote, but give it two pulse cycles to recover.
                if self.silent_since is None:
                    self.silent_since = now
                if now - self.silent_since < RESUME_GRACE:
                    return False
            self.pool.log(self.name, "lost", self.process.pid, state=row["state"],
                          exitcode=self.process.exitcode, heartbeat=row["heartbeat"])
            self.retire()
            self.failed = True
            self.failures = min(6, self.failures + 1)
            self.retry_at = now + min(30, .25 * 2 ** self.failures)
        elif allow_start and now >= self.retry_at:
            self.stats["restarts"] += 1
            self.stats["last_restart"] = time.time()
            try:
                self.start()
            except (OSError, RuntimeError) as exc:
                self.stats["errors"] += 1
                self.failures = min(6, self.failures + 1)
                self.retry_at = now + min(30, 2 ** self.failures)
                self.pool.log(self.name, "spawn_failed", None, error=type(exc).__name__)
            return True
        return False


class VoterPool:
    """Supervise voters separately, with bounded backoff and per-voter replies."""
    def __init__(self, state: Path, run_id: str, *, disarm_on_fault=False):
        self.state, self.run_id = state, run_id
        self.disarm_on_fault = disarm_on_fault
        self.closed = False
        self.members = {name: Member(self, name) for name in AGENTS}
        self.voters = {name: m.vote for name, m in self.members.items()}
        self.task = None

    def fault(self):
        if not self.closed and self.disarm_on_fault:
            (self.state / "DISARM").touch()

    def log(self, name, event, pid, **details):
        try:
            append(self.state / "voter_events.jsonl", {
                "at": time.time(), "run_id": self.run_id, "agent": name,
                "event": event, "pid": pid, **details})
        except OSError:
            # A locked diagnostic journal must not take down the rest of the pool.
            pass

    def snapshot(self):
        return {name: m.snapshot() for name, m in self.members.items()}

    def ready(self):
        return (self.task is not None and not self.task.done()
                and live_count(self.snapshot(), time.time()) == len(AGENTS))

    async def monitor(self):
        while not self.closed:
            attempts = 0
            for m in self.members.values():
                if m.check(allow_start=attempts < MAX_RESTARTS_PER_TICK):
                    attempts += 1
            await asyncio.sleep(MONITOR_INTERVAL)

    async def __aenter__(self):
        try:
            for m in self.members.values():
                m.start()
                await asyncio.sleep(0)
            self.task = asyncio.create_task(self.monitor(), name="voter-watchdog")
            async with asyncio.timeout(STARTUP_LIMIT):
                while not self.ready():
                    if self.task.done():
                        self.task.result()
                    await asyncio.sleep(.04)
            return self
        except BaseException:
            await self.close()
            raise

    async def close(self):
        self.closed = True
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        for m in self.members.values():
            if m.channel and not m.busy:
                try:
                    m.channel.send(None)
                except (OSError, EOFError):
                    pass
        deadline = time.monotonic() + 1.5
        while (time.monotonic() < deadline
               and any(m.process and m.process.is_alive() for m in self.members.values())):
            await asyncio.sleep(.025)
        for m in self.members.values():
            m.retire()

    async def __aexit__(self, *args):
        await self.close()
