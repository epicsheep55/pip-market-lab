"""Offline tests for separately authorized direct-message contributions."""
from __future__ import annotations

import asyncio
import io
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from data import social_access as access, tg_member_setup as setup
from data import tg_guest_setup as guest, tg_stream as tg


TOKEN = "123456:" + "A" * 35
PUBLIC = {"ENABLE_TELEGRAM_PUBLIC": "true", "TELEGRAM_BOT_TOKEN": TOKEN}
MEMBER = {**PUBLIC, "ENABLE_TELEGRAM_BOT": "true", "ENABLE_TELEGRAM_MEMBER": "true",
          "TELEGRAM_CONSENT_CONFIRMED": "true"}
DIRECT = {**MEMBER, "ENABLE_TELEGRAM_DIRECT": "true"}
GUEST = {**PUBLIC, "ENABLE_TELEGRAM_BOT": "true", "ENABLE_TELEGRAM_GUEST": "true",
         "TELEGRAM_CONSENT_CONFIRMED": "true"}
MODE = "telegram-member-direct-v1"


class DirectSetup(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.saved = MEMBER.copy()
        self.env = {}
        self.me = dict(id=123456, is_bot=True, username="TestPipBot", can_join_groups=True,
                       can_read_all_group_messages=False, supports_guest_queries=False,
                       can_connect_to_business=False, has_main_web_app=False)
        self.hook = {"url": "", "pending_update_count": 0}
        self.calls = []
        self.enterContext(patch.object(guest, "os", SimpleNamespace(getenv=self.env.get)))
        self.guard = self.enterContext(patch.object(access, "_guard", return_value=nullcontext()))
        self.reader = self.enterContext(patch.object(access, "_read", side_effect=self.read))
        self.writer = self.enterContext(patch.object(access, "_save", side_effect=self.save))
        self.transport = self.enterContext(patch.object(tg, "_transport", return_value=AsyncMock()))
        self.api = self.enterContext(patch.object(tg, "_api", side_effect=self.answer))

    def read(self, provider):
        self.assertEqual(provider, "telegram")
        return dict(self.saved)

    def save(self, provider, record):
        self.assertEqual(provider, "telegram")
        self.assertEqual(record["access"], TOKEN)
        self.assertEqual(record["groups"], "")
        self.calls.append(record["mode"])
        self.saved = access._settings(provider, record)

    def answer(self, transport, token, method):
        self.assertEqual(token, TOKEN)
        self.calls.append(method)
        return {"getMe": self.me, "getWebhookInfo": self.hook}[method]

    async def change(self, enable, **options):
        out = io.StringIO()
        with redirect_stderr(out), redirect_stdout(out):
            result = await setup.configure_direct(enable, **options)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn(TOKEN, result)
        self.assertNotIn(self.me.get("username") or TOKEN, result)
        for call in self.api.await_args_list:
            self.assertIn(call.args[-1], ("getMe", "getWebhookInfo"))
            self.assertFalse(call.kwargs)
        return result

    async def test_direct_enrollment_idempotence_and_return_to_m(self):
        on_pending = Mock()
        self.assertEqual(await self.change(True, on_pending=on_pending), setup.DIRECT_ENABLED)
        self.assertEqual(self.calls, ["getMe", "getWebhookInfo", MODE])
        on_pending.assert_not_called()
        self.assertEqual(self.saved, DIRECT)
        self.guard.assert_called_once_with("telegram")
        self.assertEqual(await self.change(True), setup.DIRECT_ALREADY_ON)
        self.assertEqual(await setup.configure(True), setup.DIRECT_ACTIVE)
        self.assertEqual(self.saved, DIRECT)
        self.writer.assert_called_once()
        self.transport.reset_mock()
        self.env["ENABLE_TELEGRAM_EXPORT"] = "true"
        self.assertEqual(await self.change(False), setup.DIRECT_DISABLED)
        self.assertEqual(await self.change(False), setup.DIRECT_ALREADY_OFF)
        self.assertEqual(self.saved, MEMBER)
        self.transport.assert_not_called()

    async def test_stop_both_works_offline_with_direct_profile(self):
        self.saved = DIRECT.copy()
        self.env["ENABLE_TELEGRAM_DIRECT"] = "true"
        self.assertEqual(await setup.configure(False), setup.DISABLED)
        self.assertEqual(self.saved, PUBLIC)
        self.assertEqual(self.calls, ["telegram-public-v1"])
        self.transport.assert_not_called()

    async def test_nonempty_queue_warns_before_write_and_optional_abort(self):
        self.hook["pending_update_count"] = 423
        observer = Mock(return_value=False)
        self.assertEqual(await self.change(True, on_pending=observer), setup.DIRECT_CANCELLED)
        observer.assert_called_once_with(423)
        self.writer.assert_not_called()
        self.assertEqual(self.saved, MEMBER)
        self.calls.clear()
        self.assertEqual(await self.change(True, on_pending=self.calls.append), setup.DIRECT_ENABLED)
        self.assertEqual(self.calls, ["getMe", "getWebhookInfo", 423, MODE])
        self.assertEqual(self.saved, DIRECT)

    async def test_webhook_or_malformed_queue_refuses_without_save(self):
        for hook in ({}, {"url": "https://example.invalid", "pending_update_count": 0},
                     {"url": ""}, {"url": "", "pending_update_count": False},
                     {"url": "", "pending_update_count": -1}):
            self.hook = hook
            self.assertEqual(await self.change(True), setup.DIRECT_QUEUE)
        self.writer.assert_not_called()

    async def test_identity_privacy_and_bot_capabilities_strict(self):
        for field, value in (("id", 888888), ("id", 123456.0), ("is_bot", 1),
                             ("username", "x"), ("can_join_groups", False),
                             ("can_read_all_group_messages", True), ("has_main_web_app", 0),
                             ("can_connect_to_business", True), ("supports_guest_queries", True)):
            with self.subTest(field=field), patch.dict(self.me, {field: value}):
                self.assertEqual(await self.change(True), setup.UNVERIFIED)
        for field in tuple(self.me):
            with patch.dict(self.me):
                del self.me[field]
                self.assertEqual(await self.change(True), setup.UNVERIFIED)
        self.writer.assert_not_called()

    async def test_never_promotes_a_nonmember_profile_or_overrides_manual_settings(self):
        for flag in (0, 1, "", "true", None):
            self.assertEqual(await self.change(flag), setup.DIRECT_CONFLICT)
        for key in (*access._FIELDS["telegram"], "ENABLE_TELEGRAM_EXPORT"):
            with patch.dict(self.env, {key: "true"}):
                self.assertEqual(await self.change(True), setup.DIRECT_CONFLICT)
        for saved in (PUBLIC, GUEST, {**MEMBER, "TELEGRAM_CHAT_IDS": "-10023"},
                      {**DIRECT, "ENABLE_TELEGRAM_GUEST": "true"},
                      {**MEMBER, "ENABLE_TELEGRAM_DIRECT": "false"}):
            self.saved = saved.copy()
            for flag in (False, True):
                self.assertEqual(await self.change(flag), setup.DIRECT_CONFLICT)
        self.saved = DIRECT.copy()
        self.assertEqual(await guest.configure(True), guest.CONFLICT)
        self.assertEqual(await guest.configure(False), guest.CONFLICT)
        self.writer.assert_not_called()
        self.transport.assert_not_called()

    async def test_reject_busy_changed_or_missing_profile(self):
        self.guard.side_effect = setup.Busy(TOKEN)
        self.assertEqual(await self.change(True), setup.BUSY)
        self.guard.side_effect = None
        self.reader.side_effect = OSError(TOKEN)
        self.assertEqual(await self.change(True), setup.NO_PROFILE)
        self.reader.side_effect = [MEMBER, PUBLIC]
        self.assertEqual(await self.change(True), setup.CHANGED)
        self.transport.assert_not_called()
        self.reader.side_effect = [MEMBER, MEMBER, GUEST]
        self.assertEqual(await self.change(True), setup.CHANGED)
        self.writer.assert_not_called()

    async def test_recheck_after_observer_and_cancellation(self):
        self.hook["pending_update_count"] = 1
        self.assertEqual(await self.change(True, on_pending=lambda _: self.env.update(
            ENABLE_TELEGRAM_DIRECT="true")), setup.CHANGED)
        self.env.clear()
        self.api.side_effect = OSError(TOKEN)
        self.assertEqual(await self.change(True), setup.UNVERIFIED)
        self.api.side_effect = [self.me, asyncio.CancelledError()]
        with self.assertRaises(asyncio.CancelledError):
            await self.change(True)
        self.writer.assert_not_called()

    async def test_enable_rollback_restores_member_without_downgrading_other_profiles(self):
        self.writer.side_effect = None
        self.assertEqual(await self.change(True), setup.DIRECT_ROLLBACK)

        def uncertain(provider, record):
            self.save(provider, record)
            if self.saved == DIRECT:
                raise OSError(TOKEN)

        self.writer.side_effect = uncertain
        self.assertEqual(await self.change(True), setup.DIRECT_ROLLBACK)
        self.assertEqual(self.saved, MEMBER)
        self.assertEqual(self.calls[-2:], [MODE, "telegram-member-v1"])

        def replaced(*_):
            self.saved = PUBLIC.copy()
            raise OSError(TOKEN)

        self.writer.reset_mock()
        self.writer.side_effect = replaced
        self.assertEqual(await self.change(True), setup.LOCAL_FAILED)
        self.assertEqual(self.saved, PUBLIC)
        self.writer.assert_called_once()

    async def test_disable_never_restores_expanded_profile_on_failure(self):
        self.saved = DIRECT.copy()
        self.writer.side_effect = OSError(TOKEN)
        self.assertEqual(await self.change(False), setup.LOCAL_FAILED)
        self.writer.assert_called_once()
        self.assertEqual(self.writer.call_args.args[1]["mode"], "telegram-member-v1")
        self.transport.assert_not_called()

    async def test_notice_only_for_combined_profile_with_valid_webhook_and_identity(self):
        self.assertNotIn("privately to @", await setup.instructions())
        self.saved = DIRECT.copy()
        text = await setup.instructions()
        self.assertIn("privately to @TestPipBot", text)
        self.assertIn("/pipshare@TestPipBot I consent to live trading analysis <mint> <comment>", text)
        self.assertIn("/pipforget@TestPipBot", text)
        for term in ("real money", "ten minutes", "ten independent", "keyed fingerprints",
                     "Telegram", "Aggregate", "clear", "withdraw", "enrolled public group",
                     "both samples"):
            self.assertIn(term, text)
        self.assertNotIn(TOKEN, text)
        self.hook["url"] = "https://example.invalid"
        self.assertEqual(await setup.instructions(), setup.NO_GUIDE)
        self.writer.assert_not_called()
        self.assertEqual(self.calls, ["getMe", "getMe", "getWebhookInfo", "getMe", "getWebhookInfo"])


class DirectStorageAndConsole(unittest.TestCase):
    def test_local_guide_filters_old_and_unrelated_addresses(self):
        from solders.pubkey import Pubkey

        address = str(Pubkey.new_unique())
        live = dict(source="live", cycle=81, roster="flip12-v1", at=390,
                    tg_source="Direct opt-ins", mint=address, wallet="secret",
                    symbol="untrusted", tg_window=dict(seconds=53, previous=0, current=1))
        state = dict(mode="live", paper=False, phase="watching", cycle=81, at=400, scans=[live,live])
        message = setup._recent_mints(state, 405)
        self.assertEqual(message.count(address), 1)
        self.assertIn("Never send funds", message)
        for value in ("secret", "untrusted", "group", "sender"):
            self.assertNotIn(value, message)
        for override in (dict(paper=True),dict(phase="stopped"),dict(at=406),dict(cycle=82),dict(scans=[None])):
            self.assertFalse(setup._recent_mints(state|override,405))
        for change in (dict(at=401),dict(at=340),dict(tg_source="Verified group"),dict(mint=address+"\n"),
                       dict(source="mock"),dict(mint="1"*32),dict(tg_window={}),dict(cycle=True)):
            self.assertFalse(setup._recent_mints(state|dict(scans=[live|change]),405))

    def test_saved_record_uses_verified_protection_before_replacement(self):
        record = setup._direct_record(TOKEN)
        plain, sealed = access._encode(record), b"synthetic protected payload"
        fake = Mock()
        with (patch.object(access, "_file", return_value=fake),
              patch.object(access, "_atomic") as write,
              patch.object(access, "_dpapi", side_effect=[sealed, b"wrong", sealed, plain]) as protect):
            with self.assertRaises(ValueError):
                access._save("telegram", record)
            write.assert_not_called()
            access._save("telegram", record)
            write.assert_called_once_with(fake, sealed)
            self.assertEqual(protect.call_args_list[-2].args, (plain,))
            protect.assert_called_with(sealed, decrypt=True)

    def test_manual_direct_flag_cannot_expand_or_merge_saved_permissions(self):
        env = {"ENABLE_TELEGRAM_DIRECT": "true"}
        with (patch.object(access, "_read", return_value=MEMBER) as read,
              patch.object(access, "_managed", {}),
              patch.object(access, "os", SimpleNamespace(environ=env))):
            access._refresh("telegram")
            read.assert_not_called()
            self.assertEqual(env, {"ENABLE_TELEGRAM_DIRECT": "true"})
            env.clear()
            access._refresh("telegram")
            self.assertEqual(env, MEMBER)
            env["ENABLE_TELEGRAM_DIRECT"] = "true"
            access._refresh("telegram")
            self.assertEqual(env, {"ENABLE_TELEGRAM_DIRECT": "true"})

    def test_only_exact_profile_enables_direct_and_generation_clears_after_change(self):
        record = setup._direct_record(TOKEN)
        self.assertEqual(record, {"mode": MODE, "access": TOKEN, "groups": ""})
        self.assertEqual(access._settings("telegram", record), DIRECT)
        for invalid in ({**record, "mode": "telegram-direct-v1"}, {**record, "groups": "-10023"},
                        {**record, "ENABLE_TELEGRAM_DIRECT": "true"}, {**record, "access": ""}):
            with self.assertRaises(ValueError):
                access._settings("telegram", invalid)
        for ordinary in (guest._record(TOKEN, True), setup._record(TOKEN, True),
                         setup._record(TOKEN, False),
                         {**record, "mode": "telegram-consent-v1", "groups": "-10001"}):
            self.assertNotIn("ENABLE_TELEGRAM_DIRECT", access._settings("telegram", ordinary))
        env = {}
        fake = Mock()
        fake.open.return_value = nullcontext(fake)
        fake.read.side_effect = [b"one", b"two", b"three", b"four"]
        with (patch.object(access, "_file", return_value=fake),
              patch.object(access, "_managed", {}),
              patch.object(access, "os", SimpleNamespace(environ=env)),
              patch.object(access, "_dpapi", side_effect=[
                  access._encode(record), access._encode(setup._record(TOKEN, True)),
                  access._encode(record), access._encode(setup._record(TOKEN, False))])):
            access._refresh("telegram")
            generation = env["PIP_GUEST_GENERATION"]
            self.assertEqual(env, {**DIRECT, "PIP_GUEST_GENERATION": generation})
            access._refresh("telegram")
            self.assertNotIn("ENABLE_TELEGRAM_DIRECT", env)
            access._refresh("telegram")
            self.assertNotEqual(env["PIP_GUEST_GENERATION"], generation)
            self.assertNotIn(TOKEN, env["PIP_GUEST_GENERATION"])
            access._refresh("telegram")
            self.assertEqual(env, PUBLIC)

    def play(self, saved, *answers):
        out = io.StringIO()
        with (patch.object(access, "os", SimpleNamespace(name="nt")),
              patch.object(access, "_ask", side_effect=(*answers, "x")),
              patch.object(access, "_read", return_value=saved),
              patch.object(access, "_local_status", return_value="test"),
              redirect_stderr(out), redirect_stdout(out)):
            self.assertEqual(access.setup_console(), 0)
        self.assertNotIn(TOKEN, out.getvalue())
        return out.getvalue()

    def test_console_requires_explicit_confirmation_and_can_stop_or_undo(self):
        async def change(enable, *, on_pending=None):
            if enable:
                on_pending(37)
            return "changed"

        with (patch.object(setup, "configure_direct", side_effect=change) as direct,
              patch.object(setup, "configure", return_value="stopped") as member,
              patch.object(setup, "instructions", return_value="local guide") as guide,
              patch.object(guest, "configure") as guest_action):
            self.play(MEMBER, "D", "", "D", "MEMBER", "u", "OFF", "8", "DIRECT")
            direct.assert_not_awaited()
            member.assert_not_awaited()
            out = self.play(MEMBER, "d", "DIRECT")
            self.assertIn("private inbox", out)
            self.assertIn("clear the entire queue", out)
            self.assertIn("Pending bot updates before activation 37", out)
            self.assertEqual(direct.await_args.args, (True,))
            self.play(DIRECT, "u", "UNDO")
            direct.assert_awaited_with(False)
            self.assertEqual(direct.await_count, 2)
            self.assertIn("local guide", self.play(DIRECT, "9"))
            guide.assert_awaited_once()
            self.play(DIRECT, "8", "OFF")
            member.assert_awaited_once_with(False)
            guest_action.assert_not_awaited()
