"""Local authorization and observer safety. No real prompt, wallet, RPC or signing."""
from __future__ import annotations

import io
import tempfile
import time
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from core.storage import exclusive, fingerprint, locked, read, write
from live import session as s
from live.rpc import RpcError
from live.watch import WatchAccount
from tests.test_live_book import MICRO, receipt

OWNER = "test-public-owner-ABCDEF"
SENSITIVE = "do-not-log-fixture-value"


class Terminal(io.StringIO):
    def isatty(self):
        return True


class Sandbox:
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="pip-offline-session-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "identity"
        self.state = self.base / "observer"
        self.root.mkdir()
        self.state.mkdir()
        self.out = self.enterContext(redirect_stdout(Terminal()))
        self.question = self.enterContext(patch("builtins.input", side_effect=AssertionError("Unexpected prompt")))
        self.enterContext(patch.object(s, "local_folder", return_value=self.root))
        self.enterContext(patch.object(s, "os", SimpleNamespace(getenv=lambda *_: "https://example.invalid/")))
        self.signer = Mock(spec=["pubkey"], name=SENSITIVE)
        self.signer.pubkey.return_value = OWNER
        self.unseal = self.enterContext(patch.object(s, "unlock", return_value=self.signer))
        self.client = self.enterContext(patch.object(s.httpx, "AsyncClient"))
        self.api = self.enterContext(patch.object(s, "Rpc"))
        self.rpc = self.api.return_value
        self.rpc.mainnet = AsyncMock(return_value=True)
        self.balance = {"lamports": 10_000_000, "usdc": 9 * MICRO, "tokens": {}, "slot": 1}
        self.rpc.balances = AsyncMock(return_value=self.balance)
        self.rates = self.enterContext(patch.object(s, "reference_prices", AsyncMock(return_value=(100, 1))))
        self.feeds = self.enterContext(patch.object(s, "MarketFeeds"))
        self.check = self.enterContext(patch.object(s, "check_order", side_effect=AssertionError("Unexpected quote")))
        self.submit = self.enterContext(patch.object(s, "submit", side_effect=AssertionError("Unexpected order")))

    def tearDown(self):
        self.check.assert_not_called()
        self.submit.assert_not_called()
        self.assertNotIn(SENSITIVE, self.out.getvalue())
        for item in self.base.rglob("*.json*"):
            self.assertNotIn(SENSITIVE, item.read_text(encoding="utf-8"))

    def answer(self, reply):
        self.question.side_effect = None
        self.question.return_value = reply

    def provision(self):
        # Only exists() is used before our fake unlock() returns a non-signing object.
        (self.root / "wallet.json").write_text("{}", encoding="ascii")

    def session(self):
        return s.Session(self.state, self.root, self.signer, self.rpc, self.feeds.return_value)

    @contextmanager
    def monitor(self):
        pulse = dict(at=time.time(), state="running", guardian_id="ab" * 16)
        with exclusive(self.state / "guardian.lock"), exclusive(self.state / "supervisor.lock"):
            write(self.state / "guardian.json", pulse | dict(pid=101, supervisor_pid=102))
            write(self.state / "supervisor.json", pulse | dict(guardian_pid=101, pid=102, run_id="one"))
            write(self.state / "status.json", dict(mode="live", paper=False, run_id="one"))
            (self.state / "DISARM").touch()
            yield


