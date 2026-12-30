"""Real process lifecycle test, confined to a temporary paper account and mock data."""
from __future__ import annotations

import asyncio
import json
import multiprocessing as mp
import os
import tempfile
import time
import unittest
from pathlib import Path

from core.models import AGENTS
from core.portfolio import Portfolio
from core.voting_engine import VotingEngine
from core.workers import MAX_SILENCE, VoterPool, live_count
from data.mock import strong


class HeartbeatAccounting(unittest.TestCase):
    def test_only_distinct_current_voter_processes_are_healthy(self):
        now = 1_800_000_000
        workers = {name: {"pid": i, "state": "ready", "heartbeat": now}
                   for i, name in enumerate(AGENTS, 1)}
        workers["WHALE_TRACKER"]["state"] = "voting"
        self.assertEqual(live_count(workers, now), 12)
        workers["WHALE_TRACKER"]["pid"] = workers["RUG_GUARD"]["pid"]
        self.assertEqual(live_count(workers, now), 11)
        workers["SUPERVISOR"] = {"pid": 25, "state": "ready", "heartbeat": now}
        workers["MACRO_CHIEF"]["heartbeat"] -= MAX_SILENCE + 1
        workers["SNIPER_EXEC"]["state"] = "restarting"
        workers.pop("MIGRATION")
        self.assertEqual(live_count(workers, now), 8)
        self.assertEqual(live_count(workers, now + MAX_SILENCE + 1), 0)


