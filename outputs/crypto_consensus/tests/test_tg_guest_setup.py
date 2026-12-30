"""Offline owner setup tests. All profiles, locks and Bot API calls are fakes."""
import asyncio
import io
import json
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from data import social_access as access, tg_guest_setup as setup, tg_stream as tg


TOKEN = "123456:" + "A" * 35
PUBLIC = {"ENABLE_TELEGRAM_PUBLIC": "true", "TELEGRAM_BOT_TOKEN": TOKEN}
GUEST = {**PUBLIC, "ENABLE_TELEGRAM_BOT": "true", "ENABLE_TELEGRAM_GUEST": "true",
         "TELEGRAM_CONSENT_CONFIRMED": "true"}


class GuestSetup(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.saved = PUBLIC.copy()
        self.env = {}
        self.me = dict(id=123456, is_bot=True, username="PipTestBot",
                       can_read_all_group_messages=False, can_connect_to_business=False,
                       has_main_web_app=False, supports_guest_queries=False)
        self.hook = dict(url="", pending_update_count=0)
        self.calls = []
        self.behavior = {}
        self.writes = []
        self.events = []
        self.enterContext(patch.object(setup, "os", SimpleNamespace(getenv=self.env.get)))
        self.enterContext(patch.object(access, "_file", return_value=Path("mock/telegram.dpapi")))
        self.lock = self.enterContext(patch.object(access, "exclusive", return_value=nullcontext()))
        self.enterContext(patch.object(access, "_read", side_effect=self.read))
        self.save_mock = self.enterContext(patch.object(access, "_save", side_effect=self.save))
        self.transport = self.enterContext(patch.object(
            tg, "_transport", side_effect=lambda: httpx.MockTransport(self.handle)))

    def read(self, provider):
        self.assertEqual(provider, "telegram")
        return dict(self.saved)

    def save(self, provider, record):
        self.assertEqual(provider, "telegram")
        self.assertEqual(record["access"], TOKEN)
        self.assertEqual(record["groups"], "")
        self.events.append("save")
        self.writes.append(record["mode"])
        self.saved = access._settings(provider, record)

    async def handle(self, request):
        name = request.url.path.rsplit("/", 1)[-1]
        params = json.loads(request.content)
        self.events.append(name)
        self.calls.append((name, params))
        if request.method != "POST" or str(request.url) != f"https://api.telegram.org/bot{TOKEN}/{name}":
            raise AssertionError("Unexpected endpoint")
        effect = self.behavior.get(len(self.calls))
        if callable(effect):
            effect = effect()
        if isinstance(effect, BaseException):
            raise effect
        if isinstance(effect, httpx.Response):
            return effect
        if effect is not None:
            result = effect
        elif name == "getMe":
            result = self.me
        elif name == "getWebhookInfo":
            result = self.hook
        elif name == "setMySettings":
            self.me.update(params)
            result = True
        else:
            raise AssertionError("Forbidden Bot API operation")
        return httpx.Response(200, json={"ok": True, "result": result})

    async def run_setup(self, enable):
        console = io.StringIO()
        with redirect_stdout(console), redirect_stderr(console):
            result = await setup.configure(enable)
        self.assertEqual(console.getvalue(), "")
        self.assertNotIn(TOKEN, result)
        for method, params in self.calls:
            self.assertIn(method, {"getMe", "getWebhookInfo", "setMySettings"})
            if method == "setMySettings":
                self.assertEqual(set(params), {"supports_guest_queries"})
                self.assertIs(type(params["supports_guest_queries"]), bool)
            else:
                self.assertEqual(params, {})
        return result

    @property
    def flags(self):
        return [p["supports_guest_queries"] for name, p in self.calls if name == "setMySettings"]

    def enabled(self):
        self.me["supports_guest_queries"] = True
        self.saved = GUEST.copy()

    async def test_round_trip_and_no_reader_write_access(self):
        self.assertNotIn("setMySettings", tg._METHODS)
        self.assertEqual(await self.run_setup(True), setup.ENABLED)
        self.assertEqual(self.saved, GUEST)
        self.assertEqual(self.events, ["getMe", "getWebhookInfo", "setMySettings",
                                       "getMe", "getWebhookInfo", "save"])
        self.lock.assert_called_with(Path("mock/telegram.setup.lock"))
        self.assertEqual(await self.run_setup(True), setup.ALREADY_ON)
        self.hook = {"url": "https://example.invalid", "pending_update_count": 55}
        self.events.clear()
        self.assertEqual(await self.run_setup(False), setup.DISABLED)
        self.assertEqual(self.events, ["save", "getMe", "setMySettings", "getMe"])
        self.assertEqual(self.saved, PUBLIC)
        self.assertEqual(await self.run_setup(False), setup.ALREADY_OFF)
        self.assertEqual(self.writes, ["telegram-guest-v1", "telegram-public-v1"])
        self.assertEqual(self.flags, [True, False])

    async def test_unverified_identity_feature_or_privacy_rejected(self):
        for key, value in (("id", 123457), ("id", 123456.), ("is_bot", 1), ("username", "x"),
                           ("can_read_all_group_messages", True), ("can_read_all_group_messages", 0),
                           ("can_connect_to_business", True), ("has_main_web_app", True),
                           ("supports_guest_queries", 0), ("supports_guest_queries", None)):
            with self.subTest(key=key), patch.dict(self.me, {key: value}):
                self.assertEqual(await self.run_setup(True), setup.UNVERIFIED)
        self.assertEqual(self.flags, [])
        self.assertEqual(self.writes, [])

    async def test_webhooks_and_nonempty_or_unknown_backlog_are_untouched(self):
        for hook in ({"url": "https://example.invalid", "pending_update_count": 0}, {},
                     {"url": ""}, {"url": "", "pending_update_count": True},
                     {"url": "", "pending_update_count": False}, {"url": "", "pending_update_count": 1}):
            self.hook = hook
            self.assertEqual(await self.run_setup(True), setup.QUEUE)
        self.assertEqual(self.flags, [])
        self.assertEqual(self.writes, [])

    async def test_preexisting_remote_flag_never_transfers_control(self):
        self.me["supports_guest_queries"] = True
        self.assertEqual(await self.run_setup(True), setup.PREEXISTING)
        self.assertEqual(await self.run_setup(False), setup.ALREADY_OFF)
        self.assertEqual(self.flags, [])
        self.assertEqual(self.writes, [])

    async def test_wrong_mode_manual_override_and_busy_refuse_before_contact(self):
        for bad in ("true", 1, None):
            self.assertEqual(await self.run_setup(bad), setup.CONFLICT)
        for key in ("ENABLE_TELEGRAM_EXPORT", "TELEGRAM_CHAT_IDS", "TELEGRAM_BOT_TOKEN"):
            with patch.dict(self.env, {key: "true"}):
                self.assertEqual(await self.run_setup(True), setup.CONFLICT)
        with patch.dict(self.saved, {"TELEGRAM_CHAT_IDS": "-123456789"}):
            for flag in (True, False):
                self.assertEqual(await self.run_setup(flag), setup.CONFLICT)
        with patch.object(access, "_read", side_effect=OSError(TOKEN)):
            self.assertEqual(await self.run_setup(True), setup.NO_PROFILE)
        self.lock.side_effect = setup.Busy(TOKEN)
        self.assertEqual(await self.run_setup(True), setup.BUSY)
        self.transport.assert_not_called()
        self.assertEqual(self.writes, [])

    async def test_replacement_before_remote_write(self):
        self.behavior[2] = lambda: self.saved.clear()
        self.assertEqual(await self.run_setup(True), setup.CHANGED)
        self.assertEqual(self.flags, [])
        self.assertEqual(self.writes, [])

    async def test_replacement_after_remote_write_does_not_disable_new_owner(self):
        self.behavior[5] = lambda: self.saved.update(GUEST)
        self.assertEqual(await self.run_setup(True), setup.CHANGED)
        self.assertEqual(self.flags, [True])
        self.assertEqual(self.saved, GUEST)
        self.assertEqual(self.writes, [])

    async def test_uncertain_write_is_never_blindly_reversed_or_persisted(self):
        for failure in (False, 1, httpx.ReadTimeout(TOKEN), httpx.Response(401)):
            self.calls.clear()
            self.behavior[3] = failure
            self.assertEqual(await self.run_setup(True), setup.CHECK_REMOTE)
            self.assertEqual(self.flags, [True])
            self.assertEqual(self.writes, [])
            self.assertEqual(self.saved, PUBLIC)

    async def test_storage_failure_rolls_back_only_confirmed_change(self):
        self.save_mock.side_effect = OSError(TOKEN)
        self.assertEqual(await self.run_setup(True), setup.ROLLED_BACK)
        self.assertEqual(self.flags, [True, False])
        self.assertFalse(self.me["supports_guest_queries"])
        self.assertEqual(self.saved, PUBLIC)

    async def test_uncertain_rollback_is_explained(self):
        self.save_mock.side_effect = OSError(TOKEN)
        self.behavior[8] = httpx.ReadTimeout(TOKEN)
        self.assertEqual(await self.run_setup(True), setup.CHECK_REMOTE)
        self.assertEqual(self.flags, [True, False])
        self.assertEqual(self.saved, PUBLIC)

    async def test_noop_write_is_detected_and_rolled_back(self):
        self.save_mock.side_effect = None
        self.assertEqual(await self.run_setup(True), setup.ROLLED_BACK)
        self.assertEqual(self.flags, [True, False])
        self.assertEqual(self.saved, PUBLIC)

    async def test_queue_arriving_during_enable_is_not_consumed(self):
        self.behavior[5] = lambda: self.hook.update(pending_update_count=1)
        self.assertEqual(await self.run_setup(True), setup.ROLLED_BACK)
        self.assertEqual(self.flags, [True, False])
        self.assertEqual(self.saved, PUBLIC)
        self.assertEqual(self.hook["pending_update_count"], 1)

    async def test_profile_change_after_activation_does_not_write_or_undo(self):
        self.behavior[4] = lambda: self.saved.update(TELEGRAM_BOT_TOKEN="654321:" + "B"*35)
        self.assertEqual(await self.run_setup(True), setup.CHANGED)
        self.assertEqual(self.flags, [True])
        self.assertEqual(self.writes, [])

    async def test_remote_disabled_and_local_guest_profile_never_silently_reenables(self):
        self.saved = GUEST.copy()
        self.assertEqual(await self.run_setup(True), setup.CHECK_REMOTE)
        self.assertEqual(self.flags, [])
        self.assertEqual(self.writes, [])

    async def test_new_webhook_prevents_rollback_on_changed_bot(self):
        self.behavior[5] = lambda: self.hook.update(url="https://example.invalid")
        self.assertEqual(await self.run_setup(True), setup.CHECK_REMOTE)
        self.assertEqual(self.flags, [True])
        self.assertEqual(self.saved, PUBLIC)

    async def test_rollback_after_cancelled_activation(self):
        self.behavior[4] = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.run_setup(True)
        self.assertEqual(self.flags, [True, False])
        self.assertEqual(self.saved, PUBLIC)

    async def test_local_stop_even_if_already_off(self):
        self.saved = GUEST.copy()
        self.assertEqual(await self.run_setup(False), setup.DISABLED)
        self.assertEqual(self.events, ["save", "getMe"])
        self.assertEqual(self.saved, PUBLIC)

    async def test_local_stop_even_if_remote_is_unavailable(self):
        for step in (1, 2, 3):
            self.enabled()
            self.calls.clear()
            self.behavior = {step: httpx.ConnectError(TOKEN)}
            self.assertEqual(await self.run_setup(False), setup.LOCAL_ONLY)
            self.assertEqual(self.saved, PUBLIC)
            self.assertNotIn("getWebhookInfo", [name for name, args in self.calls])

    async def test_unwritable_local_profile_is_reported(self):
        self.enabled()
        self.save_mock.side_effect = OSError(TOKEN)
        self.assertEqual(await self.run_setup(False), setup.LOCAL_FAILED)
        self.transport.assert_not_called()
        self.assertEqual(self.saved, GUEST)
