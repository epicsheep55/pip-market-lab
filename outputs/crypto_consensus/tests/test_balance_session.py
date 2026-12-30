"""Disposable account fixtures. No live keys, balance requests or orders."""
from __future__ import annotations

import time
import unittest
from decimal import Decimal
from unittest.mock import patch

from core.limits import BALANCE, FIXED, balance_limits, limits_for
from core.storage import exclusive, locked, write
from live import session as s
from live.watch import WatchAccount
from tests.test_session import Sandbox, Terminal


class ProfileLimits(unittest.TestCase):
    def test_inward_rounding_even_just_either_side_of_one_cent(self):
        for capital, lower, upper in (("10.00", ".50", "1.00"), ("7.9999999999999999", ".40", ".79"),
                                      ("8", ".40", ".80"), ("8.000000000000001", ".41", ".80")):
            r = balance_limits(capital)
            self.assertEqual((r.floor, r.min_entry, r.max_entry), (0, Decimal(lower), Decimal(upper)))
            self.assertEqual(r, balance_limits(Decimal(capital)))
        self.assertEqual(limits_for({}).mode, FIXED)
        for bad in ("0", "-3", "0.09", "10.000001", "1E+0", "nc", "8.0 ", "NaN", "inf",
                    "8." + "1" * 86, None, True, 8, 8., Decimal("NaN"), Decimal("Infinity")):
            with self.assertRaises(ValueError):
                balance_limits(bad)

    def test_mixed_and_missing_controls_are_invalid(self):
        row = dict(funded=True, budget=10, risk_mode=BALANCE, capital=8., capital_exact="8.00")
        for k in ("capital_exact", "funded", "capital", "budget"):
            with self.assertRaises(ValueError):
                limits_for({key: val for key, val in row.items() if key != k})
        for changes in ({"capital": 8.01}, {"halt_policy": "freeze_all"}, {"protective_stops_active": True},
                        {"risk_mode": "unlimited"}, {"budget": 11}, {"halt_until": True}, {"halt_until": 20}):
            with self.assertRaises(ValueError):
                limits_for(row | changes)
        with self.assertRaises(ValueError):
            limits_for({"risk_mode": FIXED, "halt_policy": "no_pause"})


