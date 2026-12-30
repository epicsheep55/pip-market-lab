"""Offline balance-profile regression. All balances, pulses, replies and fills are fixtures.

No child processes, private keys, live state or external I/O. The twelve voting
rules run in-process. Only synthetic test data ever enters the temporary ledger.
"""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core.limits import BALANCE, FIXED, limits_for
from core.models import AGENTS, Batch
from core.pipeline import Pipeline
from core.storage import exclusive, locked, read, write
from data.mock import strong
from live.admission import Blocked, Intent, MonitorLost, check_debit, monitor_identity
from live.preflight import PreflightError
from live.rpc import ata
from live.session import Session, _balance_terms
from live.tokens import TOKEN_PROGRAM, WSOL, MintInfo
from live.watch import WatchAccount
from tests.test_exchange import build
from tests.test_mainnet_integration import InertTransaction
from tests.test_preflight import (END, FEE, JUP, OWNER, RENT, SOL, SOL_USD, SYSTEM,
                                  USDC, FakeRPC, account, holding, token)
from tests.test_routes import address, validate

CASH = 7_403_400
BUY = 400_000
SELL = 320_000
POOL = address(10)
PRICE = BUY * 1_000 / END
RUN = "offline-profile"
RENT_METHOD = "getMinimumBalanceForRentExemption"
RENT_ARGS = [165, {"commitment": "confirmed"}]
# Floor the remaining USDC room after 50,000 lamports and two 754,475-lamport accounts.
STRONG_BUY = 706_993


class _FixturePulses:
    """Only heartbeat inputs are synthetic. VotingEngine uses all twelve real evaluators."""

    @staticmethod
    def ready():
        return True

    @staticmethod
    def snapshot():
        return {name: {"pid": n, "state": "ready", "heartbeat": time.time()}
                for n, name in enumerate(AGENTS, 900_000)}


