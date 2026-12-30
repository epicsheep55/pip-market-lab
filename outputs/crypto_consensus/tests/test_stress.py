"""Seeded, offline portfolio tests. All persisted accounts are temporary."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from core.models import AGENTS, MAX_AGE, Candidate, Decision, Plan
from core.portfolio import Portfolio


START = 1_800_000_000


def cents(value):
    return int(Decimal(str(value)) * 100)


def attempt(book, now, mint, price, plan):
    """Exactly ten positive votes with both veto agents voting yes."""
    c = Candidate(mint, mint, price, now, source="mock", macro_at=now, audit_at=now,
                  liquidity_usd=70_000)
    no = {"X_SENTIMENT", "WHALE_TRACKER"}
    votes = tuple(dict(agent=a, vote="NO" if a in no else "YES",
                       confidence=80, reason="Seeded test") for a in AGENTS)
    decision = Decision(votes, 10, (), True, binding=(c, plan))
    return book.enter(c, plan, decision, now)[0]


class LedgerStress(unittest.TestCase):
    def test_seeded_crash_recovery_and_many_fills(self):
        # Rebuild cash and basis independently from fills, in integer cents.
        rng = Random(872421)
        cash, realized, basis = 1_000, 0, {}
        actions = Counter()
        frozen_cycles = 0
        with TemporaryDirectory() as d:
            path = Path(d) / "test-only.json"
            book = Portfolio(path, "mock")
            state = book.snapshot()
            for i in range(150):
                now = START + i * 3600
                if i % 15 == 3 or i == 25:
                    book = Portfolio(path, "mock")
                    restored = book.snapshot()
                    for k in ("cash", "realized", "equity", "halt_until", "history"):
                        self.assertEqual(restored[k], state[k])
                    self.assertEqual(set(restored["stale"]), set(basis))

                # Force one overnight freeze and recovery, then vary the path.
                incoming = f"T{i}"
                marks = {incoming: 10 ** rng.uniform(-12, 2)}
                for pos in state["positions"]:
                    if i == 1:
                        multiple = .04
                    elif i <= 25:
                        multiple = 1.65
                    else:
                        multiple = rng.choice((.41, .78, .94, 1.12, 1.30, 1.62, 2.15))
                    marks[pos["mint"]] = pos["entry"] * multiple
                if i == 0:
                    marks.update({"X": .031, "Y": 11.3})
                times = dict.fromkeys(marks, now)
                if i > 25 and basis and rng.random() < .1:
                    times[rng.choice(sorted(basis))] -= MAX_AGE + 1
                depths = {m: rng.choice((8_000, 25_000, 90_000)) for m in marks}
                book.mark(marks, now, now, times, depths)
                current = book.snapshot()
                if i == 1:
                    self.assertLess(current["equity"], 8.50)
                    self.assertEqual(current["halt_until"], now + 86_400)
                if i == 25:
                    self.assertEqual(current["halt_until"], 0)

                self.assertFalse(attempt(book, now, incoming, marks[incoming], Plan(1.01, .2, .003)))
                additions = {}
                for mint in (["X", "Y", incoming] if i == 0 else [incoming]):
                    size = 86 if i == 0 else rng.randint(50, 100)
                    # Explicit synthetic cost samples. These represent the
                    # 50,000-lamport fee ceiling at $50–$100 per SOL.
                    fee = rng.randint(25, 50) / 10_000
                    plan = Plan(size / 100, rng.randrange(101) / 100, fee)
                    bought = attempt(book, now, mint, marks[mint], plan)
                    if bought:
                        self.assertLessEqual(size * 10, cents(current["equity"]))
                        self.assertFalse(current["stale"])
                        self.assertEqual(current["halt_until"], 0)
                        self.assertFalse(attempt(book, now, mint, marks[mint], plan))
                        additions[mint] = size

                after = book.snapshot()
                fills = [row for row in after["history"] if row["at"] == now]
                if state["halt_until"] > now or current["halt_until"] > now:
                    frozen_cycles += 1
                    self.assertEqual(fills, [])
                    self.assertEqual(after["cash"], state["cash"])
                    self.assertEqual(after["realized"], state["realized"])
                for fill in fills:
                    mint, op = fill["mint"], fill["action"]
                    actions[op] += 1
                    amount = cents(fill["amount"])
                    if op == "BUY":
                        self.assertNotIn(mint, basis)
                        self.assertEqual(amount, additions.pop(mint))
                        self.assertTrue(50 <= amount <= 100)
                        cash -= amount
                        basis[mint] = amount
                    else:
                        self.assertIn(mint, basis)
                        self.assertGreaterEqual(times[mint], now - MAX_AGE)
                        if op in ("TP1", "TP2"):
                            removed = basis[mint] // 2
                            basis[mint] -= removed
                        else:
                            removed = basis.pop(mint)
                        cash += amount
                        realized += amount - removed
                        self.assertEqual(cents(fill["pnl"]), amount - removed)
                    self.assertGreaterEqual(cash, 0)
                    self.assertLessEqual(len(basis), 3)

                self.assertFalse(additions)
                positions = after["positions"]
                self.assertEqual(len(positions), len(basis))
                self.assertEqual({p["mint"]: cents(p["cost"]) for p in positions}, basis)
                self.assertEqual(cents(after["cash"]), cash)
                self.assertEqual(cents(after["realized"]), realized)
                self.assertEqual(cash + sum(basis.values()), 1_000 + realized)
                value = sum(cents(p["value"]) for p in positions)
                self.assertEqual(cents(after["equity"]), cash + value)
                self.assertEqual(cents(after["unrealized"]), value - sum(basis.values()))
                self.assertEqual(cents(after["equity_curve"][-1]["equity"]), cash + value)
                state = after

            self.assertGreaterEqual(frozen_cycles, 24)
            self.assertGreater(sum(actions.values()), 256)  # Prove ledger survives log rollover.
            self.assertEqual(len(state["history"]), 256)
            for op in ("BUY", "TP1", "TP2", "TRAILING_STOP", "HARD_STOP"):
                self.assertGreater(actions[op], 0)

    def test_expiry_during_a_vote_and_independent_holding_refresh(self):
        book = Portfolio(None, "mock")
        plan = Plan(.95, .1)
        book.mark({"A": 1, "B": 2}, START, START)
        self.assertTrue(attempt(book, START, "A", 1, plan))
        # At the next scan A is exactly at the age boundary and B is fresh.
        now = START + MAX_AGE
        book.mark({"A": 1, "B": 2}, now, now, {"A": START, "B": now})
        self.assertFalse(attempt(book, now + 1, "B", 2, plan))
        # A's independent watchdog update must preserve B's fresh quote.
        book.mark({"A": 1.02}, now + 2, now + 2, held_only=True)
        self.assertTrue(attempt(book, now + 2, "B", 2, plan))
        self.assertEqual(set(book.held()), {"A", "B"})

    def test_depth_collapse_does_not_realize_paper_gains_at_the_screen_price(self):
        book = Portfolio(None, "mock")
        book.mark({"A": 1}, START, START)
        self.assertTrue(attempt(book, START, "A", 1, Plan(.80, .5, .003)))
        book.mark({"A": 3}, START + 1, START + 1, depths={"A": .08})
        state = book.snapshot()
        self.assertFalse(state["positions"])
        self.assertEqual(state["history"][-1]["action"], "HARD_STOP")
        self.assertLessEqual(state["history"][-1]["amount"], .04)
        self.assertLessEqual(state["realized"], -.76)
