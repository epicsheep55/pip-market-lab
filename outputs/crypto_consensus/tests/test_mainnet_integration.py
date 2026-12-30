"""Cross-process tests using inert transaction and receipt fixtures, offline only."""
from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core.models import Batch
from core.pipeline import Pipeline
from core.storage import exclusive, read, write
from core.voting_engine import VotingEngine
from core.workers import VoterPool
from data.mock import strong
from live.admission import Blocked
from live.session import Session
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, MintInfo
from live.watch import WatchAccount
from tests.test_exchange import build as spl_build
from tests.test_preflight import FakeRPC, JUP, OWNER, USDC, START, END, RENT, FEE, SOL_USD, holding
from tests.test_routes import address

PRICE = START * 1_000 / END  # 6-decimal USDC to 9-decimal SPL token.


class InertTransaction:
    """Exclusively for these tests. Cannot construct or sign a Solana transaction."""
    def __init__(self, *args):
        self.signatures = ("offline-integration-test",)

    def __bytes__(self):
        return b"deliberately not a transaction"

    def sanitize(self):
        pass

    def verify_and_hash_message(self):
        pass


class CoordinatedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.state, self.local = self.repo / "scanner", self.repo / "wallet"
        self.state.mkdir()
        self.local.mkdir()
        self.enterContext(exclusive(self.state / "execution.lock"))
        self.enterContext(exclusive(self.state / "active.lock"))
        self.rates = self.enterContext(patch("live.session.reference_prices",
                                             AsyncMock(return_value=(SOL_USD, 1.))))
        self.enterContext(patch("live.session.print"))
        self.enterContext(patch("live.orders.VersionedTransaction", InertTransaction))
        self.broadcast = self.enterContext(patch("live.orders._broadcast", AsyncMock()))
        self.writer = WatchAccount(self.state)
        self.broker = FakeRPC()
        self.broker.client = None
        self.broker.receipt = AsyncMock(return_value=None)
        self.broker.mint_info = AsyncMock(return_value=MintInfo(TOKEN_PROGRAM, 9, 10**15))
        self.funds = self.broker.balances
        self.broker.balances = AsyncMock(return_value=self.funds)
        self.last = PRICE
        self.pair = address(10)

        async def prices(mints, *, entry=False):
            self.assertIs(type(entry), bool)
            if entry:
                self.assertEqual(len(mints), 1)
            return Batch(source="live", marks={m: self.last for m in mints},
                         pairs={m: self.pair for m in mints},
                         depths={m: 40_000 for m in mints}, quote_times={m: time.time() for m in mints})

        self.signer = SimpleNamespace(pubkey=lambda: OWNER)
        self.feeds = SimpleNamespace(reprice=prices)
        self.session = Session(self.state, self.local, self.signer, self.broker, self.feeds)
        self.session.enabled_at = time.time()
        self.run_id = "integration-fixture"
        # Decode both directions using the real Jupiter parser over offline payloads.
        reverse = spl_build(sell=True, qty=self.broker.route.minimum, out=START * 98 // 100)
        self.requests = self.enterContext(patch("live.exchange._get",
                                                AsyncMock(side_effect=[spl_build(), reverse])))

    def pulse(self):
        write(self.state / "supervisor.json", {"run_id": self.run_id, "at": time.time(), "state": "running"})

    async def test_twelve_voters_to_finalized_receipt_and_hard_stop(self):
        asyncio.get_running_loop().slow_callback_duration = 1
        async with VoterPool(self.state, self.run_id) as voters:
            await self.session.observe()
            self.session.publish("Test", available=True)
            self.assertTrue(self.writer.snapshot()["armed"])
            self.assertEqual(self.writer.snapshot()["equity"], 10)
            pipe = Pipeline(self.state, self.writer, run_id=self.run_id,
                            engine=VotingEngine(voters.voters, timeout=4))
            pipe.workers = voters
            token = strong(time.time(), source="live", mint=JUP, symbol="TEST", pair=address(10),
                           liquidity_usd=40_000, price=PRICE,
                           closes=tuple(x*PRICE for x in (.94, .96, .97, .99)),
                           x_mentions=None, dev_rugs=None)
            await pipe.process(Batch(candidates=[token], source="live",
                               sources={"BTC": "Kraken", "SOL": "Coinbase"}))
            self.pulse()
            row = pipe.status["scans"][0]
            self.assertEqual(row["yes"], 10)
            self.assertEqual(row["amount"], .50)
            self.assertTrue(row["approved"])
            self.assertFalse(row["entered"])
            self.assertEqual(len({m["last_pid"] for m in voters.snapshot().values()}), 12)
            self.assertFalse(self.writer.snapshot()["history"])
            await self.session.tick()
            self.assertEqual(self.requests.await_count, 2)
            self.broadcast.assert_awaited_once()
            self.assertTrue(self.session.journal.pending)
            self.assertEqual(self.session.journal.pending["intent"]["raw"], START)
            self.assertEqual(START, 500_000)
            self.assertEqual(self.session.journal.pending["intent"]["audited_pool"], address(10))
            self.assertTrue(self.writer.snapshot()["authorized"])
            self.assertFalse(self.writer.snapshot()["armed"])
            self.assertEqual(self.writer.snapshot()["history"], [])

            # Recreate the session on the same temporary ledger and replay an
            # ambiguous result. No additional broadcast may occur.
            reopened = Session(self.state, self.local, self.signer, self.broker, self.feeds)
            reopened.enabled_at = time.time()
            await reopened.tick()
            self.broadcast.assert_awaited_once()
            self.assertFalse(reopened.book.held())
            self.broker.receipt.return_value = dict(
                success=True, slot=153, fee=FEE, lamports_delta=-(FEE + RENT),
                deltas={USDC: -START, JUP: END}, decimals={USDC: 6, JUP: 9})
            self.funds.update(slot=160, usdc=self.funds["usdc"] - START,
                              lamports=self.funds["lamports"] - FEE - RENT,
                              tokens={JUP: holding(JUP, END)})
            await reopened.tick()
            self.assertEqual(reopened.book.held(), [JUP])
            self.assertEqual(reopened.book.exits(time.time()), [])
            self.assertAlmostEqual(reopened.book.snapshot()["equity"],
                                   10 - (RENT + FEE) * SOL_USD / 1_000_000_000)
            self.assertEqual(len(self.writer.snapshot()["history"]), 1)
            self.assertEqual(self.writer.snapshot()["history"][0]["action"], "BUY")
            self.assertIsNone(reopened.journal.pending)
            self.broadcast.assert_awaited_once()
            pipe.publish_workers()
            self.assertEqual(read(self.state / "status.json")["totals"]["entries"], 1)

            self.last = PRICE * .8
            await reopened.observe()
            exit_order = await reopened.next_order(time.time())
            self.assertEqual(exit_order.action, "HARD_STOP")
            self.assertEqual(exit_order.raw, END)
            await reopened.recheck(exit_order)
            (self.state / "DISARM").touch()
            with self.assertRaises(Blocked):
                await reopened.recheck(exit_order)
            self.assertFalse(self.writer.snapshot()["authorized"])
            self.assertFalse((self.state / "paper.json").exists())

    async def test_unanimous_vote_cannot_bypass_rent_or_reserve_checks(self):
        """One mock entry has excessive rent. Another cannot fit even the minimum."""
        asyncio.get_running_loop().slow_callback_duration = 1
        # The simulated bank returns a higher account rent on this transaction.
        # Its account deltas match exactly, so only the economic guard can stop it.
        high_rent = 2_039_280
        self.broker.results["getMinimumBalanceForRentExemption"] = high_rent
        self.broker.after[0]["lamports"] -= high_rent - RENT
        self.broker.after[2]["lamports"] = high_rent
        async with VoterPool(self.state, self.run_id) as workers:
            pipe = Pipeline(self.state, self.writer, run_id=self.run_id,
                            engine=VotingEngine(workers.voters, timeout=4))
            pipe.workers = workers
            for sol, message in [(SOL_USD, "15% hard stop"), (100, "minimum ticket")]:
                with self.subTest(sol=sol):
                    self.rates.return_value = (sol, 1.)
                    await self.session.observe()
                    self.session.publish("Test", available=True)
                    token = strong(time.time(), source="live", mint=JUP, symbol="TEST",
                                   pair=address(10), liquidity_usd=40_000, price=PRICE,
                                   closes=tuple(x*PRICE for x in (.94, .96, .97, .99)))
                    # The SOL mark changes the approved ticket. Provide the same
                    # size on both legs of this simulated route before testing rent.
                    from agents.trade import make_plan
                    from data.mock import fictional_quote
                    token = fictional_quote(token, make_plan(token, self.writer.voting_snapshot()).amount)
                    await pipe.process(Batch(candidates=[token], source="live",
                                       sources={"BTC": "Kraken", "SOL": "Coinbase"}))
                    self.pulse()
                    self.assertEqual(pipe.status["scans"][0]["yes"], 12)
                    with self.assertRaisesRegex(Blocked, message):
                        await self.session.tick()
                    self.assertIsNone(self.session.journal.pending)
                    self.assertEqual(self.session.book.held(), [])
                    self.broadcast.assert_not_awaited()
            self.assertEqual(self.requests.await_count, 2)

    async def test_restricted_token_2022_consensus_into_ledger_and_exit(self):
        """Verify the handoff through all 12 workers, the router, preflight and the lot."""
        from tests.test_token2022 import MINT, POOL, RENT22, PumpRpc, build, newer_setup

        asyncio.get_running_loop().slow_callback_duration = 1
        broker = PumpRpc()
        broker.client = None
        broker.receipt = AsyncMock(return_value=None)
        funds = broker.balances
        broker.balances = AsyncMock(return_value=funds)
        self.last, self.pair = START / END, POOL
        reverse = build(sell=True, qty=broker.route.minimum, out=START * 98 // 100)
        self.requests.side_effect = [build(), reverse]
        session = Session(self.state, self.local, self.signer, broker, self.feeds)
        session.enabled_at = time.time()
        async with VoterPool(self.state, self.run_id) as workers:
            await session.observe()
            session.publish("Test", available=True)
            self.assertEqual(self.writer.snapshot()["equity"], 10)
            pipe = Pipeline(self.state, self.writer, run_id=self.run_id,
                            engine=VotingEngine(workers.voters, timeout=4))
            pipe.workers = workers
            token = strong(time.time(), source="live", mint=MINT, pair=POOL, symbol="TEST",
                           liquidity_usd=40_000, price=self.last, token_program=TOKEN_2022,
                           mint_check="verified · restricted routes",
                           closes=tuple(x*self.last for x in (.94, .96, .97, .99)),
                           x_mentions=None, dev_rugs=None)
            await pipe.process(Batch(candidates=[token], source="live",
                               sources={"BTC": "Kraken", "SOL": "Coinbase"}))
            self.pulse()
            self.assertEqual(pipe.status["scans"][0]["yes"], 10)
            self.assertEqual(len({m["last_pid"] for m in workers.snapshot().values()}), 12)
            await session.tick()
            self.assertEqual(self.requests.await_count, 2)
            self.broadcast.assert_awaited_once()
            pending = session.journal.pending
            self.assertEqual(pending["token_program"], TOKEN_2022)
            self.assertEqual(pending["intent"]["token_program"], TOKEN_2022)
            self.assertEqual(pending["intent"]["audited_pool"], POOL)
            self.assertEqual(pending["rent"], RENT22)
            broker.receipt.return_value = dict(
                success=True, slot=153, fee=FEE, lamports_delta=-(FEE + RENT22),
                deltas={USDC: -START, MINT: END}, decimals={USDC: 6, MINT: 6},
                programs={MINT: TOKEN_2022}, blockTime=int(time.time()))
            funds.update(slot=160, usdc=funds["usdc"] - START,
                         lamports=funds["lamports"] - FEE - RENT22,
                         tokens={MINT: dict(raw=END, decimals=6, account=newer_setup(),
                                           program=TOKEN_2022)})
            await session.tick()
            self.assertIsNone(session.journal.pending)
            self.assertEqual(session.book.snapshot()["positions"][0]["program"], TOKEN_2022)
            self.assertEqual(session.book.exits(time.time()), [])
            self.last *= .8
            await session.observe()
            close = await session.next_order(time.time())
            self.assertEqual((close.action, close.raw, close.token_program), ("HARD_STOP", END, TOKEN_2022))
            await session.recheck(close)
            self.broadcast.assert_awaited_once()

    async def test_watch_only_does_not_assign_money_or_emit_demo_candidates(self):
        pipe = Pipeline(self.state, self.writer, run_id=self.run_id)
        await pipe.process(Batch(source="live"))
        self.assertEqual(pipe.status["scans"], [])
        self.assertEqual(pipe.status["totals"]["previews"], 0)
        self.assertIsNone(pipe.status["portfolio"]["cash"])
        self.assertIsNone(pipe.status["portfolio"]["equity"])
        await pipe.process(Batch(source="live", candidates=[strong(time.time(), source="live")]))
        row = pipe.status["scans"][0]
        self.assertEqual(row["yes"], 9)
        self.assertFalse(row["entered"] or row["approved"])
        self.assertEqual(pipe.status["portfolio"]["history"], [])
        self.broadcast.assert_not_called()