class NewWalletSession(Sandbox, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.provision()
        self.enterContext(patch.object(s.sys, "stdin", Terminal()))
        self.enterContext(patch.object(s.sys, "stderr", Terminal()))
        self.rates.return_value = (60., 1.)
        self.balance.update(lamports=10_000_000, usdc=7_400_000)
        self.answer("ARM NO PAUSE ABCDEF 8.00")

    def assert_closed(self):
        self.assertTrue((self.state / "DISARM").exists())
        for flag in ("execution.lock", "active.lock"):
            self.assertFalse(locked(self.state / flag))
        self.assertFalse(WatchAccount(self.state).snapshot()["authorized"])

    async def test_new_mode_appears_only_with_local_consent_and_both_locks(self):
        rows = []
        async def only_inspect(session):
            session.publish("Offline coverage", available=True)
            row = WatchAccount(self.state).snapshot()
            self.assertTrue(row["authorized"] and row["armed"])
            self.assertEqual(row["risk_mode"], BALANCE)
            self.assertEqual(row["halt_policy"], "no_pause")
            self.assertFalse(row["protective_stops_active"])
            self.assertEqual(Decimal(row["capital_exact"]), 8)
            self.assertEqual(limits_for(row).min_entry, Decimal(".40"))
            rows.append(row)
        with self.monitor(), patch.object(s.Session, "run", new=only_inspect):
            await s.operate(self.state, "arm-balance")
            self.assert_closed()
            self.assertIn("NO ACCOUNT-WIDE LOSS PAUSE", self.out.getvalue())
            self.assertIn("$0.40", self.out.getvalue())
            self.assertIn("$0.80", self.out.getvalue())
            # A new process may not use the old default phrase to resume.
            self.answer("ARM ABCDEF")
            with self.assertRaises(s.Blocked):
                await s.operate(self.state, "arm-balance")
            self.assert_closed()
            with self.assertRaisesRegex(s.Blocked, "different profile"):
                await s.operate(self.state, "arm")
            self.assert_closed()
            self.assertEqual(len(rows), 1)

    async def test_older_finalized_slot_cannot_latch_either_first_profile(self):
        with self.monitor(), patch.object(s.Session, "run") as run:
            for cmd, reply in (("arm", "ARM ABCDEF"), ("arm-balance", "ARM NO PAUSE ABCDEF 9.00")):
                self.balance.update(usdc=8_400_000, slot=110)
                def older_slot(_):
                    self.balance.update(slot=109)
                    return reply
                self.question.side_effect = older_slot
                with self.assertRaisesRegex(s.Blocked, "did not advance"):
                    await s.operate(self.state, cmd)
                self.assert_closed()
                self.assertFalse((self.root / "book.json").exists())
            run.assert_not_called()

    async def test_long_consent_delay_requires_a_new_finalized_slot(self):
        with self.monitor(), exclusive(self.state / "execution.lock"), exclusive(self.state / "active.lock"):
            (self.state / "DISARM").unlink()
            session = self.session()
            session.monitor = s.monitor_identity(self.state)
            view = await session.observe(preview_initial=True, funding_mode=BALANCE)
            expected = self.balance["usdc"], self.balance["lamports"]
            session._preview_at -= 31
            with self.assertRaisesRegex(s.Blocked, "did not advance"):
                await session.observe(funding_mode=BALANCE, expected=expected, reviewed=s._balance_terms(view))
            self.assertFalse((self.root / "book.json").exists())
            self.balance["slot"] += 1
            updated = await session.observe(funding_mode=BALANCE, expected=expected, reviewed=s._balance_terms(view))
            self.assertTrue(updated["funded"])

    async def test_low_usdc_has_a_specific_message_without_entering_consent(self):
        self.balance.update(usdc=1_000)
        with self.monitor(), patch.object(s.Session, "run") as run:
            with self.assertRaisesRegex(s.IncompatibleBudget, r"Insufficient USDC.*\$0\.04"):
                await s.operate(self.state, "arm-balance")
            self.assert_closed()
            run.assert_not_called()
            self.question.assert_not_called()
            self.assertFalse((self.root / "book.json").exists())

    async def test_stop_or_wrong_approval_never_latches_a_new_ledger(self):
        with self.monitor(), patch.object(s.Session, "run") as run:
            for bad in ("", "ARM ABCDEF", "ARM STOPS ABCDEF", "ARM NO PAUSE ABCDEF 8.01",
                        "ARM NO PAUSE BADBAD 8.00", "ARM NO PAUSE ABCDEF 8.00 "):
                self.answer(bad)
                with self.assertRaises(s.Blocked):
                    await s.operate(self.state, "arm-balance")
                self.assert_closed()
                self.assertFalse((self.root / "book.json").exists())
            def stop(_):
                (self.state / "DISARM").touch()
                return "ARM NO PAUSE ABCDEF 8.00"
            self.question.side_effect = stop
            with self.assertRaises(s.Blocked):
                await s.operate(self.state, "arm-balance")
            self.assert_closed()
            self.assertFalse((self.root / "book.json.created").exists())
            run.assert_not_called()

    async def test_no_account_latch_when_quote_or_raw_balance_changes_after_review(self):
        with self.monitor(), patch.object(s.Session, "run") as run:
            for changed in ("price", "asset"):
                self.balance.update(usdc=7_400_000)
                self.rates.return_value = (60., 1.)
                def update(_):
                    if changed == "price":
                        self.rates.return_value = (60.01, 1.)  # Same displayed dollars, new min entry
                    else:
                        self.balance.update(usdc=7_399_999)
                    return "ARM NO PAUSE ABCDEF 8.00"
                self.question.side_effect = update
                with self.assertRaisesRegex(s.Blocked, "changed"):
                    await s.operate(self.state, "arm-balance")
                self.assert_closed()
                self.assertFalse((self.root / "book.json").exists())
            run.assert_not_called()

    async def test_small_test_deposit_and_insufficient_fee_room_never_trigger_consent(self):
        with self.monitor(), patch.object(s, "balance_consent") as consent, patch.object(s.Session, "run") as run:
            for usdc, lamports, sol in [(0, 0, 60), (7_400_000, 9_999_999, 60),
                                        (9_400_001, 10_000_000, 60), (2_000_000, 10_000_000, 60),
                                        (7_000_000, 10_000_000, 100)]:
                self.balance.update(lamports=lamports, usdc=usdc)
                self.rates.return_value = (sol, 1.)
                with self.assertRaises((s.Blocked, ValueError)):
                    await s.operate(self.state, "arm-balance")
                self.assert_closed()
                self.assertFalse((self.root / "book.json").exists())
            consent.assert_not_called()
            run.assert_not_called()

    async def test_existing_fixed_account_cannot_opt_out_of_an_active_freeze(self):
        account = self.session()
        self.balance.update(usdc=9_400_000)
        await account.observe()
        self.balance.update(usdc=7_000_000, slot=2)
        frozen = await account.observe()
        self.assertGreater(frozen["halt_until"], time.time())
        before = (self.root / "book.json").read_bytes()
        with self.monitor(), patch.object(s, "balance_consent") as consent:
            with self.assertRaisesRegex(s.Blocked, "different profile"):
                await s.operate(self.state, "arm-balance")
            self.assert_closed()
            consent.assert_not_called()
            self.assertTrue(before == (self.root / "book.json").read_bytes())

    async def test_observer_rejects_an_inconsistent_profile_even_with_locks(self):
        with self.monitor(), exclusive(self.state / "active.lock"), exclusive(self.state / "execution.lock"):
            (self.state / "DISARM").unlink()
            real = self.session()
            await real.observe(preview_initial=True, funding_mode=BALANCE)
            self.assertFalse((self.root / "book.json").exists())
            with self.assertRaises(s.Blocked):
                await real.observe(funding_mode=BALANCE)
            self.assertFalse((self.root / "book.json").exists())
            view = dict(funded=True, budget=10, capital=8, capital_exact="8.00", equity=8,
                        cash=7.4, wallet="fixture", positions=[], risk_mode=BALANCE,
                        as_of=time.time(), authorized=True, armed=True, pending=False, halt_policy="no_pause")
            for updates in ({"capital_exact": "9.00"}, {"halt_until": 1}, {"risk_mode": FIXED},
                            {"halt_policy": "protective_stops"}, {"budget": 20}):
                write(self.state / "account-view.json", view | updates)
                self.assertFalse(WatchAccount(self.state).snapshot()["authorized"])
