"""Offline tests for public supergroup resolution. No updates or messages."""
import asyncio
import json
import unittest
from dataclasses import FrozenInstanceError, asdict

import httpx

from data import tg_groups as groups
from data import tg_stream as tg


_TOKEN = "123456789:" + "G" * 35
_GROUP = -1001234567890
_CHANNEL = -1009876543210


class PublicGroupResolution(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.group = {"type": "supergroup", "username": "CoinChat", "id": _GROUP,
                      "linked_chat_id": _CHANNEL, "description": "do not keep",
                      "pinned_message": {"text": "unrelated"}}
        self.channel = {"type": "channel", "username": "CoinNews", "id": _CHANNEL,
                        "linked_chat_id": _GROUP}
        self.calls = []
        self.answers = []

    def reply(self, request):
        self.calls.append((request.method, request.url.scheme, request.url.host,
                           request.url.path.rsplit("/", 1)[-1], json.loads(request.content)))
        item = self.answers.pop(0)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, httpx.Response):
            return item
        return httpx.Response(200, json={"ok": True, "result": item})

    async def lookup(self, *answers, handle="coinnews"):
        self.calls.clear()
        self.answers = list(answers)
        async with httpx.MockTransport(self.reply) as transport:
            return await groups.resolve(transport, _TOKEN, handle)

    def check_calls(self, *ids):
        self.assertEqual(self.calls, [
            ("POST", "https", "api.telegram.org", "getChat", {"chat_id": cid}) for cid in ids])

    async def test_public_group_or_plain_forum_is_the_listing(self):
        for forum in (False, True):
            with self.subTest(forum=forum):
                found = await self.lookup(dict(self.group, is_forum=forum), handle="coinchat")
                self.assertEqual(found, groups.GroupRef(_GROUP, "coinchat", _GROUP, "coinchat"))
                self.check_calls("@coinchat")

    async def test_channel_requires_reciprocal_public_discussion_and_discards_content(self):
        with self.assertNoLogs("httpx", level="INFO"):
            found = await self.lookup(self.channel, self.group)
        self.check_calls("@coinnews", _GROUP)
        self.assertEqual(asdict(found), dict(chat_id=_GROUP, handle="coinchat",
                                             listing_id=_CHANNEL, listing="coinnews"))
        with self.assertRaises(FrozenInstanceError):
            found.handle = "changed"

    async def test_rejects_links_commands_names_of_bots_and_threads_before_network(self):
        for bad in (None, 1, [], "", "@coinnews", "CoinNews", "coinnews/", "coinnews/2",
                    "https://t.me/coinnews", "coinnews?thread=1", "coinnews#topic",
                    "coinnews\n", "coіnnews", "login", "joinchat", "search", "proxy",
                    "coinbot", "123456", "x" * 33, "coin_", "_coin", "coin%2Fnews"):
            with self.subTest(bad=bad):
                self.assertIsNone(await self.lookup(handle=bad))
                self.check_calls()

    async def test_unverified_listing_never_followed(self):
        for change in ({"type": "private"}, {"type": "group"}, {"id": 1}, {"id": False},
                       {"id": -(2**52)}, {"username": "changed"}, {"username": None},
                       {"linked_chat_id": None}, {"linked_chat_id": True},
                       {"linked_chat_id": _CHANNEL}, {"linked_chat_id": float(_GROUP)},
                       {"linked_chat_id": -(2**52)}, {"linked_chat_id": 100}):
            with self.subTest(change=change):
                self.assertIsNone(await self.lookup(self.channel | change))
                self.check_calls("@coinnews")

    async def test_public_and_unprotected_on_both_ends(self):
        for flag in ("is_direct_messages", "has_protected_content", "is_scam", "is_fake"):
            for mark in (True, 0, None):
                with self.subTest(flag=flag, mark=mark):
                    self.assertIsNone(await self.lookup(self.channel | {flag: mark}))
                    self.check_calls("@coinnews")
                    self.assertIsNone(await self.lookup(self.channel, self.group | {flag: mark}))
                    self.check_calls("@coinnews", _GROUP)

    async def test_private_nonreciprocal_and_ambiguous_discussion_ignored(self):
        for change in ({"id": -88}, {"id": float(_GROUP)}, {"type": "channel"}, {"type": "private"},
                       {"username": None}, {"username": "coinnews"}, {"username": "coinchat/2"},
                       {"username": "chatbot"}, {"username": "Koinchat"}, {"username": "login"},
                       {"linked_chat_id": None}, {"linked_chat_id": 0},
                       {"linked_chat_id": float(_CHANNEL)}, {"linked_chat_id": -88}):
            with self.subTest(change=change):
                self.assertIsNone(await self.lookup(self.channel, self.group | change))
                self.check_calls("@coinnews", _GROUP)

    async def test_failures_do_not_echo_request_or_leave_cached_group(self):
        self.assertIsNotNone(await self.lookup(self.channel, self.group))
        for bad in (None, [], httpx.Response(200, text="{"),
                    OSError("secret URL: " + _TOKEN)):
            with self.assertNoLogs(level="WARNING"):
                self.assertIsNone(await self.lookup(self.channel, bad))
            self.check_calls("@coinnews", _GROUP)

    async def test_redirect_stopped_by_bot_transport(self):
        redirect = httpx.Response(302, headers={"location": "https://example.invalid/" + _TOKEN})
        with self.assertRaises(tg.TelegramUnavailable) as result:
            await self.lookup(self.channel, redirect)
        self.assertEqual(str(result.exception), "bot request failed")
        self.check_calls("@coinnews", _GROUP)

    async def test_backoff_propagates_and_shared_limiter_stops_second_lookup(self):
        limit = httpx.Response(429, json={"parameters": {"retry_after": 93}})
        with self.assertRaises(tg.TelegramUnavailable) as result:
            await self.lookup(self.channel, limit)
        self.assertEqual(result.exception.delay, 93)
        self.assertEqual(str(result.exception), "bot rate limited")
        with self.assertRaises(tg.TelegramUnavailable):
            await self.lookup(self.group, handle="coinchat")
        self.check_calls()

    async def test_cancellation_propagates(self):
        with self.assertRaises(asyncio.CancelledError):
            await self.lookup(self.channel, asyncio.CancelledError())
