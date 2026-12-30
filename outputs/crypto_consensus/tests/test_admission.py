"""Offline checks from scanner JSON through mainnet admission. Never open a wallet."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from core.limits import BALANCE, FIXED
from core.models import AGENTS, MAX_AGE, Batch
from core.pipeline import Pipeline
from core.storage import exclusive, read, write
from data.mock import strong
from live.admission import (Blocked, Intent, MonitorLost, _amount, check_debit, check_scanner,
                            entry_for, exit_for, monitor_identity, validate_route_price)
from live.book import TP1, TP2
from live.rpc import TOKEN_PROGRAM, TOKEN_2022, USDC


NOW = 1_800_000_000
RUN = "synthetic-scanner"
MINT = "fixture-mint"


def funded_balance(capital="8.00"):
    """A synthetic opening balance including 0.01 SOL at $59.66."""
    return dict(risk_mode=BALANCE, funded=True, budget=10, capital_exact=capital,
                capital=float(capital), equity=float(capital), cash=round(float(capital) - .5966, 6))


class FakeBook:
    """No signing methods, private information or external resources."""

    owner = "fixture-owner"

    def __init__(self):
        self.view = dict(mode="live", wallet=self.owner, armed=True, as_of=NOW,
                         equity=10, cash=9.4034, sol_price=59.66, lamports=10_000_000,
                         stale=[], positions=[], halt_until=0, history=[])
        self.eligible = True
        self.orders = []
        self.checked = []

    def snapshot(self):
        return deepcopy(self.view)

    voting_snapshot = snapshot

    def can_enter(self, mint, amount, now):
        self.checked.append((mint, amount, now))
        return self.eligible

    def exits(self, now):
        return deepcopy(self.orders)


class SignalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # A scan makes several synchronous writes to this isolated fixture.
        # On Windows, the default 100ms debug threshold times individual flushes.
        asyncio.get_running_loop().slow_callback_duration = 1.0
        temporary = tempfile.TemporaryDirectory(prefix="admission-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.book = FakeBook()
        self.pipeline = Pipeline(self.folder, self.book, run_id=RUN)
        await self.scan()

    async def scan(self, **changes):
        c = strong(NOW, source="live", mint=MINT, **changes)
        from agents.trade import make_plan
        from data.mock import fictional_quote
        c = replace(fictional_quote(c, make_plan(c, self.book.snapshot()).amount),
                    quote_at=NOW, exit_quote_at=NOW)
        batch = Batch(candidates=[c], source="live",
                      sources={"BTC": "Kraken", "SOL": "Coinbase"})
        await self.pipeline.process(batch, client=None, now=NOW)
        self.status = read(self.folder / "status.json")
        self.status["workers"] = {
            name: {"pid": 2000 + i, "state": "ready", "heartbeat": NOW}
            for i, name in enumerate(AGENTS)
        }
        self.signals = read(self.folder / "signals.json")
        self.pulse = dict(run_id=RUN, at=NOW, state="running", online=12, worker_pid=self.status["pid"],
                          cycle=self.status["cycle"])
        self.save()

    def save(self):
        for name, obj in [("status", self.status), ("supervisor", self.pulse),
                          ("signals", self.signals)]:
            # The fixture has no concurrent readers. Write only modified rows.
            target = self.folder / (name + ".json")
            raw = json.dumps(obj, allow_nan=False).encode()
            if not target.exists() or target.read_bytes() != raw:
                target.write_bytes(raw)

    async def intent(self, *, enabled_at=NOW - 60, now=NOW, mint=MINT):
        return await entry_for(self.folder, self.book, mint, enabled_at, now)

    async def reject_fields(self, obj, values):
        """Change just one field per subtest and restore the full good state."""
        for field, value in values:
            with self.subTest(field=field, value=value):
                old = obj[field]
                obj[field] = value
                await asyncio.to_thread(self.save)
                with self.assertRaises(Blocked):
                    await self.intent()
                obj[field] = old
        self.save()

    async def test_sale_live_at_cast_then_expires(self):
        await self.scan(sale_at=NOW - MAX_AGE + 1, flow_at=NOW)
        self.assertEqual(self.status["scans"][0]["yes"],12)
        self.assertTrue(self.status["scans"][0]["approved"])
        self.assertTrue(await self.intent(now=NOW + 1))
        with self.assertRaisesRegex(Blocked,'Market or sizing changed'):
            await self.intent(now=NOW + 1.02)
    async def test_quorum_boundary_unchanged_for_measured_flow(self):
        await self.scan(sale_at=NOW - MAX_AGE + 4, flow_at=NOW, x_mentions=None, tg_mentions=None)
        self.assertEqual(self.status["scans"][0]["yes"],10)
        self.assertTrue(await self.intent(now=NOW + 2))
        with self.assertRaises(Blocked):
            await self.intent(now=NOW + 4.01)
    async def test_missing_sale_despite_activity(self):
        await self.scan(sale_at=None, flow_at=NOW)
        self.assertEqual(self.status['scans'][0]['yes'],11)
        self.assertFalse(self.status['scans'][0]['approved'])
        with self.assertRaises(Blocked):
            await self.intent()

    async def test_real_scanner_shape_and_exact_quorum(self):
        for changes, yes in [({}, 12), ({"dev_rugs": None, "x_mentions": None}, 10)]:
            await self.scan(**changes)
            self.assertEqual(self.status["scans"][0]["yes"], yes)
            order = await self.intent()
            self.assertEqual(order.pair, (USDC, MINT))
            self.assertEqual(order.audited_pool, self.signals["candidates"][0]["pair"])
            self.assertEqual(order.observed_at, self.signals["candidates"][0]["observed_at"])
            self.assertEqual((order.run, order.cycle), (RUN, self.status["cycle"]))
            self.assertEqual(order.raw, 698_717)  # $1 cap minus .00505 SOL at $59.66
            self.assertEqual(self.book.checked[-1], (MINT, .698717, NOW))
            self.assertFalse(self.status["paper"])
            self.assertFalse(self.status["scans"][0]["entered"])
            self.assertFalse((self.folder / "paper.json").exists())

    async def test_age_rechecks_keep_the_exact_supporting_evidence_without_requiring_no_votes(self):
        await self.scan(x_mentions=None, x_at=None, tg_mentions=None, tg_at=None,
                        sale_at=NOW - MAX_AGE, flow_at=NOW - 2, dev_at=NOW - 3,
                        macro_at=NOW - 4, audit_at=NOW - 5, migration_at=NOW - 6)
        ages = []
        await entry_for(self.folder, self.book, MINT, NOW - 60, NOW, ages=ages)
        self.assertEqual(self.status["scans"][0]["yes"], 10)
        self.assertEqual(ages.count((NOW, 8)), 12)
        self.assertIn((NOW, 10), ages)
        self.assertIn((NOW, 30), ages)
        self.assertEqual(ages.count((NOW, 60)), 2)
        for age, limit in ((120, 120), (2, 120), (3, 120), (4, 600), (5, 120), (6, 90)):
            self.assertIn((NOW - age, limit), ages)
        self.assertTrue(all(0 <= NOW - stamp <= ttl for stamp, ttl in ages))
        await self.scan(x_at=NOW - 7, tg_at=NOW - 8)
        ages.clear()
        await entry_for(self.folder, self.book, MINT, NOW - 60, NOW, ages=ages)
        self.assertIn((NOW - 7, 120), ages)
        self.assertIn((NOW - 8, 120), ages)

    async def test_size_follows_verified_equity_and_market_tier(self):
        self.book.view.update(equity=9, cash=8.8, sol_price=20)
        for depth, expected in [(30_000, 500_000), (65_000, 670_000), (130_000, 799_000)]:
            with self.subTest(depth=depth):
                await self.scan(liquidity_usd=depth)
                order = await self.intent()
                self.assertEqual(order.raw, expected)
                check_debit(self.book, order, 6, expected, 50_000, 754_475,
                            reverse_minimum=expected * 98 // 100)

    async def test_opening_balance_sizing_accepts_ten_votes_and_binds_both_vetoes(self):
        self.book.view.update(funded_balance())
        await self.scan(liquidity_usd=40_000, dev_rugs=None, x_mentions=None)
        row = self.status["scans"][0]
        self.assertEqual((row["yes"], row["amount"]), (10, .40))
        order = await self.intent()
        self.assertEqual(order.raw, 400_000)
        check_debit(self.book, order, 6, 400_000, 21_000, 754_475, reverse_minimum=392_000)
        await self.scan()
        self.assertEqual((await self.intent()).raw, 498_717)
        for risk, veto in [({"mint_disabled": False}, "RUG_GUARD"),
                           ({"btc_change_pct": -7}, "MACRO_CHIEF")]:
            await self.scan(**risk)
            row = self.status["scans"][0]
            self.assertIn(veto, row["vetoes"])
            self.assertFalse(row["approved"])
            with self.assertRaises(Blocked):
                await self.intent()

    async def test_no_account_pause_still_requires_room_for_costs(self):
        self.book.view.update(funded_balance())
        # A 20% drawdown permits a new vote. The 10% cap still shrinks to $.64.
        self.book.view.update(equity=6.4, cash=6.2, sol_price=20)
        await self.scan()
        self.assertEqual((await self.intent()).raw, 539_000)
        self.book.view.update(cash=5.8034, sol_price=59.66)
        await self.scan()
        with self.assertRaisesRegex(Blocked, "minimum ticket"):
            await self.intent()

    async def test_scanner_cannot_change_private_profile_or_original_capital(self):
        self.book.view.update(funded_balance("8.01"))
        await self.scan(liquidity_usd=40_000)
        self.assertEqual((await self.intent()).raw, 410_000)
        wallet = self.status["portfolio"]
        await self.reject_fields(wallet, [
            ("risk_mode", FIXED), ("risk_mode", "unknown"), ("capital", 8.02),
            ("capital_exact", "invalid"), ("capital_exact", "8.0100000000000000001"),
            ("funded", False), ("budget", 11),
        ])
        # Both values round to the same $.41 and $.80 limits. They are still
        # different opening balances and cannot share an approval.
        wallet.update(capital=8.02, capital_exact="8.02")
        self.save()
        with self.assertRaisesRegex(Blocked, "profile"):
            await self.intent()
        self.book.view.update(funded_balance("10.00"))
        await self.scan()
        # Identical min/max and capital, different account pause policy.
        self.status["portfolio"]["risk_mode"] = FIXED
        self.save()
        with self.assertRaisesRegex(Blocked, "profile"):
            await self.intent()
        self.status["portfolio"]["risk_mode"] = BALANCE
        self.book.view["risk_mode"] = FIXED
        self.save()
        with self.assertRaisesRegex(Blocked, "profile"):
            await self.intent()
        self.book.view["risk_mode"] = "unknown"
        with self.assertRaisesRegex(Blocked, "profile"):
            await self.intent()

    async def test_eleven_votes_cannot_waive_the_estimated_round_trip_limit(self):
        self.book.view.update(sol_price=220, cash=7.5)
        await self.scan(liquidity_usd=40_000)
        row = self.status["scans"][0]
        self.assertEqual(row["yes"], 11)
        self.assertTrue(row["approved"])
        self.assertEqual([v["agent"] for v in row["votes"] if v["vote"] == "NO"], ["EXIT_MANAGER"])
        with self.assertRaisesRegex(Blocked, "95% after fees"):
            await self.intent()
        self.assertEqual(self.book.checked, [])

    async def test_forged_approval_never_overrides_dissent_or_a_veto(self):
        for changes, yes in [
            ({"dev_rugs": None, "x_mentions": None, "whale_wallets": 0}, 9),
            ({"mint_disabled": False}, 10), ({"btc_change_pct": -7}, 11),
            ({"freeze_disabled": False, "volatility_pct": 22}, 9),
        ]:
            await self.scan(**changes)
            row = self.status["scans"][0]
            self.assertFalse(row["approved"])
            self.assertEqual(row["yes"], yes)
            row.update(approved=True, action="Awaiting wallet checks", vetoes=[])
            self.save()
            with self.assertRaises(Blocked):
                await self.intent()
        self.assertEqual(self.book.checked, [])

    async def test_recount_missing_duplicate_and_tampered_ballots(self):
        row = self.status["scans"][0]
        votes = row["votes"]
        await self.reject_fields(row, [
            ("votes", votes[:-1]), ("votes", votes[1:] + [votes[1]]),
            ("votes", [dict(votes[0], confidence=True), *votes[1:]]),
            ("yes", 11), ("vetoes", ["MACRO_CHIEF"]), ("faults", ["TG_SCANNER: unavailable"]),
        ])
        # Eleven votes would still pass, but they no longer match recomputation.
        row.update(yes=11, votes=[dict(votes[0], vote="NO"), *votes[1:]])
        self.save()
        with self.assertRaises(Blocked):
            await self.intent()

    async def test_candidate_binding_and_ambiguous_matches(self):
        with self.assertRaises(Blocked):
            await self.intent(mint="absent")
        row = self.status["scans"][0]
        await self.reject_fields(row, [
            ("mint", "other"), ("symbol", "other"), ("price", 1.1),
            ("cycle", 44), ("source", "mock"), ("amount", .99), ("amount", True), ("price", True),
            ("entered", True), ("action", "Preview only, no orders"),
            ("at", NOW - 31), ("at", NOW + 1),
        ])
        await self.reject_fields(self.status, [("scans", [row, deepcopy(row)])])
        candidate = self.signals["candidates"][0]
        await self.reject_fields(self.signals, [("candidates", [candidate, deepcopy(candidate)])])
        await self.reject_fields(candidate, [
            ("source", "mock"), ("pair", ""), ("pair", "other-pool"),
            ("creator", "other-creator"), ("x_mentions", 31),
        ])

    async def test_evidence_clocks_expire_even_if_the_scan_is_current(self):
        for stamp in [{"audit_at": NOW - 121}, {"macro_at": NOW - 601},
                      {"observed_at": NOW - 91}, {"audit_at": NOW + 1}]:
            await self.scan(**stamp)
            with self.assertRaises(Blocked):
                await self.intent()
        await self.scan(observed_at=NOW - 90, audit_at=NOW - 120, macro_at=NOW - 600)
        self.assertTrue((await self.intent()).buy)

    async def test_supervisor_market_source_and_independent_heartbeats(self):
        await self.reject_fields(self.pulse, [
            ("at", NOW - 10.01), ("at", NOW + .01), ("state", "stopped"),
            ("run_id", "old-run"),
        ])
        await self.reject_fields(self.status, [
            ("phase", "scanning"), ("paper", True), ("mode", "mock"),
            ("at", NOW - 31), ("at", NOW + 1), ("fault_streak", 1),
            ("feed_outages", 1), ("risk_outage", True),
        ])
        await self.reject_fields(self.status["sources"], [
            ("SOL", "Binance USDC"), ("BTC", "unavailable"), ("SOL", ""),
        ])
        workers = self.status["workers"]
        await self.reject_fields(workers["TG_SCANNER"], [
            ("state", "restarting"), ("heartbeat", NOW - 8.1),
            ("heartbeat", NOW + 6), ("pid", workers["MACRO_CHIEF"]["pid"]),
            ("pid", True),
        ])
        workers["TG_SCANNER"].update(state="voting", heartbeat=NOW - 8)
        self.pulse.update(at=NOW - 10)
        self.save()
        self.assertTrue((await self.intent()).buy)

    async def test_signal_wallet_and_start_epoch_must_match(self):
        await self.reject_fields(self.signals, [
            ("cycle", 888), ("run_id", "old-run"), ("at", NOW + 1), ("at", NOW - 31),
        ])
        await self.reject_fields(self.status["portfolio"], [
            ("wallet", "other"), ("as_of", NOW + 1), ("as_of", NOW - 31),
            ("armed", False), ("armed", 1),
        ])
        with self.assertRaises(Blocked):
            await self.intent(enabled_at=NOW + 1)
        self.status["scans"][0]["at"] = NOW - 1
        self.save()
        with self.assertRaises(Blocked):
            await self.intent(enabled_at=NOW)

    async def test_heartbeat_pair_requires_real_locks_and_one_live_generation(self):
        self.assertIsNone(monitor_identity(self.folder, NOW))
        await self.scan(token_program=TOKEN_PROGRAM, mint_check="verified")
        identity = "a5" * 16
        self.pulse.update(guardian_pid=401, pid=402, guardian_id=identity)
        self.save()
        path = self.folder / "guardian.json"
        guard = dict(at=NOW, state="running", pid=401, supervisor_pid=402, guardian_id=identity)
        write(path, guard)
        with self.assertRaises(MonitorLost):
            await self.intent()
        with exclusive(self.folder / "guardian.lock"), exclusive(self.folder / "supervisor.lock"):
            self.assertEqual(monitor_identity(self.folder, NOW), (identity, 401, 402, RUN))
            with self.assertRaisesRegex(Blocked, "Scanner ownership"):
                await self.intent()
            self.enterContext(exclusive(self.folder / "worker.lock"))
            self.assertTrue((await self.intent()).buy)
            await self.reject_fields(self.pulse, [("worker_pid", 0), ("worker_pid", True),
                                                  ("worker_pid", 401), ("worker_pid", self.status["pid"] + 1)])
            for field, value in (("pid", 999), ("pid", True), ("supervisor_pid", 0),
                                 ("supervisor_pid", 402.0), ("supervisor_pid", 403),
                                 ("guardian_id", "a6" * 16), ("state", "restarting"),
                                 ("at", NOW - 11), ("at", NOW + 1), ("at", None)):
                write(path, guard | {field: value})
                with self.subTest(field=field, value=value), self.assertRaises(MonitorLost):
                    check_scanner(self.folder, NOW, entry=False)
            write(path, guard)
            await self.reject_fields(self.pulse, [
                ("guardian_id", "x" * 32), ("guardian_pid", 123), ("pid", 999),
                ("online", 11), ("at", NOW - 10.1), ("state", "restarting")
            ])
            path.unlink()
            with self.assertRaises(MonitorLost):
                await self.intent()
            self.pulse.pop("guardian_pid")
            self.pulse.pop("guardian_id")
            self.save()
            with self.assertRaises(MonitorLost):
                await self.intent()

    async def test_closed_monitor_diagnostics_do_not_accept_unverifiable_snapshots(self):
        from live.session import _close_notice
        identity = "a5" * 16
        guard = dict(at=NOW, state="running", pid=401, supervisor_pid=402, guardian_id=identity)
        pulse = dict(at=NOW, state="running", pid=402, guardian_pid=401, guardian_id=identity, run_id=RUN)
        secret = "private-feed-exception"
        with exclusive(self.folder / "guardian.lock"), exclusive(self.folder / "supervisor.lock"):
            for g, p, expected in [
                ({}, pulse, "guardian_read"), (guard, {}, "supervisor_read"),
                (guard | {"state": secret}, pulse, "state"),
                (guard, pulse | {"state": secret}, "state"),
                (guard | {"at": NOW - 10.01}, pulse, "guardian_time"),
                (guard | {"at": NOW + .01}, pulse, "guardian_time"),
                (guard, pulse | {"at": NOW - 10.01}, "supervisor_time"),
                (guard, pulse | {"at": secret}, "supervisor_time"),
                (guard, pulse | {"guardian_id": secret}, "ownership"),
            ]:
                write(self.folder / "guardian.json", g)
                write(self.folder / "supervisor.json", p)
                with self.subTest(expected=expected), self.assertRaises(MonitorLost) as rejected:
                    monitor_identity(self.folder, NOW)
                self.assertEqual(rejected.exception.category, expected)
                text = _close_notice(rejected.exception, enabled=True, pending=True)
                self.assertIn("No further swaps", text)
                self.assertIn("needs confirmation", text)
                self.assertNotIn(secret, text)
                self.assertNotIn(identity, text)
            write(self.folder / "guardian.json", guard)
            write(self.folder / "supervisor.json", pulse)
            self.assertEqual(monitor_identity(self.folder, NOW), (identity, 401, 402, RUN))
        with self.assertRaises(MonitorLost) as released:
            monitor_identity(self.folder, NOW)
        self.assertEqual(released.exception.category, "ownership")

    async def test_guarded_entries_require_mint_verification_and_bind_the_real_program(self):
        identity = "ae" * 16
        self.enterContext(exclusive(self.folder / "guardian.lock"))
        self.enterContext(exclusive(self.folder / "supervisor.lock"))
        self.enterContext(exclusive(self.folder / "worker.lock"))
        write(self.folder / "guardian.json", dict(at=NOW, state="running", pid=123, supervisor_pid=456,
                                                  guardian_id=identity))
        for program, result, allowed in [
                ("", "", False), ("", "verified", False), ("untrusted", "verified", False),
                (TOKEN_PROGRAM, "", False), (TOKEN_PROGRAM, "unverified", False),
                (TOKEN_PROGRAM, "verified", True), (TOKEN_2022, "verified", False),
                (TOKEN_2022, "verified · restricted routes", True),
        ]:
            with self.subTest(program=program, result=result):
                await self.scan(token_program=program, mint_check=result)
                self.pulse.update(guardian_id=identity, guardian_pid=123, pid=456)
                self.save()
                if allowed:
                    self.assertEqual((await self.intent()).token_program, program)
                else:
                    with self.assertRaises(Blocked):
                        await self.intent()

    async def test_rechecks_account_eligibility_and_exit_priority(self):
        self.book.view.update(cash=.41)
        with self.assertRaises(Blocked):
            await self.intent()
        self.book.view.update(cash=9.4034)
        self.book.eligible = False
        with self.assertRaises(Blocked):
            await self.intent()
        self.book.eligible = True
        self.book.orders = [{"mint": "existing", "action": "HARD_STOP", "raw": 888}]
        with self.assertRaises(Blocked):
            await self.intent()

    async def test_stop_and_disarm_block_both_directions(self):
        for marker in ("STOP", "DISARM"):
            p = self.folder / marker
            p.touch()
            with self.assertRaises(Blocked):
                await self.intent()
            with self.assertRaises(Blocked):
                check_scanner(self.folder, NOW, entry=False)
            p.unlink()
        self.status["phase"] = "scanning"
        self.save()
        self.assertEqual(check_scanner(self.folder, NOW, entry=False)["phase"], "scanning")

    async def test_missing_or_corrupt_snapshots_fail_closed(self):
        for name in ["supervisor.json", "status.json", "signals.json"]:
            path = self.folder / name
            path.write_bytes(b'{"incomplete":')
            with self.assertRaises(Blocked):
                await self.intent()
            path.unlink()
            with self.assertRaises(Blocked):
                await self.intent()
            self.save()


class CostAndExitTests(unittest.TestCase):
    def setUp(self):
        self.book = FakeBook()
        self.order = Intent(MINT, "RIVER", "BUY", 500_000, 1.0, None)

    def test_exits_must_be_active_for_the_exact_amount_and_fresh_mark(self):
        request = dict(mint=MINT, action="HARD_STOP", raw=50_000_000)
        self.book.orders = [request]
        position = dict(mint=MINT, symbol="RIVER", decimals=6, price=.8, stale=False,
                        quote_at=NOW - 30)
        self.book.view["positions"] = [position]
        order = exit_for(self.book, request, NOW)
        self.assertFalse(order.buy)
        self.assertEqual(order.pair, (MINT, USDC))
        self.assertEqual(order.raw, 50_000_000)
        for change in [{"raw": 50_000_001}, {"action": "BUY"}, {"mint": "other"}]:
            with self.assertRaises(Blocked):
                exit_for(self.book, request | change, NOW)
        for change in [{"quote_at": NOW - 31}, {"quote_at": NOW + .01}, {"stale": True}]:
            self.book.view["positions"] = [position | change]
            with self.assertRaises(Blocked):
                exit_for(self.book, request, NOW)

    def test_allocation_rounds_inward_in_nominal_and_settlement_units(self):
        view = self.book.view
        self.assertEqual(_amount(.50, view, .995), 502_513)
        self.assertEqual(_amount(.50, view, 1.005), 500_000)
        self.assertEqual(_amount(1, view, 1.005), 695_240)
        self.assertEqual(_amount(1, view, .995), 698_717)
        self.assertEqual(_amount(1, view | {"equity": 8.5}), 548_717)
        for price in (0, -1, .00999, 100_001, None, True, float("nan"), float("inf"), 100):
            with self.subTest(price=price), self.assertRaises(Blocked):
                _amount(1, view | {"sol_price": price})
        for amount in (.499999, 1.000001, True, float("nan")):
            with self.subTest(amount=amount), self.assertRaises(Blocked):
                _amount(amount, view)
        for rate in (.99499, 1.00501, None, float("nan"), True):
            with self.subTest(rate=rate), self.assertRaises(Blocked):
                _amount(1, view, rate)
        with self.assertRaisesRegex(Blocked, "breaker"):
            _amount(1, view | {"equity": 8.499999})

    def test_balance_profile_keeps_the_full_reserve_and_rounds_both_bounds_inward(self):
        view = self.book.view | funded_balance()
        for rate, lower, upper in ((.995, 402_011, 498_717), (1, 400_000, 498_717),
                                   (1.005, 400_000, 496_235)):
            with self.subTest(rate=rate):
                self.assertEqual(_amount(.4, view, rate), lower)
                self.assertEqual(_amount(.8, view, rate), upper)
        with self.assertRaisesRegex(Blocked, "minimum ticket"):
            _amount(.4, view | {"sol_price": 80})
        rounded = view | funded_balance("8.01")
        self.assertEqual(_amount(.41, rounded), 410_000)
        for invalid in (.40, .409999, .800001, .81):
            with self.assertRaisesRegex(Blocked, "ticket size"):
                _amount(invalid, rounded)

    def test_balance_profile_caps_total_cost_after_losses_or_gains(self):
        self.book.view.update(funded_balance())
        # The lower price allows testing the full account-creation reserve
        # without first hitting the 15% stop.
        for equity, raw in [(6.4, 599_600), (8, 759_600), (11, 759_600)]:
            with self.subTest(equity=equity):
                self.book.view.update(sol_price=8, equity=equity)
                self.assertEqual(_amount(.80, self.book.view), raw)
                check_debit(self.book, replace(self.order, raw=raw), 6, raw, 50_000,
                            5_000_000, reverse_minimum=raw)
                with self.assertRaisesRegex(Blocked, "size limits"):
                    check_debit(self.book, replace(self.order, raw=raw + 1), 6, raw, 50_000,
                                5_000_000, reverse_minimum=raw)

    def test_balance_profile_does_not_disable_the_return_or_hard_stop_guards(self):
        self.book.view.update(funded_balance())
        order = replace(self.order, raw=400_000)
        check_debit(self.book, order, 6, 400_000, 21_000, 754_475, reverse_minimum=384_236)
        with self.assertRaisesRegex(Blocked, "95%"):
            check_debit(self.book, order, 6, 400_000, 21_000, 754_475, reverse_minimum=384_235)
        with self.assertRaisesRegex(Blocked, "hard stop"):
            check_debit(self.book, order, 6, 400_000, 21_000, 2 * 754_475, reverse_minimum=392_000)
        with self.assertRaisesRegex(Blocked, "USD notional"):
            check_debit(self.book, order, 6, 400_000, 21_000, 754_475, .995, reverse_minimum=392_000)
        for raw in (399_999, 800_001):
            with self.assertRaisesRegex(Blocked, "ticket size"):
                check_debit(self.book, replace(order, raw=raw), 6, raw, 21_000, 0, reverse_minimum=raw)

    def test_invalid_private_balance_profile_fails_before_sizing_or_preparing_buys(self):
        direct = self.book.view | funded_balance()
        for change in ({"risk_mode": "other"}, {"capital_exact": None}, {"capital_exact": "NaN"},
                       {"capital": 8.1}, {"funded": 1}, {"budget": 11},
                       {"halt_policy": "freeze_all"}, {"halt_until": NOW + 1}):
            with self.subTest(change=change):
                self.book.view = direct | change
                with self.assertRaisesRegex(Blocked, "profile"):
                    _amount(.5, self.book.view)
                with self.assertRaisesRegex(Blocked, "profile"):
                    check_debit(self.book, self.order, 6, 500_000, 21_000, 0, reverse_minimum=490_000)

    def test_entry_cost_includes_fees_and_account_rent(self):
        # A low SOL price permits a full 5,000,000-lamport rent even under
        # the 15% stop. At higher prices the stop can reject a smaller ticket.
        self.book.view["sol_price"] = 8
        for equity, max_usdc in [(10, 959_600), (9.2, 879_600), (16, 959_600)]:
            self.book.view["equity"] = equity
            order = replace(self.order, raw=max_usdc)
            check_debit(self.book, order, 6, max_usdc, 50_000, 5_000_000, reverse_minimum=max_usdc)
            with self.assertRaisesRegex(Blocked, "size limits"):
                check_debit(self.book, replace(order, raw=max_usdc + 1), 6,
                            max_usdc, 50_000, 5_000_000, reverse_minimum=max_usdc)
            with self.assertRaisesRegex(Blocked, "size limits"):
                check_debit(self.book, order, 6, max_usdc, 50_000, 5_000_000, 1.005,
                            reverse_minimum=max_usdc)
        for raw in (499_999, 1_000_001, 500_000.0, True):
            with self.assertRaisesRegex(Blocked, "ticket size"):
                check_debit(self.book, replace(self.order, raw=raw), 6, raw, 5000, 0,
                            reverse_minimum=500_000)
        with self.assertRaisesRegex(Blocked, "USD notional"):
            check_debit(self.book, self.order, 6, 500_000, 5000, 0, .995, reverse_minimum=500_000)

    def test_buy_requires_executable_95_percent_after_both_network_fees(self):
        # $0.475 minimum + 100,000 lamports at $59.66. A single raw unit matters.
        check_debit(self.book, self.order, 6, 500_000, 50_000, 754_475, reverse_minimum=480_966)
        with self.assertRaisesRegex(Blocked, "95%"):
            check_debit(self.book, self.order, 6, 500_000, 50_000, 754_475, reverse_minimum=480_965)
        for reverse in (None, 0, -1, 2**64, 500_000.0, True):
            with self.subTest(reverse=reverse), self.assertRaisesRegex(Blocked, "return route"):
                check_debit(self.book, self.order, 6, 500_000, 50_000, 0, reverse_minimum=reverse)

    def test_entry_with_immediate_stop_including_rent_or_weak_mark_is_rejected(self):
        # At the exact stop, net $0.476 equals 85% of $0.560 all-in.
        self.book.view["sol_price"] = 20
        check_debit(self.book, self.order, 6, 500_000, 50_000, 2_949_999, reverse_minimum=477_000)
        with self.assertRaisesRegex(Blocked, "hard stop"):
            check_debit(self.book, self.order, 6, 500_000, 50_000, 2_950_000, reverse_minimum=477_000)
        with self.assertRaisesRegex(Blocked, "hard stop"):
            check_debit(self.book, self.order, 6, 477_000, 50_000, 2_950_000, reverse_minimum=500_000)
        self.book.view["sol_price"] = 59.66
        with self.assertRaisesRegex(Blocked, "hard stop"):
            check_debit(self.book, self.order, 6, 500_000, 21_000, 2*754_475, reverse_minimum=490_000)

    def test_native_fee_and_reserve_bounds_apply_to_buys_and_sells(self):
        for order in [self.order, replace(self.order, action="HARD_STOP")]:
            for fee, rent in [(0, 0), (True, 0), (50_001, 0), (5000, 5_000_001), (5000, -1)]:
                with self.assertRaises(Blocked):
                    check_debit(self.book, order, 6, 500_000, fee, rent, reverse_minimum=490_000)
            self.book.view["lamports"] = 1_005_000 + (150_000 if order.buy else 0)
            check_debit(self.book, order, 6, 500_000, 5000, 0, reverse_minimum=490_000)
            self.book.view["lamports"] -= 1
            with self.assertRaises(Blocked):
                check_debit(self.book, order, 6, 500_000, 5000, 0, reverse_minimum=490_000)

    def test_buy_preserves_future_exit_fees_and_appreciated_sales_have_no_entry_cap(self):
        for existing in (0, 1, 2):
            self.book.view["positions"] = [{}] * existing
            self.book.view["lamports"] = 1_000_000 + 50_000 + 754_475 + 150_000 * (existing + 1)
            check_debit(self.book, self.order, 6, 500_000, 50_000, 754_475, reverse_minimum=490_000)
            self.book.view["lamports"] -= 1
            with self.assertRaisesRegex(Blocked, "exit fees"):
                check_debit(self.book, self.order, 6, 500_000, 50_000, 754_475, reverse_minimum=490_000)
        self.book.view.update(positions=[{}] * 3, lamports=10_000_000)
        with self.assertRaisesRegex(Blocked, "three position"):
            check_debit(self.book, self.order, 6, 500_000, 5000, 0, reverse_minimum=490_000)
        self.book.view.update(positions=[{}], lamports=1_050_000, halt_until=NOW + 1)
        with self.assertRaisesRegex(Blocked, "breaker"):
            check_debit(self.book, self.order, 6, 500_000, 5000, 0, reverse_minimum=490_000)
        appreciated = replace(self.order, action="TRAILING_STOP", raw=125_000_000, decimals=6)
        check_debit(self.book, appreciated, 6, 125_000_000, 50_000, 0)

    def test_profit_sales_preserve_remaining_fees_at_exact_unit_boundaries(self):
        fee, rent = 21_000, 2_039_280
        for action, tier, counts in ((TP1, 0, (0, 1, 2, 2, 2)), (TP2, 1, (0, 1, 1, 1, 1))):
            for raw, remaining in zip((1, 2, 3, 5, 2**64 - 1), counts, strict=True):
                order = replace(self.order, action=action, raw=max(1, raw // 2))
                for extra in ([], [dict(mint="B", raw=3, tier=0), dict(mint="C", raw=1, tier=2)]):
                    view = self.book.view
                    view["positions"] = [dict(mint=MINT, raw=raw, tier=tier), *extra]
                    view["lamports"] = 1_000_000 + fee + rent + 50_000 * (remaining + (4 if extra else 0))
                    with self.subTest(action=action, raw=raw, extra=len(extra)):
                        check_debit(self.book, order, 6, 500_000, fee, rent)
                        view["lamports"] -= 1
                        with self.assertRaisesRegex(Blocked, "reserve"):
                            check_debit(self.book, order, 6, 500_000, fee, rent)
                        # Stops retain the original minimum gas requirement.
                        view["lamports"] = 1_000_000 + fee + rent
                        for stop in ("HARD_STOP", "TRAILING_STOP"):
                            check_debit(self.book, replace(order, action=stop, raw=raw), 6, 500_000, fee, rent)

    def test_changed_profit_tier_and_invalid_half_sale_cannot_lower_reserve(self):
        self.book.view["positions"] = [dict(mint=MINT, raw=5, tier=0)]
        for action, raw in ((TP2, 2), (TP1, 3), (TP1, 5)):
            with self.subTest(action=action, raw=raw), self.assertRaisesRegex(Blocked, "changed"):
                check_debit(self.book, replace(self.order, action=action, raw=raw), 6, 500_000, 5000, 0)

    def test_entry_cannot_trigger_immediate_drawdown_freeze(self):
        self.book.view["equity"] = 8.520966
        check_debit(self.book, self.order, 6, 485_000, 50_000, 0, reverse_minimum=490_000)
        for equity in (8.520965, 8.5, 8.499999):
            self.book.view["equity"] = equity
            with self.assertRaisesRegex(Blocked, "equity breaker"):
                check_debit(self.book, self.order, 6, 485_000, 50_000, 0, reverse_minimum=490_000)

    def test_usdc_below_par_cannot_overstate_the_margin_above_the_floor(self):
        order = replace(self.order, raw=504_000, price=1)
        self.book.view["equity"] = 8.519
        check_debit(self.book, order, 6, 500_000, 5000, 0, 1, reverse_minimum=500_000)
        with self.assertRaisesRegex(Blocked, "equity breaker"):
            check_debit(self.book, order, 6, 500_000, 5000, 0, .995, reverse_minimum=500_000)

    def test_price_checks_use_raw_decimals_in_both_directions(self):
        buy = replace(self.order, price=2)
        sell = replace(buy, action="TRAILING_STOP", raw=250_000_000, decimals=9)
        for order, fair in [(buy, 250_000_000), (sell, 500_000)]:
            low, high = fair * 97 // 100, fair * 103 // 100
            validate_route_price(order, 9, low, high, 2)
            for minimum, quoted in [(low - 1, fair), (fair, high + 1), (high, low),
                                     (low * 1.0, fair), (low, float(fair))]:
                with self.assertRaises(Blocked):
                    validate_route_price(order, 9, minimum, quoted, 2)

    def test_entry_market_move_exactly_three_percent_and_just_beyond(self):
        for reference in (.97, 1.03):
            fair = round(self.order.raw / reference)
            validate_route_price(self.order, 6, fair, fair, reference)
        for reference in (.9699999, 1.0300001):
            fair = round(self.order.raw / reference)
            with self.assertRaises(Blocked):
                validate_route_price(self.order, 6, fair, fair, reference)

    def test_route_bounds_in_settlement_units_for_both_trade_directions(self):
        for rate, fair in ((.995, 497_500), (1.005, 502_500)):
            sell = replace(self.order, action="HARD_STOP", raw=fair)
            for order, target in ((self.order, fair), (sell, self.order.raw)):
                with self.subTest(rate=rate, side=order.action):
                    lo, hi = target * 97 // 100, target * 103 // 100
                    validate_route_price(order, 6, lo, hi, 1, usdc=rate)
                    for minimum, maximum in ((lo - 1, hi), (lo, hi + 1)):
                        with self.assertRaises(Blocked):
                            validate_route_price(order, 6, minimum, maximum, 1, usdc=rate)

    def test_route_rejects_untrusted_settlement_rates(self):
        for rate in (.99499, 1.00501, None, float("nan"), True):
            with self.subTest(rate=rate), self.assertRaises(Blocked):
                validate_route_price(self.order, 6, self.order.raw, self.order.raw, 1, usdc=rate)

    def test_reject_invalid_amounts_decimals_and_nonfinite_reference(self):
        for reference in [float("nan"), float("inf"), 0, -1, True]:
            with self.assertRaises(Blocked):
                validate_route_price(self.order, 6, 1, 1, reference)
        for decimals in [-1, True, 19]:
            with self.assertRaises(Blocked):
                validate_route_price(self.order, decimals, 500_000, 500_000, 1)
        for raw in [0, 2**64, False]:
            with self.assertRaises(Blocked):
                validate_route_price(replace(self.order, raw=raw), 6, 1, 1, 1)
