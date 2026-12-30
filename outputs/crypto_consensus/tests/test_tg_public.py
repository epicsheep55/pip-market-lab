"""Synthetic, network-free public channel metadata tests."""
import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from weakref import WeakKeyDictionary

import httpx

from data import tg_public as public
from data import tg_stream as tg

_TOKEN = "123456789:" + "B" * 35
_LINK = "https://t.me/TestPublic"
_ID = -1003456789012


class TestPublicTelegram(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.conf = dict(ENABLE_TELEGRAM_PUBLIC="true", TELEGRAM_BOT_TOKEN=_TOKEN)
        self.clock = 1000
        self.calls = []
        self.info = {"username": "TestPublic", "id": _ID, "type": "channel",
                     "description": "discard me", "pinned_message": {"text": "discard this too"}}
        self.count = 232
        self.error = None
        clock = SimpleNamespace(monotonic=lambda: self.clock)
        self.enterContext(patch.object(public, "time", clock))
        self.enterContext(patch.object(tg, "time", clock))
        self.enterContext(patch.object(public, "os", SimpleNamespace(getenv=self.conf.get)))
        self.enterContext(patch.object(tg, "_transport", side_effect=lambda: httpx.MockTransport(self.handle)))
        self.enterContext(patch.object(public, "_CACHE", WeakKeyDictionary()))
        self.enterContext(patch.object(tg, "_COOLDOWNS", WeakKeyDictionary()))

    async def handle(self, request):
        route = request.url.path.rsplit("/", 1)[-1]
        self.calls.append((request.url.scheme, request.url.host, request.method, route, json.loads(request.content)))
        await asyncio.sleep(0)
        if isinstance(self.error, Exception):
            raise self.error
        if self.error is not None:
            return self.error
        if route == "getChat":
            result = self.info
        elif route == "getChatMemberCount":
            result = self.count
        else:
            raise AssertionError("Unexpected API method")
        return httpx.Response(200, json={"ok": True, "result": result})

    async def query(self, link=_LINK):
        # An unusable client ensures the shared market client never receives a bot token.
        return await public.public_channel(object(), link)

    async def test_independent_opt_in_and_token_validation(self):
        with patch.dict(self.conf, {"ENABLE_TELEGRAM_PUBLIC": "false", "ENABLE_TELEGRAM_BOT": "true"}):
            self.assertEqual(await self.query(), (None, "public lookup off"))
        for invalid in ("", "malformed", _TOKEN + "/getUpdates", "https://t.me/testbot"):
            with patch.dict(self.conf, {"TELEGRAM_BOT_TOKEN": invalid}):
                self.assertEqual(await self.query(), (None, "public bot token missing or invalid"))
        self.assertEqual(self.calls, [])

    async def test_rejects_untrusted_hosts_invites_commands_and_posts(self):
        for link in (None, 123, "", "http://t.me/testpublic", "@TestPublic", "https://telegram.org/TestPublic",
                     "https://t.me.invalid/TestPublic", "https://testpublic@t.me/TestPublic",
                     "https://t.me@elsewhere.invalid/TestPublic", "https://t.me:443/TestPublic",
                     "https://t.me/+124680", "https://t.me/c/123456789/1", "https://t.me/1234567890",
                     "https://t.me/joinchat", "https://t.me/login", "https://t.me/proxy",
                     "https://t.me/joinchat/abc", "https://t.me/s/group", "https://t.me/%54estPublic",
                     "https://t.me/TeѕtPublic", "https://t.me/TestPublic\n", "https://t.me/abcd",
                     "https://t.me/" + "a"*33, _LINK + "/1", _LINK + "?start=text", _LINK + "#post"):
            with self.subTest(link=link):
                self.assertEqual(await self.query(link), (None, "plain public Telegram link needed"))
        self.assertEqual(self.calls, [])

    async def test_only_metadata_calls_pinned_to_id_deduplicated_no_content_cached(self):
        with self.assertNoLogs("httpx", level="INFO"):
            values = await asyncio.gather(self.query(), self.query("https://telegram.me/testPUBLIC/"), self.query())
        self.assertEqual(values, [(232, "public member count only")] * 3)
        self.assertEqual(self.calls, [
            ("https", "api.telegram.org", "POST", "getChat", {"chat_id": "@testpublic"}),
            ("https", "api.telegram.org", "POST", "getChatMemberCount", {"chat_id": _ID}),
        ])
        cache = repr(public._CACHE[asyncio.get_running_loop()])
        for private in (_TOKEN, "discard", "testpublic", str(_ID)):
            self.assertNotIn(private, cache)
        self.info["type"] = "supergroup"
        self.count = 0
        self.clock += 59
        self.assertEqual(await self.query(), values[0])
        self.clock += 1
        self.assertEqual(await self.query(), (0, "public member count only"))
        self.assertEqual(len(self.calls), 4)

    async def test_chat_mismatch_or_restricted_never_requests_count(self):
        for changes in ({"type": "private"}, {"type": "group"}, {"username": None}, {"username": "other"},
                        {"id": 12}, {"id": True}, {"id": -(2**52)}, {"id": "-100123456"},
                        {"is_direct_messages": True}, {"has_protected_content": True},
                        {"is_fake": True}, {"is_scam": True}):
            with self.subTest(changes=changes), patch.dict(self.info, changes):
                self.clock += 60
                self.assertEqual(await self.query(), (None, "public chat unverified"))
        self.assertEqual(set(call[3] for call in self.calls), {"getChat"})

    async def test_member_count_must_be_valid_integer(self):
        for value in (None, False, True, -1, 1.2, "27", [], {}, 2**31):
            self.clock += 60
            self.count = value
            self.assertEqual(await self.query(), (None, "public count unverified"))

    async def test_rate_limit_applies_across_handles_and_bot_queue(self):
        self.error = httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 80}})
        self.assertEqual(await self.query(), (None, "bot rate limited"))
        self.error = None
        self.clock += 50
        self.assertEqual(await self.query(_LINK + "2"), (None, "bot rate limited"))
        with self.assertRaises(tg.TelegramUnavailable):
            await tg._api(httpx.MockTransport(self.handle), _TOKEN, "getUpdates")
        self.assertEqual(len(self.calls), 1)
        self.clock += 30
        self.assertEqual(await self.query(), (232, "public member count only"))

    async def test_errors_never_follow_redirects_or_echo_secrets(self):
        for error in (httpx.ReadTimeout("token " + _TOKEN), httpx.Response(401, content=_TOKEN),
                      httpx.Response(302, headers={"Location": "https://example.invalid/" + _TOKEN}),
                      httpx.Response(200, json={"ok": False, "description": _TOKEN})):
            self.error = error
            self.clock += 60
            count, status = await self.query()
            self.assertIsNone(count)
            self.assertNotIn(_TOKEN, status)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual({call[1] for call in self.calls}, {"api.telegram.org"})