class AuthorizationTests(Sandbox, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(s.sys, "stdin", Terminal()))
        self.enterContext(patch.object(s.sys, "stderr", Terminal()))

    def test_all_three_streams_must_be_interactive(self):
        for stream in ("stdin", "stdout", "stderr"):
            for replacement in (None, io.StringIO()):
                with self.subTest(stream=stream, value=type(replacement).__name__):
                    with patch.object(s.sys, stream, replacement), self.assertRaises(s.Blocked):
                        s.local_consent(OWNER, self.state)
        self.question.assert_not_called()

    def test_only_exact_address_bound_phrases_authorize_the_requested_policy(self):
        s.disarm(self.state)
        for typo in ("", "yes", "ARM", "ARM ABCDEF ", "arm ABCDEF", "ARM ABCDEG",
                     "ARM STOPS", "ARM STOPS ABCDEG", "ARM STOPS abcdef", "ARM STOPS ABCDEF "):
            s._retire_prior_stop(self.state)
            with self.subTest(typo=typo), self.assertRaises(s.Blocked):
                self.answer(typo)
                s.local_consent(OWNER, self.state)
            self.assertTrue(s.stop_requested(self.state))
        s._retire_prior_stop(self.state)
        self.answer("ARM ABCDEF")
        self.assertIs(s.local_consent(OWNER, self.state), False)
        self.answer("ARM STOPS ABCDEF")
        self.assertIs(s.local_consent(OWNER, self.state), True)
        self.assertFalse(s.stop_requested(self.state))
        self.assertIn("MAINNET", self.out.getvalue())
        for text in ("$10.00", "0.01 SOL", "$0.50", "$1.00", "$8.50", "account rent"):
            self.assertIn(text, self.out.getvalue())
        self.assertNotIn("$500", self.out.getvalue())

    def test_stop_wins_during_prompt_even_with_prior_disarm(self):
        for name in ("STOP", "DISARM"):
            with self.subTest(name=name):
                s.disarm(self.state)
                s._retire_prior_stop(self.state)
                def revoke(_):
                    (self.state / name).touch()
                    return "ARM ABCDEF"
                self.question.side_effect = revoke
                with self.assertRaises(s.Blocked):
                    s.local_consent(OWNER, self.state)
                self.assertTrue((self.state / name).exists())
                (self.state / name).unlink()

    def test_disarm_needs_neither_wallet_access_nor_a_prompt(self):
        self.assertEqual(s.wallet_command(self.state, "disarm"), 0)
        self.assertTrue(s.stop_requested(self.state))
        self.unseal.assert_not_called()
        self.question.assert_not_called()
        self.client.assert_not_called()

    def test_cancel_interrupt_restores_stop_even_if_prior_stop_existed(self):
        s.disarm(self.state)
        for exc in (EOFError, KeyboardInterrupt):
            self.question.side_effect = exc()
            s._retire_prior_stop(self.state)
            with self.assertRaises(exc):
                s.local_consent(OWNER, self.state)
            self.assertTrue(s.stop_requested(self.state))

    def test_disarm_from_another_installation_reaches_active_wallet(self):
        self.provision()
        other = self.base / "separate-observer"
        with exclusive(self.root / "session.lock"):
            s.disarm(other)
        self.assertTrue(s.stop_requested(other))
        self.assertTrue(s.stop_requested(self.root))
        self.unseal.assert_not_called()
        self.client.assert_not_called()

    def test_no_wallet_and_unknown_commands_fail_without_network(self):
        for action in ("arm", "balance", "reconcile", "withdraw"):
            self.assertNotEqual(s.wallet_command(self.state, action), 0)
        self.unseal.assert_not_called()
        self.client.assert_not_called()
        self.question.assert_not_called()

    def test_incompatible_original_funding_never_reaches_consent_or_replaces_the_account(self):
        self.provision()
        instance = self.session()
        instance.book.observe(self.balance, {}, time.time(), sol_price=100)
        path = self.root / "book.json"
        payload = read(path)
        payload["state"]["capital"] = "500"
        payload["checksum"] = fingerprint(payload["state"])
        write(path, payload)
        original = path.read_bytes()
        with self.monitor(), patch.object(s, "local_consent") as consent:
            self.assertEqual(s.wallet_command(self.state, "arm"), 1)
            consent.assert_not_called()
        self.assertIn("Trading is disabled", self.out.getvalue())
        self.assertIn("$10.00", self.out.getvalue())
        self.assertTrue(s.stop_requested(self.state))
        self.assertEqual(path.read_bytes(), original)
        self.rpc.balances.assert_not_called()
        self.question.assert_not_called()

    def test_provider_error_text_not_printed_or_written(self):
        self.provision()
        self.rpc.mainnet.side_effect = RuntimeError(SENSITIVE)
        self.assertNotEqual(s.wallet_command(self.state, "balance"), 0)
        self.assertFalse(locked(self.root / "session.lock"))
        self.assertFalse(locked(self.state / "execution.lock"))