class WorkerIntegration(unittest.IsolatedAsyncioTestCase):
    async def eventually(self, pool, check, label, seconds=15):
        """Wait for a condition, never assume the operating system schedules a child immediately."""
        deadline = time.monotonic() + seconds
        while True:
            rows = pool.snapshot()
            if check(rows):
                return rows
            if time.monotonic() >= deadline:
                self.fail(f"{label} did not occur in {seconds}s: {rows}")
            await asyncio.sleep(.05)

    def check_processes(self, pool):
        rows = pool.snapshot()
        self.assertEqual(set(rows), set(AGENTS))
        self.assertEqual(set(pool.voters), set(AGENTS))
        self.assertEqual(set(pool.members), set(AGENTS))
        pids = {}
        for name, row in rows.items():
            proc = pool.members[name].process
            self.assertTrue(proc.is_alive(), name)
            self.assertEqual(proc.pid, row["pid"], name)
            self.assertNotEqual(proc.pid, os.getpid())
            self.assertEqual(row["state"], "ready", name)
            self.assertGreater(row["heartbeat"], 0, name)
            pids[name] = proc.pid
        self.assertEqual(len(set(pids.values())), 12)
        return pids

    async def concurrent_ballots(self, engine, book):
        # Different mint, veto, and dissent patterns expose cross-wired replies.
        cases = {
            "STRONG": ({}, set(), (), True),
            "RUG": ({"contract_safe": False}, {"RUG_GUARD"}, ("RUG_GUARD",), False),
            "MINT": ({"mint_disabled": False}, {"RUG_GUARD", "DEV_WATCHER"},
                     ("RUG_GUARD",), False),
            "CRASH": ({"sol_change_pct": -15, "entry_quote_raw": 500_000,
                       "tokens_quote_raw": 500_000, "return_quote_raw": 497_500},
                      {"MACRO_CHIEF", "EXIT_MANAGER", "SNIPER_EXEC"}, ("MACRO_CHIEF",), False),
            "NO_QUOTE": ({"quote_full": False},
                         {"LIQUIDITY_WARDEN", "SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF"},
                         ("MACRO_CHIEF",), False),
            "NO_X": ({"x_mentions": None}, {"X_SENTIMENT"}, (), True),
            "NO_TG": ({"tg_mentions": None}, {"TG_SCANNER"}, (), True),
            "NO_MOVE": ({"migration_verified": None}, {"MIGRATION"}, (), True),
            "BAD_MOVE": ({"migration_verified": False}, {"MIGRATION", "MACRO_CHIEF"},
                         ("MACRO_CHIEF",), False),
            "NO_CHANNELS": ({"x_mentions": None, "tg_mentions": None},
                            {"X_SENTIMENT", "TG_SCANNER"}, (), True),
            "NO_HISTORY": ({"x_mentions": None, "tg_mentions": None, "dev_rugs": None},
                           {"X_SENTIMENT", "TG_SCANNER", "DEV_WATCHER"}, (), False),
            "TEN": ({"dev_rugs": None, "x_mentions": None},
                    {"DEV_WATCHER", "X_SENTIMENT"}, (), True),
            "NINE": ({"dev_rugs": None, "x_mentions": None, "whale_net_usd": 0},
                     {"DEV_WATCHER", "X_SENTIMENT", "WHALE_TRACKER"}, (), False),
        }
        now = time.time()
        tokens = [strong(now, symbol=symbol, mint=f"mock-{symbol}", **kwargs)
                  for symbol, (kwargs, _, _, _) in cases.items()]
        decisions = await asyncio.gather(*(engine.evaluate(c, book, now) for c in tokens))
        for c, (decision, plan) in zip(tokens, decisions, strict=True):
            with self.subTest(symbol=c.symbol):
                _, no, vetoes, approved = cases[c.symbol]
                self.assertEqual(decision.faults, ())
                self.assertEqual(decision.binding, (c, plan))
                self.assertEqual(tuple(v["agent"] for v in decision.votes), AGENTS)
                self.assertEqual({v["agent"] for v in decision.votes if v["vote"] == "NO"}, no)
                self.assertEqual(decision.yes, 12 - len(no))
                self.assertEqual(decision.vetoes, vetoes)
                self.assertIs(decision.approved, approved)
        return cases

    async def test_concurrent_voting_idle_heartbeat_and_single_worker_recovery(self):
        # Reuse one cohort so Windows only needs to spawn twelve workers once.
        with tempfile.TemporaryDirectory(prefix="paper-voters-") as temp:
            book = Portfolio(None, "mock").snapshot()
            async with VoterPool(Path(temp), "test-id") as pool:
                first = self.check_processes(pool)
                engine = VotingEngine(pool.voters, timeout=3)
                cases = await self.concurrent_ballots(engine, book)
                metrics = pool.snapshot()
                beats = {}
                for name, row in metrics.items():
                    self.assertEqual(row["ballots"], len(cases), name)
                    self.assertEqual(row["errors"], 0, name)
                    self.assertIn(row["last_symbol"], cases)
                    no = cases[row["last_symbol"]][1]
                    self.assertEqual(row["last_vote"], "NO" if name in no else "YES", name)
                    self.assertGreater(row["last_at"], 0, name)
                    self.assertEqual(row["last_pid"], first[name], name)
                    self.assertEqual(row["last_source"], "mock", name)
                    self.assertEqual(row["last_mint"], f"mock-{row['last_symbol']}", name)
                    beats[name] = row["heartbeat"]
                idle = await self.eventually(
                    pool, lambda rows: all(rows[name]["heartbeat"] > beats[name] for name in AGENTS),
                    "all twelve idle heartbeats",
                )
                self.assertEqual(self.check_processes(pool), first)
                for name, row in idle.items():
                    self.assertEqual(row["ballots"], len(cases), name)
                    self.assertEqual(row["restarts"], 0, name)

                # The handle belongs to this test's pool. Never look up or signal an external PID.
                tracker = pool.members["WHALE_TRACKER"].process
                self.assertEqual(tracker.pid, first["WHALE_TRACKER"])
                tracker.terminate()
                recovered = await self.eventually(
                    pool, lambda rows: rows["WHALE_TRACKER"]["state"] == "ready"
                    and rows["WHALE_TRACKER"]["restarts"] >= 1
                    and rows["WHALE_TRACKER"]["pid"] not in (None, first["WHALE_TRACKER"]),
                    "WHALE_TRACKER replacement",
                )
                second = self.check_processes(pool)
                self.assertEqual(recovered["WHALE_TRACKER"]["restarts"], 1)
                for name in set(AGENTS) - {"WHALE_TRACKER"}:
                    self.assertEqual(second[name], first[name], name)
                    self.assertEqual(recovered[name]["restarts"], 0, name)

                # Reusing the same engine exercises existing references across replacement.
                counts = {name: row["ballots"] for name, row in recovered.items()}
                now = time.time()
                after = strong(now, symbol="AFTER", whale_net_usd=0)
                decision, _ = await engine.evaluate(after, book, now)
                self.assertEqual(decision.faults, ())
                self.assertTrue(decision.approved)
                self.assertEqual(decision.yes, 11)
                for name, row in pool.snapshot().items():
                    self.assertEqual(row["last_symbol"], "AFTER", name)
                    self.assertEqual(row["last_vote"], "NO" if name == "WHALE_TRACKER" else "YES", name)
                    self.assertEqual(row["last_pid"], second[name], name)
                    self.assertEqual(row["ballots"], counts[name] + 1, name)

            self.assertTrue(all(row["state"] == "stopped" for row in pool.snapshot().values()))
            owned = set(first.values()) | set(second.values())
            self.assertTrue(owned.isdisjoint(child.pid for child in mp.active_children()))
            log = Path(temp) / "voter_events.jsonl"
            events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["pid"] for r in events if r["event"] == "lost"], [first["WHALE_TRACKER"]])
            self.assertEqual([r["pid"] for r in events if r["event"] == "spawn" and r["agent"] == "WHALE_TRACKER"],
                             [first["WHALE_TRACKER"], second["WHALE_TRACKER"]])