class BalanceIntegration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state, self.local = base / "scanner", base / "account"
        self.state.mkdir()
        self.local.mkdir()
        for lock in ("guardian.lock", "supervisor.lock", "worker.lock", "execution.lock", "active.lock"):
            self.enterContext(exclusive(self.state / lock))
            self.assertTrue(locked(self.state / lock))
        self._pulse()
        self.enterContext(patch("httpx.AsyncClient.send", AsyncMock(side_effect=AssertionError("offline only"))))
        self.enterContext(patch("live.session.reference_prices", AsyncMock(return_value=(SOL_USD, 1.0))))
        self.enterContext(patch("live.session.print"))
        self.send = self.enterContext(patch("live.orders._broadcast", AsyncMock()))
        self.quotes = self.enterContext(patch("live.exchange._get", AsyncMock()))
        self.writer = WatchAccount(self.state)
        self.wallet = SimpleNamespace(pubkey=lambda: OWNER)
        self.funds = dict(slot=101, lamports=SOL, usdc=CASH, tokens={})
        self.price = PRICE

        def prices(mints, *, entry=False):
            self.assertIs(type(entry), bool)
            if entry:
                self.assertEqual(len(mints), 1)
            return Batch(source="live", quote_times={m: time.time() for m in mints},
                         marks={m: self.price for m in mints}, pairs={m: POOL for m in mints},
                         depths={m: 40_000 for m in mints})

        def inert(*args):
            item = InertTransaction(*args)
            item.signatures = (f"offline-balance-{self.send.await_count}",)
            return item

        self.construct = self.enterContext(patch("live.orders.VersionedTransaction", side_effect=inert))
        self.feeds = SimpleNamespace(reprice=AsyncMock(side_effect=prices))
        self.broker = self._bank()
        self.session = self._restart()
        self.session.monitor = monitor_identity(self.state)
        self.assertIsNotNone(self.session.monitor)

    def _pulse(self, run=RUN):
        heartbeat = dict(at=time.time(), state="running", guardian_id="ab" * 16)
        write(self.state / "guardian.json", heartbeat | dict(pid=401, supervisor_pid=402))
        write(self.state / "supervisor.json",
              heartbeat | dict(pid=402, guardian_pid=401, worker_pid=os.getpid(), run_id=run, online=12))

    def _bank(self, sell=False, *, buy=BUY, bridge=False):
        rpc = FakeRPC(sell=sell, intermediate=bridge)
        rpc.client = None
        rpc.receipt = AsyncMock(return_value=None)
        rpc.balances = AsyncMock(return_value=self.funds)
        rpc.mint_info = AsyncMock(return_value=MintInfo(TOKEN_PROGRAM, 9, 10**15))
        cash, sol = self.funds["usdc"], self.funds["lamports"]
        if sell:
            rpc.initial[:3] = [account(SYSTEM, sol), token(JUP, END), token(USDC, cash)]
            rpc.after[:3] = [account(SYSTEM, sol - FEE), token(JUP, 0), token(USDC, cash + SELL)]
            for key in ("getMultipleAccounts", "getLatestBlockhash", "getFeeForMessage", "simulateTransaction"):
                rpc.results[key]["context"]["slot"] += 60
        else:
            rpc.initial[1] = token(USDC, cash)
            rpc.after[1] = token(USDC, cash - buy)
            if bridge:
                # The two Raydium hops in build() have different writable pool
                # accounts than FakeRPC's default mixed-exchange fixture.
                rpc.route = validate(build(buy, END, bridge=True, shared=False), amount=buy)
                writable = {str(a.pubkey) for a in rpc.route.swap.accounts if a.is_writable}
                wallet = {OWNER, ata(OWNER, USDC), ata(OWNER, JUP), ata(OWNER, WSOL)}
                rpc.initial[5:] = [account(address(95), RENT) for _ in writable - wallet]
        return rpc

    def _restart(self):
        return Session(self.state, self.local, self.wallet, self.broker, self.feeds)

    async def _fund(self):
        book = self.session.book
        self.assertFalse(book.snapshot()["funded"])
        preview = await self.session.observe(preview_initial=True, funding_mode=BALANCE)
        self.assertFalse(book.snapshot()["funded"])
        expected = self.funds["usdc"], self.funds["lamports"]
        await self.session.observe(funding_mode=BALANCE, expected=expected, reviewed=_balance_terms(preview))
        # From this point on, the private ledger must carry the choice itself.
        self.session.enabled_at = time.time()
        view = await self.session.observe()
        self.assertTrue(view["funded"])
        self.assertEqual(view["risk_mode"], BALANCE)
        self.assertEqual(view["halt_until"], 0)
        self.session.publish("Fixture", available=True)
        public = self.writer.snapshot()
        self.assertTrue(public["armed"])
        self.assertEqual(public["halt_policy"], "no_pause")
        self.assertEqual(public["capital_exact"], view["capital_exact"])
        self.assertEqual(limits_for(public), limits_for(view))
        return view

    async def _scan(self, amount=BUY, reverse=392_000, *, adverse=None, bridge=False,
                    liquidity=40_000, target=None):
        self.price = amount * 1_000 / END
        forward = build(qty=amount, out=END, bridge=bridge, shared=not bridge)
        returning = build(qty=int(forward["otherAmountThreshold"]), out=reverse, sell=True,
                          bridge=bridge, shared=not bridge)
        self.quotes.side_effect = [forward, returning]
        pipe = Pipeline(self.state, self.writer, run_id=RUN)
        pipe.workers = _FixturePulses()
        # The scanner needs both legs at the approved target. Only the wallet's
        # later rent check may shrink the separate, executable route.
        ticket = (amount if target is None else target) / 1_000_000
        candidate = strong(time.time(), source="live", ticket=ticket, mint=JUP, symbol="TEST", pair=POOL,
                           liquidity_usd=liquidity, price=self.price, token_program=TOKEN_PROGRAM,
                           mint_check="verified", closes=tuple(x * self.price for x in (.94, .96, .97, .99)),
                           **(adverse or dict(x_mentions=None, dev_rugs=None)))
        await pipe.process(Batch(candidates=[candidate], source="live",
                                 sources={"BTC": "Kraken", "SOL": "Coinbase"}))
        self._pulse()
        row, = pipe.status["scans"]
        self.assertEqual([v["agent"] for v in row["votes"]], list(AGENTS))
        if not adverse:
            self.assertEqual(row["yes"], 10)
            self.assertEqual({v["agent"] for v in row["votes"] if v["vote"] == "NO"},
                             {"DEV_WATCHER", "X_SENTIMENT"})
            self.assertTrue(row["approved"])
        self.assertFalse(row["entered"])
        self.assertEqual(row["amount"], ticket)
        return row

    def _rent_queries(self):
        return [args for method, args in self.broker.calls if method == RENT_METHOD]

    async def _strong_setup(self, *, bridge=True):
        await self._fund()
        self.broker = self.session.rpc = self._bank(buy=STRONG_BUY, bridge=bridge)
        await self._scan(STRONG_BUY, 693_000, bridge=bridge, liquidity=120_000, target=800_000)
        self.assertEqual(self._rent_queries(), [])

    def _never_submitted(self):
        self.construct.assert_not_called()
        self.send.assert_not_awaited()
        self.assertIsNone(self.session.journal.pending)

    async def _measured_buy(self, *, bridge):
        await self._strong_setup(bridge=bridge)
        await self.session.tick()
        # The first RPC call measures the maximum. Preflight independently
        # prices only the real account creations. Rechecks must use the cache.
        self.assertEqual(self.broker.calls[0], (RENT_METHOD, RENT_ARGS))
        self.assertEqual(self.broker.calls[1][0], "getMultipleAccounts")
        self.assertEqual(self._rent_queries(), [RENT_ARGS, RENT_ARGS])
        pending = self.session.journal.pending
        self.assertEqual(pending["intent"]["raw"], STRONG_BUY)
        self.assertEqual(pending["rent"], (2 if bridge else 1) * RENT)
        self.assertEqual(pending["fee"], FEE)
        self.assertEqual(self.quotes.await_count, 2)
        self.assertEqual(self.quotes.await_args_list[0].args[2]["amount"], str(STRONG_BUY))
        self.assertEqual(self.quotes.await_args_list[1].args[2]["amount"], str(pending["minimum"]))
        maximum = Decimal("0.80") - Decimal("0.00155895") * Decimal("59.66")
        self.assertEqual(STRONG_BUY, int(maximum * 1_000_000))
        self.construct.assert_called_once()
        self.send.assert_awaited_once()

    async def test_strong_buy_measures_then_creates_two_accounts_through_wsol(self):
        await self._measured_buy(bridge=True)
        self.assertEqual(self.broker.initial[2:4], [None, None])
        self.assertEqual(self.broker.after[2:4], [token(JUP, END), token(WSOL, 0)])
        self.broker.receipt.return_value = dict(
            success=True, slot=153, fee=FEE, lamports_delta=-(FEE + 2 * RENT),
            deltas={USDC: -STRONG_BUY, JUP: END, WSOL: 0}, decimals={USDC: 6, JUP: 9, WSOL: 9})
        self.funds.update(slot=160, usdc=CASH - STRONG_BUY, lamports=SOL - FEE - 2 * RENT,
                          tokens={JUP: holding(JUP, END), WSOL: holding(WSOL, 0)})
        await self.session.tick()
        self.assertIsNone(self.session.journal.pending)
        self.assertEqual(self.session.book.held(), [JUP])
        self.assertEqual(self.session.book.exits(time.time()), [])
        equity = self.session.book.snapshot()["equity"]
        self.assertAlmostEqual(equity, 8 - (FEE + 2 * RENT) * SOL_USD / 10**9)
        self.send.assert_awaited_once()

    async def test_single_account_route_keeps_smaller_rent_and_never_increases_order(self):
        await self._measured_buy(bridge=False)

    async def test_lower_measured_cost_never_raises_the_approved_seven_and_a_half_percent(self):
        await self._fund()
        self.broker = self.session.rpc = self._bank(buy=600_000)
        await self._scan(600_000, 588_000, liquidity=75_000)
        await self.session.tick()
        self.assertEqual(self._rent_queries(), [RENT_ARGS, RENT_ARGS])
        self.assertEqual(self.quotes.await_args_list[0].args[2]["amount"], "600000")
        self.assertEqual(self.session.journal.pending["intent"]["raw"], 600_000)
        self.send.assert_awaited_once()

    async def test_same_sixty_cent_target_with_two_accounts_cannot_waive_the_stop(self):
        # The $0.60 ticket still fits the all-in cap. Paying for two accounts
        # leaves too little to clear the stop under the conservative exit mark.
        await self._fund()
        self.broker = self.session.rpc = self._bank(buy=600_000, bridge=True)
        await self._scan(600_000, 588_000, liquidity=75_000, bridge=True)
        with self.assertRaisesRegex(Blocked, "15% hard stop"):
            await self.session.tick()
        self.assertEqual(self._rent_queries(), [RENT_ARGS, RENT_ARGS])
        self.assertEqual(self.quotes.await_count, 2)
        self._never_submitted()

    async def test_expired_measurement_after_preflight_cannot_be_repriced_at_signing(self):
        await self._strong_setup()
        original = self.broker.call
        # Only move the session clock. The separate quote and simulation
        # fixtures remain fresh so only the cached cost can cause this block.
        with patch("live.session.time", wraps=time) as clock:
            async def advance_on_simulation(method, params):
                result = await original(method, params)
                if method == "simulateTransaction":
                    clock.time.return_value = time.time() + 31
                return result

            self.broker.call = advance_on_simulation
            with self.assertRaisesRegex(Blocked, "expired token account cost"):
                await self.session.tick()
        self.assertEqual(self._rent_queries(), [RENT_ARGS, RENT_ARGS])
        self._never_submitted()

    async def test_malformed_account_cost_cancels_before_jupiter(self):
        await self._strong_setup()
        self.broker.results[RENT_METHOD] = True  # bool must never be treated as one lamport.
        with self.assertRaisesRegex(Blocked, "Invalid token account cost"):
            await self.session.tick()
        self.assertEqual(self.broker.calls, [(RENT_METHOD, RENT_ARGS)])
        self.quotes.assert_not_awaited()
        self._never_submitted()

    async def test_manual_stop_during_cost_quote_prevents_continuation(self):
        await self._strong_setup()
        original = self.broker.call

        async def stop_on_cost(method, params):
            result = await original(method, params)
            if method == RENT_METHOD:
                (self.state / "DISARM").touch()
            return result

        self.broker.call = stop_on_cost
        with self.assertRaisesRegex(Blocked, "Stopped by local control"):
            await self.session.tick()
        self.assertEqual(self.broker.calls, [(RENT_METHOD, RENT_ARGS)])
        self.quotes.assert_not_awaited()
        self._never_submitted()

    async def test_preflight_one_lamport_above_reservation_cannot_spend_fee_headroom(self):
        await self._strong_setup(bridge=False)
        new_rent = 2 * RENT + 1
        # A single new account now costs one more lamport than the earlier
        # two-account reserve. The simulation is coherent and still under $0.80.
        self.broker.after[0] = account(SYSTEM, SOL - FEE - new_rent)
        self.broker.after[2]["lamports"] = new_rent
        original = self.broker.call

        async def changed_cost(method, params):
            result = await original(method, params)
            if method == RENT_METHOD and len(self._rent_queries()) == 2:
                return new_rent
            return result

        self.broker.call = changed_cost
        with self.assertRaisesRegex(Blocked, "Account cost exceeded the verified estimate"):
            await self.session.tick()
        self.assertEqual(self._rent_queries(), [RENT_ARGS, RENT_ARGS])
        self.assertIn("simulateTransaction", [key for key, _ in self.broker.calls])
        self._never_submitted()

    async def test_extra_lamport_in_simulation_fails_independent_balance_check(self):
        await self._strong_setup()
        self.broker.after[0]["lamports"] -= 1
        with self.assertRaisesRegex(PreflightError, "Unexpected SOL movement"):
            await self.session.tick()
        self.assertEqual(self._rent_queries(), [RENT_ARGS, RENT_ARGS])
        self._never_submitted()

    async def test_eight_dollars_approval_restart_receipts_and_individual_hard_stop(self):
        view = await self._fund()
        self.assertEqual((view["capital"], Decimal(view["capital_exact"]), view["equity"]), (8, 8, 8))
        limits = limits_for(view)
        self.assertEqual((limits.floor, limits.min_entry, limits.max_entry),
                         (0, Decimal(".40"), Decimal(".80")))
        await self._scan()
        await self.session.tick()
        pending = self.session.journal.pending
        self.assertEqual(pending["intent"]["raw"], BUY)
        self.assertEqual(pending["intent"]["audited_pool"], POOL)
        self.assertEqual(pending["prior_usdc"], CASH)
        self.assertEqual(self.quotes.await_count, 2)
        self.assertEqual(self._rent_queries(), [RENT_ARGS])  # Preflight only at minimum size.
        self.assertEqual(self.broker.calls[0][0], "getMultipleAccounts")
        self.assertEqual(self.quotes.await_args_list[1].args[2]["amount"], str(pending["minimum"]))
        self.send.assert_awaited_once()
        self.assertFalse(self.writer.snapshot()["armed"])
        self.assertFalse(self.session.book.held())

        # Restart with an unresolved order. A stored risk profile grants no signing authority.
        resumed = self._restart()
        self.assertEqual(limits_for(resumed.book.snapshot()), limits)
        self.assertIsNone(resumed.enabled_at)
        with self.assertRaises(Blocked):
            await resumed.tick()
        resumed.monitor = monitor_identity(self.state)
        resumed.enabled_at = time.time()
        await resumed.tick()
        self.send.assert_awaited_once()
        self.assertTrue(resumed.journal.pending)
        self.broker.receipt.return_value = dict(
            success=True, slot=153, fee=FEE, lamports_delta=-(FEE + RENT),
            deltas={USDC: -BUY, JUP: END}, decimals={USDC: 6, JUP: 9})
        self.funds.update(slot=160, usdc=CASH - BUY, lamports=SOL - FEE - RENT,
                          tokens={JUP: holding(JUP, END)})
        await resumed.tick()
        self.assertIsNone(resumed.journal.pending)
        self.assertEqual(resumed.book.held(), [JUP])
        self.assertEqual(resumed.book.exits(time.time()), [])
        self.assertAlmostEqual(resumed.book.snapshot()["equity"], 8 - (FEE + RENT) * SOL_USD / 10**9)
        self.send.assert_awaited_once()

        self.price = SELL * 1_000 / END
        await resumed.observe()
        stop = await resumed.next_order(time.time())
        self.assertEqual((stop.action, stop.raw), ("HARD_STOP", END))
        await resumed.recheck(stop)
        self.assertEqual(resumed.book.snapshot()["halt_until"], 0)
        self.broker = resumed.rpc = self._bank(sell=True)
        self.quotes.side_effect = [build(qty=END, out=SELL, sell=True)]
        await resumed.tick()
        self.assertEqual(resumed.journal.pending["intent"]["action"], "HARD_STOP")
        self.assertFalse(resumed.journal.pending["halted_stop"])
        self.broker.receipt.return_value = dict(
            success=True, slot=213, fee=FEE, lamports_delta=-FEE,
            deltas={USDC: SELL, JUP: -END}, decimals={USDC: 6, JUP: 9})
        self.funds.update(slot=220, usdc=CASH - BUY + SELL, lamports=SOL - 2 * FEE - RENT,
                          tokens={JUP: holding(JUP, 0)})
        await resumed.tick()
        self.assertIsNone(resumed.journal.pending)
        self.assertEqual(self.send.await_count, 2)
        self.assertEqual(self.construct.call_count, 2)
        final = self._restart().book.snapshot()
        self.assertEqual([r["action"] for r in final["history"]], ["BUY", "HARD_STOP"])
        self.assertEqual(final["positions"], [])
        self.assertEqual(limits_for(final), limits)
        self.assertEqual(final["halt_until"], 0)
        self.assertAlmostEqual(final["equity"], 8 - (BUY - SELL) / 10**6 - (2 * FEE + RENT) * SOL_USD / 10**9)
        self.assertFalse((self.state / "paper.json").exists())

    async def test_reverse_price_outside_spot_band_never_reaches_simulation(self):
        await self._fund()
        await self._scan(reverse=384_000)
        with self.assertRaisesRegex(Blocked, "market quote"):
            await self.session.tick()
        self.assertEqual(self.quotes.await_count, 2)
        self.assertNotIn("simulateTransaction", dict(self.broker.calls))
        self._never_submitted()

    async def test_reverse_price_that_fails_after_costs_never_reaches_signer(self):
        await self._fund()
        # Gross minimum = 381120, above 95% of 400000. Network fees push it below.
        await self._scan(reverse=384_000)
        self.price *= .985  # Keep the reverse leg inside the independent price band.
        with self.assertRaisesRegex(Blocked, "95% after network fees"):
            await self.session.tick()
        self.assertIn("simulateTransaction", dict(self.broker.calls))
        self.assertEqual(self.quotes.await_count, 2)
        self.construct.assert_not_called()
        self.send.assert_not_awaited()
        self.assertIsNone(self.session.journal.pending)

    async def test_cent_rounding_and_changed_exact_capital_cannot_reuse_the_ballot(self):
        self.funds["usdc"] += 12_345
        view = await self._fund()
        self.assertEqual(Decimal(view["capital_exact"]), Decimal("8.012345"))
        self.assertEqual((limits_for(view).min_entry, limits_for(view).max_entry),
                         (Decimal(".41"), Decimal(".80")))
        await self._scan(amount=410_000, reverse=401_800)
        status = read(self.state / "status.json")
        status["portfolio"]["capital_exact"] = "8.01234500000000001"
        self.assertEqual(limits_for(status["portfolio"]), limits_for(view))
        write(self.state / "status.json", status)
        with self.assertRaisesRegex(Blocked, "profile"):
            await self.session.tick()
        self.quotes.assert_not_awaited()
        self.construct.assert_not_called()
        self.send.assert_not_awaited()

    async def test_no_account_freeze_never_removes_equity_cost_cap_or_local_stop(self):
        view = await self._fund()
        self.funds.update(slot=102, usdc=CASH - 2_000_000)
        observed = await self.session.observe()
        self.session.publish("Fixture debit", available=True)
        self.assertEqual(observed["equity"], 6)
        self.assertEqual(observed["halt_until"], 0)
        self.assertTrue(self.writer.snapshot()["armed"])
        self.assertEqual(limits_for(observed), limits_for(view))
        order = Intent(JUP, "TEST", "BUY", 600_000, .6 * 10**9 / END, None)
        with self.assertRaisesRegex(Blocked, "size limits"):
            check_debit(self.session.book, order, 9, END, FEE, RENT, reverse_minimum=590_000)
        # Full pre-quote costs at $59.66/SOL leave less than the minimum.
        await self._scan()
        with self.assertRaisesRegex(Blocked, "minimum ticket and network costs"):
            await self.session.tick()
        self.assertEqual(self._rent_queries(), [])
        self.quotes.assert_not_awaited()
        (self.state / "DISARM").touch()
        self.assertFalse(self.writer.snapshot()["armed"])
        with self.assertRaises(Blocked):
            await self.session.tick()
        self.construct.assert_not_called()
        self.send.assert_not_awaited()
        self.assertEqual(self._restart().book.snapshot()["risk_mode"], BALANCE)

    async def test_affordable_entry_after_a_quarter_of_equity_is_removed(self):
        # At $30/SOL, even the maximum pre-quote costs fit alongside a $0.40 entry.
        self.enterContext(patch("live.session.reference_prices", AsyncMock(return_value=(30., 1.))))
        initial = 7_700_000
        self.funds["usdc"] = initial
        self.broker = self.session.rpc = self._bank()
        funded = await self._fund()
        self.funds.update(slot=102, usdc=initial - 2_000_000)
        lower = await self.session.observe()
        self.assertEqual((lower["equity"], lower["external_debits_usd"], lower["trading_pnl"]),
                         (6, 2, 0))
        # Replenishing the wallet never restores the original spending allowance.
        self.funds.update(slot=103, usdc=initial)
        observed = await self.session.observe()
        self.assertEqual(observed["usdc_raw"], initial - 2_000_000)
        self.assertEqual(observed["equity"], 6)
        self.assertEqual(limits_for(observed), limits_for(funded))
        self.session.publish("Fixture after debit", available=True)
        await self._scan()
        await self.session.tick()
        self.assertEqual(self.session.journal.pending["intent"]["raw"], BUY)
        self.assertEqual(self.session.book.snapshot()["halt_until"], 0)
        self.construct.assert_called_once()
        self.send.assert_awaited_once()

    async def test_no_implicit_profile_switch_below_the_default_floor(self):
        view = self.session.book.observe(self.funds, {}, time.time(), sol_price=SOL_USD)
        self.assertFalse(view["funded"])
        self.assertEqual(view["risk_mode"], FIXED)
        self.assertFalse(self.writer.snapshot()["armed"])
        self.send.assert_not_awaited()

    async def test_balance_changes_cancel_first_review_and_never_commit(self):
        preview = await self.session.observe(preview_initial=True, funding_mode=BALANCE)
        expected = self.funds["usdc"], self.funds["lamports"]
        reviewed = _balance_terms(preview)
        self.funds.update(slot=102, usdc=CASH + 1)
        with self.assertRaisesRegex(Blocked, "funding changed"):
            await self.session.observe(funding_mode=BALANCE, expected=expected, reviewed=reviewed)
        self.assertFalse(self._restart().book.snapshot()["funded"])
        self.funds.update(slot=103, usdc=CASH)
        # Same atomic balances, but SOL now makes the minimum round up to 41 cents.
        with patch("live.session.reference_prices", AsyncMock(return_value=(SOL_USD + .01, 1.0))):
            with self.assertRaisesRegex(Blocked, "size limits changed"):
                await self.session.observe(funding_mode=BALANCE, expected=expected, reviewed=reviewed)
        self.assertFalse(self._restart().book.snapshot()["funded"])
        self.assertIsNone(self.session.enabled_at)
        self.construct.assert_not_called()
        self.send.assert_not_awaited()

    async def test_replaced_scanner_invalidates_a_fully_approved_order(self):
        await self._fund()
        await self._scan()
        self._pulse("replacement")
        with self.assertRaises(MonitorLost):
            await self.session.tick()
        self.quotes.assert_not_awaited()
        self.construct.assert_not_called()
        self.send.assert_not_awaited()
        self.assertIsNone(self.session.journal.pending)

    async def test_unrelated_scanner_process_cannot_reuse_the_same_run_id(self):
        await self._fund()
        await self._scan()
        pulse = self.state / "supervisor.json"
        write(pulse, read(pulse) | {"worker_pid": os.getpid() + 1})
        with self.assertRaisesRegex(Blocked, "Scanner ownership changed"):
            await self.session.tick()
        self.quotes.assert_not_awaited()
        self._never_submitted()

    async def _verify_rejection(self, yes, vetoes, **adverse):
        await self._fund()
        row = await self._scan(adverse=adverse)
        self.assertEqual(row["yes"], yes)
        self.assertEqual(list(row["vetoes"]), vetoes)
        self.assertFalse(row["approved"])
        await self.session.tick()
        self.quotes.assert_not_awaited()
        self.construct.assert_not_called()
        self.send.assert_not_awaited()
        self.assertIsNone(self.session.journal.pending)

    async def test_active_mint_fails_dev_check_and_vetoes_ten_yes_votes(self):
        await self._verify_rejection(10, ["RUG_GUARD"], mint_disabled=False)

    async def test_concentration_veto_beats_eleven_yes_votes(self):
        await self._verify_rejection(11, ["RUG_GUARD"], top10_pct=41.)

    async def test_macro_crash_veto_beats_eleven_yes_votes(self):
        await self._verify_rejection(11, ["MACRO_CHIEF"], btc_change_pct=-7.5)

    async def test_migration_to_another_pool_vetoes_ten_yes_votes(self):
        await self._verify_rejection(10, ["MACRO_CHIEF"], migration_pool=address(11))

    async def test_expired_screening_quote_cannot_start_order_preparation(self):
        stale = time.time() - 61
        await self._verify_rejection(8, ["MACRO_CHIEF"], quote_at=stale, exit_quote_at=stale)

    async def test_screening_fails_one_atomic_unit_below_net_return_limit(self):
        # 95% of 400,000 plus two $0.003 fee ceilings requires 386,000.
        await self._verify_rejection(9, ["MACRO_CHIEF"], return_quote_raw=385_999)

    async def test_nine_yes_without_a_veto_is_insufficient(self):
        await self._verify_rejection(9, [], x_mentions=None, dev_rugs=None, whale_wallets=None)