class ObserverTests(Sandbox, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.account = WatchAccount(self.state)
        self.now = 1_800_000_001
        self.enterContext(patch("live.watch.time.time", return_value=self.now))
        self.view = {"as_of": self.now, "authorized": True, "armed": True, "pending": False, "wallet": OWNER,
                     "budget": 10, "capital": 10, "equity": 9.70, "cash": 8.70, "positions": [],
                     "funded": True, "halt_until": 0}

    def publish(self, **changes):
        write(self.state / "account-view.json", self.view | changes)

    def live_locks(self):
        self.enterContext(exclusive(self.state / "execution.lock"))
        self.enterContext(exclusive(self.state / "active.lock"))

    def test_missing_or_corrupt_view_never_invents_a_cash_balance(self):
        self.live_locks()
        for raw in (None, "broken json", "null", "[]", "{}"):
            if raw is not None:
                (self.state / "account-view.json").write_text(raw, encoding="ascii")
            view = self.account.snapshot()
            self.assertIsNone(view["cash"])
            self.assertIsNone(view["equity"])
            self.assertEqual(view["budget"], 10)
            self.assertFalse(view["armed"])
            reference = self.account.voting_snapshot()
            self.assertTrue(reference["reference_only"])
            self.assertEqual((reference["equity"], reference["cash"]), (10, 10))

    def test_old_or_inconsistent_funding_is_rejected_but_profits_remain_visible(self):
        self.live_locks()
        for changes in (dict(capital=500), dict(budget=500), dict(budget=None), dict(capital=8.499999),
                        dict(capital=None), dict(capital=10.000001)):
            with self.subTest(changes=changes):
                self.publish(**changes)
                view = self.account.snapshot()
                self.assertFalse(view["armed"] or view["authorized"])
                self.assertIsNone(view["equity"])
                self.assertTrue(self.account.voting_snapshot()["reference_only"])
        self.publish(equity=10.75)
        self.assertEqual(self.account.snapshot()["equity"], 10.75)
        self.assertTrue(self.account.snapshot()["armed"])
        self.publish(equity=8.499999)
        self.assertFalse(self.account.snapshot()["armed"])

    def test_stale_or_closed_account_keeps_read_only_last_valuations(self):
        self.publish(positions=[{"mint": "fixture"}])
        for lock in ("execution.lock", "active.lock"):
            with exclusive(self.state / lock):
                view = self.account.snapshot()
                self.assertFalse(view["armed"])
                self.assertTrue(self.account.voting_snapshot().get("reference_only"))
        self.live_locks()
        for stamp in (self.now - 31, self.now + 6, True, None, str(self.now)):
            self.publish(as_of=stamp, positions=[{"mint": "fixture"}])
            view = self.account.snapshot()
            self.assertFalse(view["armed"])
            self.assertEqual(view["equity"], 9.7)
            self.assertIn("fixture", view["stale"])

    def test_malformed_nested_snapshot_does_not_interrupt_market_monitor(self):
        self.live_locks()
        for change in ({"positions": [None]}, {"positions": None}, {"positions": [{}]},
                       {"positions": [{"mint": "A"}] * 4}, {"history": ["BUY"]},
                       {"wallet": []}, {"equity": True}, {"cash": -1}):
            with self.subTest(change=change):
                self.publish(**change)
                view = self.account.snapshot()
                self.assertIsNone(view["equity"])
                self.assertFalse(view["armed"])
        (self.state / "account-view.json").write_text('{"cash":NaN}', encoding="ascii")
        self.assertFalse(self.account.snapshot()["armed"])

    def test_verified_fresh_view_uses_actual_balances_only_until_any_block(self):
        self.live_locks()
        self.publish()
        view = self.account.voting_snapshot()
        self.assertTrue(view["armed"])
        self.assertFalse(view.get("reference_only"))
        self.assertEqual(view["cash"], 8.7)
        for changes in ({"pending": True}, {"halt_until": self.now + 120}, {"armed": 1},
                        {"authorized": False}, {"authorized": 1}, {"stale": ["example"]},
                        {"funded": False}, {"funded": 1}, {"pending": 0}):
            self.publish(**changes)
            self.assertFalse(self.account.snapshot()["armed"])
        self.publish()
        for flag in ("STOP", "DISARM"):
            (self.state / flag).touch()
            self.assertFalse(self.account.snapshot()["armed"])
            (self.state / flag).unlink()


class SessionTests(Sandbox, unittest.IsolatedAsyncioTestCase):
    async def test_monitor_only_rpc_failure_explains_that_no_order_was_sent(self):
        instance = self.session()
        instance.enabled_at = time.time()
        await instance.observe()
        instance.publish("Observing", available=True)
        def fail(*_):
            s.disarm(self.state)
            raise RpcError(SENSITIVE)
        self.rpc.balances.side_effect = fail
        with patch.object(instance, "next_order") as choose:
            await instance.run()
        choose.assert_not_called()
        view = read(self.state / "account-view.json")
        self.assertFalse(view["armed"])
        self.assertIn("Solana balance", view["message"])
        self.assertIn("No order sent on this check", view["message"])
        self.assertNotIn("Order blocked", view["message"])

    def test_notice_does_not_infer_no_submission_from_a_failed_check(self):
        for stage in ("refresh", "check", "submit"):
            msg = s._pause_notice(TimeoutError(SENSITIVE), stage, pending=True)
            self.assertIn("original transaction", msg)
            self.assertIn("locked", msg)
            self.assertNotIn(SENSITIVE, msg)
            self.assertNotIn("No order", msg)
        for stage in ("check", "submit"):
            msg = s._pause_notice(RpcError(SENSITIVE), stage, pending=False)
            self.assertNotIn("No order", msg)
            self.assertNotIn(SENSITIVE, msg)

    def test_only_known_balance_error_categories_are_published(self):
        for cause, text in (("Stale RPC data", "expired"),
                            ("Inconsistent balance slots", "out of sync"),
                            ("RPC call failed", "read failed"),
                            ("RPC HTTP request unsuccessful", "unavailable"),
                            ("Stale native balance slot", "out of date")):
            self.assertIn(text, s._pause_notice(RpcError(cause), "refresh", pending=False))
            self.assertNotIn(SENSITIVE, s._pause_notice(
                RpcError(cause + SENSITIVE), "refresh", pending=False))
        self.assertNotIn("Solana", s._pause_notice(TimeoutError(SENSITIVE), "refresh", pending=False))

    def test_session_closure_reports_only_category_and_receipt_warning(self):
        for cause, category in ((s.MonitorLost(SENSITIVE), "Scanner"),
                                (KeyboardInterrupt(), "Console"), (EOFError(), "Console"),
                                (None, "Local stop"), (s.Blocked(SENSITIVE), "safety check"),
                                (RuntimeError(SENSITIVE), "error")):
            with self.subTest(category=category):
                msg = s._close_notice(cause, enabled=True, pending=True)
                self.assertIn(category, msg)
                self.assertIn("No further swaps", msg)
                self.assertIn("needs confirmation", msg)
                self.assertNotIn(SENSITIVE, msg)
        msg = s._close_notice(s.Blocked(SENSITIVE), enabled=False, pending=False)
        self.assertIn("Authorization did not complete", msg)
        self.assertNotIn("needs confirmation", msg)
        self.assertNotIn(SENSITIVE, msg)

    def test_monitor_categories_use_only_public_messages(self):
        for code, label in (("guardian_read", "guardian status"),
                            ("supervisor_read", "supervisor status"),
                            ("state", "running state"),
                            ("guardian_time", "guardian heartbeat"),
                            ("supervisor_time", "supervisor heartbeat"),
                            ("ownership", "process locks"),
                            ("restart", "identity changed"),
                            (SENSITIVE, "connection changed"), ([], "connection changed")):
            notice = s._close_notice(s.MonitorLost(SENSITIVE, category=code),
                                     enabled=True, pending=False)
            self.assertIn(label, notice)
            self.assertNotIn(SENSITIVE, notice)
            self.assertIn("No further swaps", notice)
            self.assertNotIn("needs confirmation", notice)

    async def test_read_only_balance_check_never_starts_execution(self):
        self.provision()
        async def balance(owner):
            self.assertEqual(owner, OWNER)
            self.assertFalse(locked(self.state / "active.lock"))
            self.assertFalse(locked(self.state / "execution.lock"))
            return self.balance
        self.rpc.balances.side_effect = balance
        with patch.object(s, "Session") as session:
            await s.operate(self.state, "balance")
            session.assert_not_called()
        self.rpc.mainnet.assert_awaited_once()
        self.rpc.balances.assert_awaited_once_with(OWNER)
        self.question.assert_not_called()
        self.assertIn(OWNER, self.out.getvalue())
        self.assertFalse((self.state / "account-view.json").exists())

    async def test_wrong_network_and_busy_wallet_rejected_before_arm(self):
        self.provision()
        with exclusive(self.root / "session.lock"), self.assertRaises(RuntimeError):
            await s.operate(self.state, "arm")
        self.unseal.assert_not_called()
        self.rpc.mainnet.return_value = False
        with self.assertRaises(s.Blocked):
            await s.operate(self.state, "arm")
        self.rpc.balances.assert_not_called()
        self.question.assert_not_called()
        self.assertFalse(locked(self.root / "session.lock"))

    async def test_unfunded_or_oversized_wallet_never_reaches_consent(self):
        self.provision()
        with self.monitor(), patch.object(s, "local_consent") as consent:
            for usdc, lamports in [(0, 0), (8_500_000, 1_050_000), (9_000_000, 9_999_999),
                                   (9_000_001, 10_000_000), (9_000_000, 10_000_001),
                                   (500_000_000, 10_000_000), (7_499_999, 10_000_000)]:
                self.balance.update(usdc=usdc, lamports=lamports)
                with self.assertRaises((s.Blocked, ValueError)):
                    await s.operate(self.state, "arm")
                self.assertFalse(read(self.state / "account-view.json").get("armed"))
                self.assertFalse(locked(self.state / "execution.lock"))
            consent.assert_not_called()

    async def test_whole_wallet_cap_uses_nominal_and_usd_value_before_prompt(self):
        self.provision()
        with self.monitor(), patch.object(s, "local_consent") as consent:
            for cash, fx in ((9_000_001, .995), (9_000_000, 1.005)):
                self.balance.update(usdc=cash)
                self.rates.return_value = (100, fx)
                with self.assertRaisesRegex(s.Blocked, r"\$10\.00 total"):
                    await s.operate(self.state, "arm")
                self.assertTrue(s.stop_requested(self.state))
                self.assertFalse((self.root / "book.json").exists())
                self.assertFalse(WatchAccount(self.state).snapshot()["armed"])
            consent.assert_not_called()

    async def test_cancelled_consent_keeps_account_automatically_disarmed(self):
        self.provision()
        with self.monitor(), \
             patch.object(s, "local_consent", side_effect=s.Blocked("Cancelled")), \
             patch.object(s.Session, "run") as run:
            with self.assertRaises(s.Blocked):
                await s.operate(self.state, "arm")
            run.assert_not_called()
        self.assertFalse(read(self.state / "account-view.json")["armed"])
        self.assertFalse(locked(self.state / "active.lock"))
        self.assertFalse((self.root / "book.json").exists())
        self.assertFalse((self.root / "book.json.created").exists())

    async def test_initial_funding_change_requires_fresh_confirmation(self):
        self.provision()
        def alter(*_):
            self.balance.update(slot=2, usdc=8_900_000)
        with self.monitor(), patch.object(s, "check_scanner"), \
             patch.object(s, "local_consent", side_effect=alter), \
             patch.object(s.Session, "run") as run:
            with self.assertRaisesRegex(s.Blocked, "funding changed"):
                await s.operate(self.state, "arm")
            run.assert_not_called()
        self.assertFalse((self.root / "book.json").exists())
        self.assertFalse(locked(self.state / "active.lock"))

    async def test_prior_outflow_and_surplus_are_visible_before_authorization(self):
        self.provision()
        instance = self.session()
        await instance.observe()
        self.balance.update(usdc=8_500_000, slot=2)
        before = await instance.observe()
        self.assertEqual(before["external_debits_usd"], .50)
        self.balance.update(usdc=8_900_000, slot=3)
        def inspect(*_):
            text = self.out.getvalue()
            self.assertIn("8.900000 USDC", text)
            self.assertIn("8.500000 USDC", text)
            self.assertIn("Outside budget       0.400000 USDC", text)
            self.assertIn("External reductions  $0.50", text)
            raise s.Blocked("User cancelled after review")
        with self.monitor(), patch.object(s, "local_consent", side_effect=inspect), \
             self.assertRaisesRegex(s.Blocked, "User cancelled"):
            await s.operate(self.state, "arm")
        view = read(self.state / "account-view.json")
        self.assertEqual(view["cash"], 8.5)
        self.assertEqual(view["trading_pnl"], 0)
        self.assertEqual(view["external_debits_usd"], .5)
        self.assertFalse(view["authorized"])

    async def test_returning_user_must_recheck_wallet_changed_during_consent(self):
        self.provision()
        await self.session().observe()
        before = self.session().book.snapshot()
        def change(*_):
            self.balance.update(usdc=8_600_000, slot=2)
            return True
        with self.monitor(), patch.object(s, "local_consent", side_effect=change), \
             patch.object(s.Session, "run") as run, self.assertRaisesRegex(s.Blocked, "funding changed"):
            await s.operate(self.state, "arm")
        self.assertTrue(s.stop_requested(self.state))
        self.assertEqual(read(self.state / "account-view.json")["cash"], 9)
        run.assert_not_called()
        after = self.session().book.snapshot()
        self.assertEqual(after["cash"], before["cash"])
        self.assertEqual(after["external_debits_usd"], 0)

    async def test_reallocation_cannot_initialize_a_ledger(self):
        self.provision()
        with self.assertRaisesRegex(s.Blocked, "no established gas reserve"):
            await s.operate(self.state, "gas")
        self.question.assert_not_called()
        self.assertFalse((self.root / "book.json").exists())

    async def test_run_cannot_bypass_consent_or_stop(self):
        instance = self.session()
        with patch.object(instance, "tick") as tick:
            with self.assertRaises(s.Blocked):
                await instance.run()
            instance.enabled_at = time.time()
            for path in ("DISARM", "STOP"):
                (self.state / path).touch()
                await instance.run()
                (self.state / path).unlink()
            tick.assert_not_called()

    async def test_inactive_supervisor_prevents_consent_even_when_wallet_was_verified(self):
        self.provision()
        with patch.object(s, "local_consent") as consent, self.assertRaises(s.Blocked):
            await s.operate(self.state, "arm")
        consent.assert_not_called()
        self.rpc.balances.assert_not_called()
        self.assertFalse(locked(self.state / "active.lock"))

    async def test_missing_guardian_cannot_unlock_even_with_legacy_supervisor_lock(self):
        self.provision()
        with exclusive(self.state / "supervisor.lock"), self.assertRaises(s.Blocked):
            await s.operate(self.state, "arm")
        self.assertTrue(s.stop_requested(self.state))
        self.unseal.assert_not_called()
        self.question.assert_not_called()

    async def test_stop_arriving_during_unlock_is_never_consumed_as_an_old_stop(self):
        self.provision()
        def revoke(*args):
            s.disarm(self.state)
            return self.signer
        self.unseal.side_effect = revoke
        with self.monitor(), patch.object(s, "local_consent") as consent, self.assertRaises(s.Blocked):
            await s.operate(self.state, "arm")
        self.assertTrue(s.stop_requested(self.state))
        consent.assert_not_called()
        self.assertFalse((self.root / "book.json").exists())

    async def test_monitor_replacement_before_login_completion_permanently_revokes_session(self):
        self.provision()
        def replace_run(*args):
            path = self.state / "supervisor.json"
            write(path, read(path) | {"run_id": "restarted"})
            return self.signer
        self.unseal.side_effect = replace_run
        with self.monitor(), patch.object(s, "local_consent") as consent, self.assertRaises(s.MonitorLost):
            await s.operate(self.state, "arm")
        self.assertTrue(s.stop_requested(self.state))
        consent.assert_not_called()
        self.assertFalse((self.root / "book.json").exists())

    async def test_stop_exception_applies_to_one_session_and_exception_restores_disarm(self):
        self.provision()
        async def interrupted(instance):
            self.assertTrue(instance.book.protective_stops)
            instance.publish("Ready", available=True)
            self.assertEqual(read(self.state / "account-view.json")["halt_policy"], "protective_stops")
            raise KeyboardInterrupt()
        with self.monitor(), patch.object(s, "local_consent", return_value=True), \
             patch.object(s.Session, "run", new=interrupted), self.assertRaises(KeyboardInterrupt):
            await s.operate(self.state, "arm")
        self.assertTrue(s.stop_requested(self.state))
        self.assertFalse(locked(self.state / "active.lock"))
        self.assertFalse(self.session().book.protective_stops)
        view = read(self.state / "account-view.json")
        self.assertFalse(view["authorized"] or view["armed"] or view["protective_stops_active"])
        self.assertEqual(view["halt_policy"], "freeze_all")

    async def test_authorization_lock_only_during_foreground_session(self):
        self.provision()
        state = self.state
        def agree(owner, path):
            self.assertEqual((owner, path), (OWNER, state))
            self.assertTrue(locked(state / "execution.lock"))
            self.assertFalse(locked(state / "active.lock"))
            self.assertFalse(WatchAccount(state).snapshot()["armed"])
        async def observe_session(instance):
            self.assertTrue(locked(state / "active.lock"))
            instance.publish("Authorized", available=True)
            view = WatchAccount(state).snapshot()
            self.assertTrue(view["armed"] and view["authorized"])
            self.assertEqual((view["budget"], view["equity"], view["cash"]), (10, 10, 9))
            s.disarm(state)
            self.assertFalse(WatchAccount(state).snapshot()["armed"])
        with self.monitor(), patch.object(s, "check_scanner"), \
             patch.object(s, "local_consent", side_effect=agree) as consent, \
             patch.object(s.Session, "run", new=observe_session):
            await s.operate(state, "arm")
            consent.assert_called_once()
        self.assertFalse(locked(state / "active.lock"))
        self.assertFalse(locked(state / "execution.lock"))
        self.assertFalse(read(state / "account-view.json")["armed"])

    async def test_cross_installation_stop_during_consent_denies_the_session(self):
        self.provision()
        def concurrent_stop(*_):
            s.disarm(self.base / "second-observer")
        with self.monitor(), \
             patch.object(s, "local_consent", side_effect=concurrent_stop), \
             patch.object(s.Session, "run") as run:
            with self.assertRaises(s.Blocked):
                await s.operate(self.state, "arm")
            run.assert_not_called()
        self.assertTrue(s.stop_requested(self.root))
        self.assertFalse(read(self.state / "account-view.json")["armed"])

    async def test_only_new_scans_after_authorization_are_eligible_even_once(self):
        now = time.time()
        instance = self.session()
        instance.enabled_at = now - 1
        status = {"run_id": "test", "cycle": 1, "phase": "watching", "scans": [
            {"yes": 12, "mint": "rejected", "approved": False},
            {"yes": 10, "mint": "qualified", "approved": True}]}
        with patch.object(s, "check_scanner"), patch.object(s, "entry_for", return_value="review") as entry:
            write(self.state / "status.json", {**status, "at": now - 2})
            self.assertIsNone(await instance.next_order(now))
            write(self.state / "status.json", {**status, "at": now, "cycle": 2})
            self.assertEqual(await instance.next_order(now), "review")
            self.assertIsNone(await instance.next_order(now))
            entry.assert_awaited_once()
            self.assertEqual(entry.await_args.args[2], "qualified")

    async def test_pending_signature_blocks_marking_and_new_orders_until_resolved(self):
        instance = self.session()
        instance.enabled_at = time.time()
        instance.journal.data["pending"] = {"at": time.time()}
        instance.journal.reconcile = AsyncMock(return_value="pending")
        with self.assertRaises(s.Blocked):
            await instance.observe()
        await instance.tick()
        instance.journal.reconcile.assert_awaited_once()
        view = read(self.state / "account-view.json")
        self.assertTrue(view["pending"])
        self.assertFalse(view["armed"])
        instance.journal.data["pending"]["at"] -= 181
        with self.assertRaises(s.Blocked):
            await instance.tick()
        self.rpc.balances.assert_not_called()

    async def test_only_validated_expiry_checked_and_never_implicitly_cleared(self):
        self.provision()
        with patch.object(s, "Session") as factory:
            instance = factory.return_value
            instance.journal.pending = {"signature": "public-test-signature"}
            instance.journal.reconcile = AsyncMock(return_value="pending")
            instance.journal.resolve_expired = AsyncMock(return_value="expired")
            self.answer("yes")
            with self.assertRaises(s.Blocked):
                await s.operate(self.state, "reconcile")
            instance.journal.resolve_expired.assert_not_called()
            self.answer("CHECK EXPIRY")
            await s.operate(self.state, "reconcile")
            instance.journal.resolve_expired.assert_awaited_once_with(self.rpc)
            instance.run.assert_not_called()
            instance.observe.assert_not_called()

    async def test_pending_outage_stops_retries_beyond_180_seconds_without_releasing_order(self):
        for cause in (RpcError, TimeoutError, s.httpx.ReadError):
            with self.subTest(cause=cause):
                instance = self.session()
                start = instance.enabled_at = time.time()
                pending = {"at": start, "signature": "offline"}
                instance.journal.data["pending"] = pending
                clock = SimpleNamespace(time=Mock(return_value=start + 180),
                                        monotonic=Mock(side_effect=[0, 0, 5, 6]))
                def unavailable(*args):
                    if instance.journal.reconcile.await_count == 2:
                        clock.time.return_value = start + 181
                    raise cause("unavailable")
                instance.journal.reconcile = AsyncMock(side_effect=unavailable)
                with patch.object(s, "time", clock), patch.object(instance, "publish"), \
                     self.assertRaisesRegex(s.Blocked, "Unresolved transaction"):
                    await instance.run()
                self.assertEqual(instance.journal.reconcile.await_count, 2)
                self.assertEqual(instance.journal.pending, {"at": start, "signature": "offline"})
                self.rpc.balances.assert_not_called()

    async def test_frozen_or_backwards_clock_cannot_extend_pending_polling(self):
        instance = self.session()
        start = time.time()
        instance.journal.data["pending"] = {"at": start, "signature": "offline"}
        clock = SimpleNamespace(time=Mock(return_value=start + 179), monotonic=Mock(return_value=1))
        with patch.object(s, "time", clock):
            self.assertTrue(instance._pending_recent())
            clock.time.return_value = start - 1
            self.assertFalse(instance._pending_recent())
            clock.time.return_value = start + 179
            clock.monotonic.return_value = 2
            self.assertTrue(instance._pending_recent())
            clock.monotonic.return_value = 2.001
            self.assertFalse(instance._pending_recent())
        self.assertEqual(instance.journal.pending["signature"], "offline")

    async def test_failed_signature_does_not_retry(self):
        instance = self.session()
        instance.enabled_at = time.time()
        instance.journal.data["pending"] = {"at": time.time()}
        instance.journal.reconcile = AsyncMock(return_value="failed")
        with self.assertRaises(s.Blocked):
            await instance.tick()
        self.rpc.balances.assert_not_called()

    async def test_untrusted_or_unusable_marks_ignored(self):
        now = time.time()
        batch = SimpleNamespace(source="live", marks={"token": 1.1},
                                depths={"token": 25_000}, quote_times={"token": now - 1})
        self.assertEqual(s._mark_prices(batch, now), batch.marks)
        for changes in ({"source": "mock"}, {"quote_times": {}}, {"quote_times": {"token": now - 31}},
                        {"depths": {"token": 0}}, {"marks": {"token": float("nan")}}):
            self.assertEqual(s._mark_prices(SimpleNamespace(**(vars(batch) | changes)), now), {})

    async def test_feed_failure_disables_execution_and_does_not_leak_provider_details(self):
        instance = self.session()
        instance.enabled_at = time.time()
        await instance.observe()
        instance.publish("Observing", available=True)
        def fail(*_):
            s.disarm(self.state)
            raise RuntimeError(SENSITIVE)
        self.rpc.balances.side_effect = fail
        await instance.run()
        self.assertFalse(read(self.state / "account-view.json")["armed"])

    async def test_no_consent_stale_or_stopped_session_cannot_recheck_orders(self):
        instance = self.session()
        order = SimpleNamespace(buy=True, mint="synthetic")
        with self.assertRaises(s.Blocked):
            await instance.recheck(order)
        instance.enabled_at = time.time()
        instance.observed = time.time() - 31
        with self.assertRaises(s.Blocked):
            await instance.recheck(order)
        instance.observed = time.time()
        with patch.object(s, "entry_for") as entry:
            (self.root / "DISARM").touch()
            with self.assertRaises(s.Blocked):
                await instance.recheck(order)
            entry.assert_not_called()
            (self.root / "DISARM").unlink()
        s.disarm(self.state)
        with self.assertRaises(s.Blocked):
            await instance.recheck(order)

    async def test_equity_freeze_never_prepares_an_entry_or_exit(self):
        instance = self.session()
        instance.enabled_at = time.time()
        await instance.observe()
        self.balance.update(usdc=7_000_000, slot=2)
        with patch.object(instance, "next_order") as order:
            await instance.tick()
            order.assert_not_called()
        view = read(self.state / "account-view.json")
        self.assertGreater(view["halt_until"], time.time())
        self.assertFalse(view["armed"])

    async def test_stop_only_tick_rechecks_a_fresh_stop_and_keeps_entries_blocked(self):
        instance = self.session()
        instance.enabled_at = time.time() - 3
        instance.book.protective_stops = True
        self.balance.update(usdc=8 * MICRO, slot=9)
        await instance.observe()
        instance.book.apply("prior", "A", "A", "BUY", receipt(-800_000, 800_000), time.time())
        self.balance.update(usdc=7_200_000, slot=11, tokens={"A": {"raw": 800_000, "decimals": 6}})
        mark = .30

        async def quotes(mints):
            self.assertEqual(mints, ["A"])
            return SimpleNamespace(source="live", marks={"A": mark}, depths={"A": 50_000},
                                   quote_times={"A": time.time()})

        async def check(client, rpc, feeds, book, order, funds, rate):
            self.assertEqual((order.mint, order.action, order.raw), ("A", "HARD_STOP", 800_000))
            self.assertEqual(funds["tokens"]["A"]["raw"], order.raw)
            return SimpleNamespace(reference_at=time.time(), reference_usd=mark,
                                   minimum=220_000, prepared=SimpleNamespace(fee=5000, rent=0))

        async def inert_submission(rpc, book, journal, signer, order, checked, balances, recheck):
            self.assertFalse(journal.pending)
            self.assertFalse(book.can_enter("B", .5, time.time()))
            await recheck(order)
            view = read(self.state / "account-view.json")
            self.assertEqual(view["halt_policy"], "protective_stops")
            self.assertTrue(view["halt_until"] and view["authorized"] and view["protective_stops_active"])
            self.assertFalse(view["armed"])

        instance.feeds.reprice = quotes
        with self.monitor(), patch.object(s, "entry_for") as entry, \
             patch.object(s, "check_order", side_effect=check) as checked, \
             patch.object(s, "submit", side_effect=inert_submission) as submit:
            s._retire_prior_stop(self.state)
            instance.monitor = s.monitor_identity(self.state)
            await instance.tick()
            # A later profitable mark during the existing halt cannot prompt
            # another sale, even when the public scan reports an approval.
            mark = 1.40
            self.balance["slot"] += 1
            status = read(self.state / "status.json")
            write(self.state / "status.json", status | dict(at=time.time(), cycle=8, phase="watching",
                                                          scans=[dict(yes=12, mint="B", approved=True)]))
            await instance.tick()
            checked.assert_awaited_once()
            submit.assert_awaited_once()
            entry.assert_not_called()
            self.assertTrue(read(self.state / "account-view.json")["protective_stops_active"])
            s.disarm(self.state)
            with self.assertRaises(s.Blocked):
                await instance.tick()

    async def test_guardian_replacement_during_vote_recheck_cannot_retain_authority(self):
        instance = self.session()
        instance.enabled_at = instance.observed = time.time()
        buy = SimpleNamespace(buy=True, mint="token")

        async def replace_generation(*args, **kwargs):
            guard = self.state / "guardian.json"
            pulse = self.state / "supervisor.json"
            write(guard, read(guard) | {"guardian_id": "cd" * 16})
            write(pulse, read(pulse) | {"guardian_id": "cd" * 16})
            return buy

        with self.monitor(), patch.object(s, "entry_for", side_effect=replace_generation):
            s._retire_prior_stop(self.state)
            instance.monitor = s.monitor_identity(self.state)
            with self.assertRaises(s.MonitorLost):
                await instance.recheck(buy)
            with self.assertRaises(s.MonitorLost):
                await instance.run()
            self.rpc.balances.assert_not_called()

    async def test_aged_original_price_cancels_a_stop_even_when_new_quote_is_available(self):
        instance = self.session()
        instance.enabled_at = instance.observed = time.time()
        instance.quote_times = {"asset": time.time() - 31}
        order = SimpleNamespace(buy=False, mint="asset", raw=10, action="HARD_STOP")
        with patch.object(s, "check_scanner"), patch.object(s, "exit_for", return_value=order):
            with self.assertRaisesRegex(s.Blocked, "original exit price"):
                await instance.recheck(order)

    async def test_stop_priority_after_fill_and_rotation_if_unquotable(self):
        instance = self.session()
        exits = [{"mint": mint, "raw": 2, "action": action} for mint, action in (
            ("A", "HARD_STOP"), ("B", "TRAILING_STOP"), ("C", "TAKE_PROFIT_1"))]
        with patch.object(s, "check_scanner"), patch.object(instance.book, "exits", return_value=exits), \
             patch.object(s, "exit_for", side_effect=lambda book, item, now: item["mint"]):
            self.assertEqual(await instance.next_order(1), "A")
            exits.pop(0)
            self.assertEqual(await instance.next_order(2), "B")
            self.assertEqual(await instance.next_order(3), "C")
            self.assertEqual(await instance.next_order(4), "B")
            exits.insert(0, {"mint": "D", "raw": 5, "action": "HARD_STOP"})
            self.assertEqual(await instance.next_order(5), "D")

    async def test_flickering_quotes_cannot_starve_a_visible_stop(self):
        a, b, c = [dict(mint=name, action="HARD_STOP", raw=2) for name in "ABC"]
        profit = dict(c, action="TAKE_PROFIT_1", raw=1)
        for batches, expected in (
            ([[a, b, profit], [a, b]], ["A", "B"]),
            ([[a], [a, b, c], [a], [a, b, c]], ["A", "B", "A", "C"]),
        ):
            instance = self.session()
            with patch.object(s, "check_scanner"), patch.object(instance.book, "exits", side_effect=batches), \
                 patch.object(s, "exit_for", side_effect=lambda book, item, now: item["mint"]):
                self.assertEqual([await instance.next_order(t) for t in range(len(batches))], expected)

    async def test_unrelated_fill_keeps_rotation_for_other_stops(self):
        instance = self.session()
        instance.enabled_at = time.time()
        exits = [dict(mint=name, action="HARD_STOP", raw=2) for name in "AB"]
        with patch.object(s, "check_scanner"), patch.object(instance.book, "exits", return_value=exits), \
             patch.object(s, "exit_for", side_effect=lambda book, item, now: item["mint"]):
            self.assertEqual(await instance.next_order(1), "A")
            instance.journal.data["pending"] = {"at": time.time(), "intent": {"mint": "C"}}
            with patch.object(instance.journal, "reconcile", return_value="finalized"), \
                 patch.object(instance, "observe", side_effect=s.Blocked("end fixture")), \
                 self.assertRaisesRegex(s.Blocked, "end fixture"):
                await instance.tick()
            self.assertEqual(await instance.next_order(2), "B")

    async def test_entry_rechecks_source_timestamps_after_preflight(self):
        instance = self.session()
        await instance.observe()
        now = time.time()
        instance.enabled_at, instance.observed = now - 2, now
        instance.quote_times = {"held": now - 29}
        order = SimpleNamespace(buy=True, mint="next")
        with patch.object(instance.book, "held", return_value=["held"]), \
             patch.object(s, "entry_for", return_value=order):
            await instance.recheck(order)
            with patch.object(s.time, "time", return_value=now + 2):
                with self.assertRaisesRegex(s.Blocked, "fresh market price"):
                    await instance.recheck(order)
            instance.quote_times.clear()
            with self.assertRaisesRegex(s.Blocked, "fresh market price"):
                await instance.recheck(order)

    async def test_repeated_slot_and_ballot_expire_while_voting_even_with_a_new_wallet_read(self):
        instance = self.session()
        clock = SimpleNamespace(time=Mock(return_value=time.time()))
        order = SimpleNamespace(buy=True, mint="next")
        with patch.object(s, "time", clock):
            instance.enabled_at = start = clock.time()
            await instance.observe()
            clock.time.return_value = start + 29
            await instance.observe()
            self.assertEqual(instance.book.slot_at, start)
            self.assertEqual(instance.observed, start + 29)
            async def simulate_vote(*args, ages, **kwargs):
                clock.time.return_value = finish
                ages.append((start - 89, 120))
                return order
            with patch.object(s, "entry_for", side_effect=simulate_vote):
                finish = start + 30
                self.assertIn((start, 30), await instance.recheck(order))
                finish = start + 30.001
                with self.assertRaisesRegex(s.Blocked, "evidence expired"):
                    await instance.recheck(order)
                self.balance["slot"] += 1
                await instance.observe()
                finish = start + 31.001
                with self.assertRaisesRegex(s.Blocked, "evidence expired"):
                    await instance.recheck(order)

    async def test_exit_trigger_receives_the_original_usd_price(self):
        for rate, mark, action in ((1.0024, .595, "HARD_STOP"), (.9951, .996, "TAKE_PROFIT_1")):
            instance = self.session()
            instance.enabled_at = instance.observed = time.time()
            instance.usdc = rate
            instance.quote_times = {"A": instance.observed}
            order = SimpleNamespace(buy=False, mint="A", raw=1, action=action)
            checked = SimpleNamespace(reference=mark / rate, reference_usd=mark, reference_at=instance.observed,
                                      minimum=1, prepared=SimpleNamespace(fee=5000, rent=0))
            self.assertNotEqual(checked.reference * rate, mark)
            with self.subTest(rate=rate), patch.object(instance, "observe", return_value={"funded": True, "halt_until": 0}), \
                 patch.object(instance, "next_order", return_value=order), \
                 patch.object(instance.book, "exit_still_valid", return_value=True) as verify, \
                 patch.object(s, "check_order", new=AsyncMock(return_value=checked)), \
                 patch.object(s, "submit", new=AsyncMock()) as submit:
                await instance.tick()
                self.assertEqual(verify.call_args.args[1], mark)
                submit.assert_awaited_once()

    async def test_unrelated_stale_price_does_not_prevent_exit_recheck(self):
        instance = self.session()
        await instance.observe()
        instance._reservation = ((), time.time() - 60, 1000)
        instance.enabled_at = instance.observed = time.time()
        instance.quote_times = {"sell": time.time() - 1, "other": time.time() - 100}
        order = SimpleNamespace(buy=False, mint="sell", raw=10, action="HARD_STOP")
        with patch.object(instance.book, "held", return_value=["sell", "other"]), \
             patch.object(s, "check_scanner"), patch.object(s, "exit_for", return_value=order):
            await instance.recheck(order)


if __name__ == "__main__":
    unittest.main()
