"""Offline setup and routing checks. No real profile or Telegram transport."""
import asyncio
import io
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from data import social_access as access, tg_guest_setup as guest, tg_member_setup as setup
from data import tg_stream as tg


TOKEN = "123456:" + "A" * 35
PUBLIC = {"ENABLE_TELEGRAM_PUBLIC": "true", "TELEGRAM_BOT_TOKEN": TOKEN}
MEMBER = {**PUBLIC, "ENABLE_TELEGRAM_BOT": "true", "ENABLE_TELEGRAM_MEMBER": "true",
          "TELEGRAM_CONSENT_CONFIRMED": "true"}
GUEST = {**PUBLIC, "ENABLE_TELEGRAM_BOT": "true", "ENABLE_TELEGRAM_GUEST": "true",
         "TELEGRAM_CONSENT_CONFIRMED": "true"}


class MemberSetup(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.saved = PUBLIC.copy()
        self.env = {}
        self.me = dict(id=123456, is_bot=True, username="PipTestBot", can_join_groups=True,
                       can_read_all_group_messages=False, can_connect_to_business=False,
                       has_main_web_app=False, supports_guest_queries=False)
        self.hook = dict(url="", pending_update_count=0)
        self.events = []
        self.enterContext(patch.object(guest, "os", SimpleNamespace(getenv=self.env.get)))
        self.enterContext(patch.object(access, "_file", return_value=Path("fake/telegram.dpapi")))
        self.lock = self.enterContext(patch.object(access, "exclusive", return_value=nullcontext()))
        self.reader = self.enterContext(patch.object(access, "_read", side_effect=self.read))
        self.writer = self.enterContext(patch.object(access, "_save", side_effect=self.save))
        self.transport = self.enterContext(patch.object(tg, "_transport", return_value=AsyncMock()))
        self.api = self.enterContext(patch.object(tg, "_api", side_effect=self.answer))

    def read(self, provider):
        self.assertEqual(provider, "telegram")
        return dict(self.saved)

    def save(self, provider, record):
        self.events.append(record["mode"])
        self.assertEqual(provider, "telegram")
        self.assertEqual(record["access"], TOKEN)
        self.assertEqual(record["groups"], "")
        self.saved = access._settings(provider, record)

    def answer(self, transport, token, method):
        self.assertEqual(token, TOKEN)
        self.events.append(method)
        return {"getMe": self.me, "getWebhookInfo": self.hook}[method]

    async def run_setup(self, enable):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status = await setup.configure(enable)
        self.assertEqual(output.getvalue(), "")
        self.assertNotIn(TOKEN, status)
        self.assertNotIn(self.me.get("username") or TOKEN, status)
        for call in self.api.await_args_list:
            self.assertIn(call.args[-1], ("getMe", "getWebhookInfo"))
            self.assertFalse(call.kwargs)
        return status

    async def test_public_to_member_and_offline_stop(self):
        self.assertEqual(await self.run_setup(True), setup.ENABLED)
        self.assertEqual(self.events, ["getMe", "getWebhookInfo", "telegram-member-v1"])
        self.assertEqual(self.saved, MEMBER)
        self.lock.assert_called_once_with(Path("fake/telegram.setup.lock"))
        self.hook["pending_update_count"] = 4
        self.assertEqual(await self.run_setup(True), setup.ALREADY_ON)
        self.writer.assert_called_once()
        self.transport.reset_mock()
        self.events.clear()
        self.env["ENABLE_TELEGRAM_EXPORT"] = "true"
        self.assertEqual(await self.run_setup(False), setup.DISABLED)
        self.assertEqual(self.saved, PUBLIC)
        self.assertEqual(await self.run_setup(False), setup.ALREADY_OFF)
        self.assertEqual(self.events, ["telegram-public-v1"])
        self.transport.assert_not_called()

    async def test_reject_unknown_privacy_mismatched_or_ineligible_bot(self):
        for field, value in (("id", 123457), ("id", 123456.), ("is_bot", 1),
                             ("username", "bad\nname"), ("username", "x"),
                             ("can_join_groups", False), ("can_join_groups", 1),
                             ("can_read_all_group_messages", True), ("has_main_web_app", 0),
                             ("can_connect_to_business", True), ("supports_guest_queries", True)):
            with self.subTest(field=field), patch.dict(self.me, {field: value}):
                self.assertEqual(await self.run_setup(True), setup.UNVERIFIED)
                self.assertEqual(await setup.instructions(), setup.NO_GUIDE)
        for field in tuple(self.me):
            with patch.dict(self.me):
                del self.me[field]
                self.assertEqual(await self.run_setup(True), setup.UNVERIFIED)
        self.writer.assert_not_called()

    async def test_queue_and_webhook_requirements(self):
        for hook in ({}, {"url": "https://example.invalid", "pending_update_count": 0},
                     {"url": ""}, {"url": "", "pending_update_count": False},
                     {"url": "", "pending_update_count": 7}):
            self.hook = hook
            self.assertEqual(await self.run_setup(True), setup.QUEUE)
        self.writer.assert_not_called()

    async def test_conflicts_never_transfer_guest_or_advanced_profiles(self):
        for bad in (None, 1, "true"):
            self.assertEqual(await self.run_setup(bad), setup.CONFLICT)
        for key in (*access._FIELDS["telegram"], "ENABLE_TELEGRAM_EXPORT"):
            with patch.dict(self.env, {key: "true"}):
                self.assertEqual(await self.run_setup(True), setup.CONFLICT)
        for saved in (GUEST, {**MEMBER, "TELEGRAM_CHAT_IDS": "-100234"}):
            self.saved = saved.copy()
            for flag in (True, False):
                self.assertEqual(await self.run_setup(flag), setup.CONFLICT)
            self.assertEqual(await setup.instructions(), setup.NO_GUIDE)
        self.saved = MEMBER.copy()
        self.assertEqual(await guest.configure(True), guest.CONFLICT)
        self.assertEqual(await guest.configure(False), guest.CONFLICT)
        self.writer.assert_not_called()
        self.transport.assert_not_called()

    async def test_setup_lock_and_changed_profiles(self):
        self.lock.side_effect = setup.Busy(TOKEN)
        self.assertEqual(await self.run_setup(True), setup.BUSY)
        self.lock.side_effect = None
        with patch.object(access, "_read", side_effect=OSError(TOKEN)):
            self.assertEqual(await self.run_setup(True), setup.NO_PROFILE)
        self.reader.side_effect = [PUBLIC, GUEST]
        self.assertEqual(await self.run_setup(True), setup.CHANGED)
        self.transport.assert_not_called()
        self.reader.side_effect = [PUBLIC, PUBLIC, GUEST]
        self.assertEqual(await self.run_setup(True), setup.CHANGED)
        self.writer.assert_not_called()

    async def test_network_or_cancellation_before_local_write(self):
        self.api.side_effect = OSError(TOKEN)
        self.assertEqual(await self.run_setup(True), setup.UNVERIFIED)
        self.assertEqual(await setup.instructions(), setup.NO_GUIDE)
        self.api.side_effect = [self.me, asyncio.CancelledError()]
        with self.assertRaises(asyncio.CancelledError):
            await self.run_setup(True)
        self.writer.assert_not_called()

    async def test_failed_storage_is_read_back_and_rolled_back_if_needed(self):
        self.writer.side_effect = None
        self.assertEqual(await self.run_setup(True), setup.ROLLED_BACK)

        def uncertain(provider, record):
            self.save(provider, record)
            if self.saved == MEMBER:
                raise OSError(TOKEN)

        self.writer.side_effect = uncertain
        self.assertEqual(await self.run_setup(True), setup.ROLLED_BACK)
        self.assertEqual(self.saved, PUBLIC)
        self.assertEqual(self.events[-2:], ["telegram-member-v1", "telegram-public-v1"])

    async def test_unknown_profile_never_overwritten_on_failure(self):
        def other(*_):
            self.saved = GUEST.copy()
            raise OSError(TOKEN)

        self.writer.side_effect = other
        self.assertEqual(await self.run_setup(True), setup.LOCAL_FAILED)
        self.assertEqual(self.saved, GUEST)
        self.writer.assert_called_once()

    async def test_local_stop_requires_readback_and_never_reenables(self):
        self.saved = MEMBER.copy()
        self.writer.side_effect = OSError(TOKEN)
        self.assertEqual(await self.run_setup(False), setup.LOCAL_FAILED)
        self.writer.assert_called_once()
        self.transport.assert_not_called()

    async def test_guide_only_checks_identity_and_displays_private_instructions(self):
        for saved, status in ((PUBLIC, "Off"), (MEMBER, "Enabled locally")):
            self.saved = saved.copy()
            text = await setup.instructions()
            self.assertIn(status, text)
            self.assertIn("/pipshare@PipTestBot I consent to live trading analysis <mint> <comment>", text)
            self.assertIn("/pipforget@PipTestBot", text)
            self.assertIn("real money", text)
            self.assertIn("regular member", text)
            self.assertNotIn("startgroup", text)
            self.assertNotIn(TOKEN, text)
        self.assertEqual(self.events, ["getMe", "getMe"])
        self.writer.assert_not_called()


class ProfileAndConsole(unittest.TestCase):
    def test_generation_changes_after_rapid_reactivation(self):
        self.assertIn("ENABLE_TELEGRAM_MEMBER", access._FIELDS["telegram"])
        with self.assertRaises(ValueError):
            access._settings("telegram", {**setup._record(TOKEN, True), "groups": "-10001"})
        new = setup._record(TOKEN, True)
        file = Mock()
        file.open.return_value = nullcontext(file)
        file.read.side_effect = [b"foo", b"bar", b"baz"]
        with (patch.object(access, "_file", return_value=file),
              patch.object(access, "_dpapi", return_value=access._encode(new))):
            first = access._read("telegram", generation=True)
            second = access._read("telegram", generation=True)
            self.assertNotEqual(first["PIP_GUEST_GENERATION"], second["PIP_GUEST_GENERATION"])
            self.assertNotIn(TOKEN, first["PIP_GUEST_GENERATION"])
            self.assertEqual(access._read("telegram"), MEMBER)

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

    def test_console_confirm_cancel_stop_and_guide(self):
        with (patch.object(setup, "configure", return_value="member") as configure,
              patch.object(setup, "instructions", return_value="local notice") as guide,
              patch.object(guest, "configure", return_value="guest") as guest_call):
            self.play(PUBLIC, "m", "GUEST", "M", "", "8", "MEMBER")
            configure.assert_not_awaited()
            self.assertIn("local notice", self.play(PUBLIC, "9"))
            self.play(MEMBER, "9")
            self.assertEqual(guide.await_count, 2)
            self.assertIn("private", self.play(PUBLIC, "m", "MEMBER"))
            configure.assert_awaited_once_with(True)
            self.play(MEMBER, "8", "OFF")
            configure.assert_awaited_with(False)
            guest_call.assert_not_awaited()
            self.assertIn("Fragment", self.play(PUBLIC, "7", "GUEST"))
            guest_call.assert_awaited_once_with(True)
            self.play(GUEST, "8", "OFF")
            guest_call.assert_awaited_with(False)
            self.assertEqual(configure.await_count, 2)
