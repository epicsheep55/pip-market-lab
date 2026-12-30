"""Offline Bot API contract tests. No process token, user data or service calls."""
import asyncio
import json
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch
from weakref import WeakKeyDictionary, ref

import httpx
from solders.pubkey import Pubkey

from data.mock import strong
from data import social
from data import tg_stream as tg

_GROUP = -1001234567890
_SECOND = -1001234567891
_BOT = 123456789
_TOKEN = f"{_BOT}:" + "A" * 35
_NAME = "TestOnlyBot"  # Fictional local fixture. No Telegram lookup.
_SHARE = f"/pipshare@{_NAME}"
_FORGET = f"/pipforget@{_NAME}"
_MINT = str(Pubkey.from_bytes(bytes([37]) * 32))
_OTHER = str(Pubkey.from_bytes(bytes([38]) * 32))


class TestTelegramPolling(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = 1798050000
        self.conf = dict(ENABLE_TELEGRAM_BOT="true", TELEGRAM_CONSENT_CONFIRMED="true", TELEGRAM_BOT_TOKEN=_TOKEN,
                         TELEGRAM_CHAT_IDS=str(_GROUP))
        self.requests = []
        self.queue = []
        self.channels = set()
        self.replace = {}
        self.enterContext(patch.object(tg, "_KEY", bytes(range(32))))
        self.enterContext(patch.object(tg, "os", SimpleNamespace(getenv=self.conf.get)))
        self.enterContext(patch.object(tg, "time", SimpleNamespace(
            time=lambda: self.clock, monotonic=lambda: self.clock - 1798049980)))
        self.enterContext(patch.object(tg, "_transport", side_effect=lambda: httpx.MockTransport(self.handle)))
        self.enterContext(patch.object(tg, "_SESSIONS", WeakKeyDictionary()))

    async def handle(self, req):
        await asyncio.sleep(0)  # Exercise truly concurrent callers.
        name = req.url.path.rsplit("/", 1)[-1]
        args = json.loads(req.content)
        self.requests.append((name, args))
        if req.method != "POST" or req.url.host != "api.telegram.org" or req.url.scheme != "https":
            raise AssertionError("Unexpected transport")
        if name in self.replace:
            obj = self.replace[name]
            if isinstance(obj, Exception):
                raise obj
            if isinstance(obj, httpx.Response):
                return obj
        elif name == "getMe":
            obj = {"id": _BOT, "is_bot": True, "username": _NAME, "can_read_all_group_messages": False}
        elif name == "getWebhookInfo":
            obj = {"url": ""}
        elif name == "getChat":
            chat = args["chat_id"]
            obj = {"type": "channel" if chat in self.channels else "supergroup",
                   "id": chat, "username": "public_group"}
        elif name == "getChatMember":
            obj = {"user": {"id": args["user_id"], "is_bot": True}, "status": "member"}
        elif name == "getUpdates":
            obj = [item for item in self.queue if item["update_id"] >= args["offset"]][:args["limit"]]
        else:
            raise AssertionError("Unexpected Bot API operation")
        return httpx.Response(200, json={"ok": True, "result": obj})

    @property
    def polls(self):
        return [params for name, params in self.requests if name == "getUpdates"]

    @property
    def state(self):
        return tg._SESSIONS[asyncio.get_running_loop()]

    def add(self, uid, author=901887, chat=_GROUP, text=None, edited=False, command=_SHARE, **extra):
        kind = "channel_post" if chat in self.channels else "message"
        if edited:
            kind = "edited_" + kind
        text = text if text is not None else _MINT + " Test"
        message = {"message_id": uid, "date": self.clock - 1, "chat": {
            "id": chat, "type": "channel" if chat in self.channels else "supergroup", "username": "public_group"},
            "from": {"id": author, "is_bot": False}, "text": f"{command} {text}" if command else text,
            "entities": [{"type": "bot_command", "offset": 0, "length": len(command)}] if command else []}
        self.queue.append({"update_id": uid, kind: {**message, **extra}})

    async def unavailable(self, status, end=None):
        with self.assertRaises(tg.TelegramUnavailable) as caught:
            await tg.telegram_rows(self.clock if end is None else end)
        self.assertEqual(caught.exception.status, status)
        return caught.exception

    async def warm(self):
        for _ in range(10):
            await self.unavailable("bot warming up (10m)")
            self.clock += 60

    async def test_opt_in_and_strict_numeric_public_chat_allowlist(self):
        for changes in ({"ENABLE_TELEGRAM_BOT": "false"}, {"ENABLE_TELEGRAM_BOT": "1"},
                        {"ENABLE_TELEGRAM_EXPORT": "true"}, {"TELEGRAM_BOT_TOKEN": ""},
                        {"TELEGRAM_BOT_TOKEN": _TOKEN + "/getMe"},
                        *({"TELEGRAM_CHAT_IDS": s} for s in
                          ("", "@chat", "12345", "-0", "-12,-12", "-1,-2,-3,-4,-5,-6",
                           "-01", "-4503599627370496", "-12,"))):
            with self.subTest(fields=list(changes)), patch.dict(self.conf, changes):
                with self.assertRaises(tg.TelegramUnavailable):
                    await tg.telegram_rows(self.clock)
        for t in (False, self.clock + 1, self.clock - 31):
            await self.unavailable("bot sample time invalid", t)
        self.conf.pop("TELEGRAM_CONSENT_CONFIRMED")
        await self.unavailable("bot consent unconfirmed")
        self.assertEqual(self.requests, [])

    def test_only_fixed_diagnostics_can_escape(self):
        error = tg.TelegramUnavailable(f"HTTP error with {_TOKEN}", delay=-100)
        self.assertEqual(error.status, "bot read incomplete")
        self.assertEqual(error.delay, tg._CACHE)
        self.assertNotIn(_TOKEN, repr(error))
        self.assertIsInstance(tg.TELEGRAM_STATUSES, frozenset)

    async def test_streaming_response_and_method_restrictions(self):
        class Body(httpx.AsyncByteStream):
            closed = False

            async def __aiter__(self):
                yield b'{"ok":true,'
                yield b'"result":[]}'

            async def aclose(self):
                self.closed = True

        transport = httpx.MockTransport(self.handle)
        for name in ("sendMessage", "deleteWebhook", "setWebhook", "leaveChat", "getUpdates?offset=-1"):
            with self.assertRaises(tg.TelegramUnavailable):
                await tg._api(transport, _TOKEN, name)
        self.assertEqual(self.requests, [])
        body = Body()
        self.replace["getUpdates"] = httpx.Response(200, stream=body)
        await self.unavailable("bot warming up (10m)")
        self.assertTrue(body.closed)
        self.clock += 20
        self.replace["getUpdates"] = httpx.Response(429, content=b"not JSON")
        await self.unavailable("bot rate limited")
        self.clock += 180
        await self.unavailable("bot rate limited")
        self.assertEqual(len(self.polls), 2)

    async def test_no_poll_until_permissions_are_verified(self):
        chat = {"id": _GROUP, "type": "supergroup", "username": "public_group"}
        for method, result, error in (
            ("getWebhookInfo", {"url": "https://example.invalid"}, "dedicated bot needed"),
            ("getMe", {"id": _BOT + 1, "is_bot": True}, "bot identity unverified"),
            ("getMe", {"id": _BOT, "is_bot": True}, "bot identity unverified"),
            ("getChatMember", {"status": "left"}, "bot visibility incomplete"),
            ("getChat", {**chat, "type": "private"}, "authorized public groups only"),
            ("getChat", {**chat, "username": None}, "authorized public groups only"),
            ("getChat", {**chat, "has_protected_content": True}, "authorized public groups only"),
            ("getChat", {**chat, "is_direct_messages": True}, "authorized public groups only"),
            ("getChat", {**chat, "id": _SECOND}, "authorized public groups only"),
        ):
            with self.subTest(method=method, reason=error):
                self.replace = {method: result}
                await self.unavailable(error)
                self.clock += 301
        self.assertFalse(self.polls)
        self.replace = {"getMe": {"id": _BOT, "is_bot": True, "username": _NAME},
                        "getChatMember": {"user": {"id": _BOT, "is_bot": True},
                                          "status": "administrator"}}
        await self.unavailable("bot warming up (10m)")
        self.assertEqual(len(self.polls), 1)

    async def test_simultaneous_candidates_share_one_poll_and_one_window(self):
        await self.warm()
        self.assertEqual(len(self.polls), 10)
        self.add(45, text=_MINT + " Hello, WORLD! https://example.invalid @someone")
        self.add(46, text=_MINT + " hello world", author=901888)
        results = await asyncio.gather(*(tg.telegram_rows(self.clock) for _ in range(3)))
        self.assertEqual(len(self.polls), 11)
        self.assertEqual(len(self.requests), 11 * 5)
        self.assertEqual(set(name for name, _ in self.requests), {
            "getMe", "getWebhookInfo", "getChat", "getChatMember", "getUpdates"})
        self.assertEqual(self.polls[-1], {"limit": 100, "timeout": 0, "offset": 0,
                                         "allowed_updates": list(tg._KINDS)})
        self.assertEqual(results[0], results[1])
        self.assertIsNot(results[0][0][0], results[1][0][0])
        (a, b), through = results[0]
        self.assertEqual(through, self.clock)
        self.assertEqual(a["phrase_id"], tg.phrase_id("hello world"))
        self.assertEqual(a["phrase_id"], b["phrase_id"])
        self.assertNotEqual(a["sender_id"], b["sender_id"])
        self.assertFalse(a["forwarded"])
        self.assertEqual(a["mint"], _MINT)
        self.assertEqual(set(a), {"id", "sender_id", "posted_at", "mint", "forwarded", "phrase_id"})
        for secret in ("Hello", "someone", "example.invalid", _TOKEN, str(_GROUP), "901887"):
            self.assertNotIn(secret, repr(self.state) + repr(results))
        self.clock += 10
        self.assertEqual(await tg.telegram_rows(self.clock), results[0])
        self.assertEqual(len(self.polls), 11)
        self.clock += 10
        self.assertEqual((await tg.telegram_rows(self.clock))[0], [a, b])
        self.assertEqual(self.polls[-1]["offset"], 47)

    async def test_public_posts_exact_mint_captions_and_edits(self):
        await self.warm()
        self.add(1, chat=555)
        self.add(2, chat=_SECOND)
        self.add(3, **{"from": {"id": 342, "is_bot": True}})
        self.add(4, sender_chat={"id": _GROUP})
        self.add(5, via_bot={"id": _BOT})
        self.add(6, text="0" + _MINT + " " + _MINT + "O")
        self.add(7, text="a" * 32)  # A Base58 string encoding fewer than 32 bytes.
        self.add(8, text=f"{_MINT} Two {_MINT} {_OTHER}")
        self.add(9, text=_MINT + " New")
        self.queue[-1]["message"]["caption"] = self.queue[-1]["message"].pop("text")
        self.queue[-1]["message"]["caption_entities"] = self.queue[-1]["message"].pop("entities")
        rows, _ = await tg.telegram_rows(self.clock)
        self.assertEqual([row["mint"] for row in rows], [_MINT, _MINT])
        self.clock += 20
        self.add(10, edited=True, message_id=8)
        rows, _ = await tg.telegram_rows(self.clock)
        self.assertEqual([row["mint"] for row in rows], [_MINT])
        self.assertEqual(rows[0]["phrase_id"], tg.phrase_id("new"))

    async def test_explicit_contributions_and_revocation_only(self):
        await self.warm()
        self.add(1, command="")
        self.add(2, command="/pipshare")
        self.add(3, command="/pipshare@ElsewhereBot")
        self.add(4, entities=[])
        self.add(5, entities=[{"type": "bot_command", "offset": 2, "length": len(_SHARE)}])
        self.add(6, command=_SHARE.lower())
        self.add(7, author=66777)
        self.add(8, command=_FORGET, text="", forward_origin={})
        rows, _ = await tg.telegram_rows(self.clock)
        self.assertEqual(len(rows), 2)
        self.clock += 20
        self.add(9, command=_FORGET, text="")
        self.assertEqual((await tg.telegram_rows(self.clock))[0], rows[1:])
        self.assertEqual(list(self.state.events.values()), rows[1:])
        self.state.expire(self.clock - 20)
        self.assertTrue(self.state.events)
        self.state.expire(self.clock)
        self.assertFalse(self.state.events)

    async def test_higher_update_id_cannot_restore_a_withdrawn_legacy_share(self):
        await self.warm()
        self.add(1, date=self.clock - 20)
        self.add(2, command=_FORGET, text="", date=self.clock - 10)
        self.add(3, date=self.clock - 11)
        self.add(4, date=self.clock - 10)
        self.add(5, date=self.clock - 9)
        rows, _ = await tg.telegram_rows(self.clock)
        self.assertEqual([r["posted_at"] for r in rows], [self.clock - 9])
        self.assertEqual(len(self.state.withdrawals.cutoffs), 1)
        self.state.expire(self.clock)
        self.assertFalse(self.state.withdrawals.cutoffs)

    async def test_withdrawal_during_x_lookup_invalidates_the_captured_legacy_sample(self):
        await self.warm()
        for i in range(1, 16):
            self.add(i, author=6000+i, date=self.clock-(400 if i <= 5 else 30),
                     text=f"{_MINT} independent wording {i}")
        original = tg.telegram_rows
        captured = asyncio.Event()
        counts = []

        async def snapshot(end):
            result = await original(end)
            counts.append(len(result[0]))
            captured.set()
            return result

        async def delayed_x(client, mint, end):
            await captured.wait()
            self.clock += 20  # A second candidate has passed the poll cache interval.
            self.add(16, author=6015, text="", command=_FORGET)
            current, _ = await original(self.clock)
            counts.append(len(current))
            return {"type": "coverage", "from": end-600, "through": end, "events": 0}, []

        token = strong(self.clock, source="live", mint=_MINT)
        with patch.object(social, "time", tg.time), patch.object(social, "getenv", self.conf.get), \
                patch("data.tg_guest.enabled", return_value=False):
            before = await social.enrich_social(None, token)
            self.assertEqual((before.tg_independent, before.tg_velocity_pct), (10, 100))
            with patch.object(tg, "telegram_rows", snapshot):
                after = await social.enrich_social(None, token, x_reader=delayed_x)
        self.assertEqual(counts, [15, 14])
        self.assertEqual((after.tg_at, after.tg_independent, after.tg_status), (None, None, "bot coverage gap"))
        self.assertEqual(after.x_status, "no original mint mentions")
        self.assertEqual(len(self.polls), 12)  # The revision check never polls.

    async def test_private_batch_is_released_before_the_following_request(self):
        class Probe(dict):
            pass

        refs, remaining = [], []
        async def fake(transport, key, method, **params):
            if not refs:
                batch = [Probe(update_id=i, message=Probe(chat={"type": "private", "id": i}))
                         for i in range(1, 101)]
                refs.extend(ref(obj) for row in batch for obj in (row, row["message"]))
                return batch
            remaining.append(sum(r() is not None for r in refs))
            return []

        state = tg._Window("fixture")
        with patch.object(tg, "_checked", return_value=({_GROUP: ("supergroup", "public_group")},
                                                       _NAME.lower())), patch.object(tg, "_api", fake):
            await state.read(_TOKEN, _BOT, (_GROUP,), self.clock)
        self.assertEqual(remaining, [0])
        self.assertFalse(state.events)

    async def test_bot_observations_integrate_with_social_forward_and_copy_filters(self):
        await self.warm()
        self.add(1, text=_MINT + " Shared... Text! @ignore")
        self.add(2, text=_MINT + " forwarded", forward_origin={})
        self.add(3, text=_MINT + " Fresh observations")
        self.add(4, text=_OTHER + " separate token")
        with patch.object(social, "time", tg.time), patch.object(social, "getenv", self.conf.get):
            observed = await social._collect(object(), "Telegram", _MINT, "bot", self.clock)
        self.assertFalse(observed.error)
        self.assertEqual(len(observed.posts), 3)
        x = [{"id": "x1", "author_id": "x2", "text": f"shared text {_MINT}",
              "created_at": datetime.fromtimestamp(self.clock - 10, UTC).isoformat()}]
        source = social._Sample(self.clock, tuple(social._posts("X", x, _MINT, self.clock, "api")))
        _, cleaned, metrics = social._compare(source, observed)
        self.assertEqual(metrics["tg_forwarded"], 1)
        self.assertEqual(metrics["tg_x_copies"], 1)
        self.assertEqual([post.words for post in cleaned.posts], [tg.phrase_id("fresh observations")])

    async def test_revoking_consent_and_changed_public_visibility_clear_stored_evidence(self):
        await self.warm()
        self.add(1)
        await tg.telegram_rows(self.clock)
        previous = self.state
        self.assertTrue(previous.events)
        with patch.dict(self.conf, {"TELEGRAM_CONSENT_CONFIRMED": "false"}):
            await self.unavailable("bot consent unconfirmed")
        self.assertFalse(previous.events)
        self.clock += 20
        self.add(2)
        self.queue[-1]["message"]["chat"].pop("username")
        await self.unavailable("authorized public groups only")
        self.assertFalse(self.state.events)

    async def test_cancelled_poll_discards_prior_window(self):
        await self.warm()
        self.add(1)
        await tg.telegram_rows(self.clock)
        self.assertTrue(self.state.events)
        ready = asyncio.Event()

        async def blocked(request):
            ready.set()
            await asyncio.Event().wait()

        self.clock += 20
        with patch.object(tg, "_transport", side_effect=lambda: httpx.MockTransport(blocked)):
            task = asyncio.create_task(tg.telegram_rows(self.clock))
            await asyncio.wait_for(ready.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertFalse(self.state.first)
        self.assertFalse(self.state.events)
        await self.unavailable("bot poll interrupted")

    async def test_channel_is_one_author_and_forwards_marked(self):
        channel = _SECOND - 1
        self.conf["TELEGRAM_CHAT_IDS"] = f"{_GROUP}, {_SECOND}, {channel}"
        self.channels.add(channel)
        await self.warm()
        self.add(1)
        self.add(2, chat=_SECOND)
        self.add(3, chat=channel, author=712, author_signature="publisher A")
        self.add(4, chat=channel, author=713, author_signature="publisher B")
        self.add(5, forward_origin={})
        self.add(6, forward_from_chat={})
        self.add(7, is_automatic_forward=True)
        rows, _ = await tg.telegram_rows(self.clock)
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0]["sender_id"], rows[1]["sender_id"])
        self.assertEqual(rows[2]["sender_id"], rows[3]["sender_id"])
        self.assertNotEqual(rows[0]["sender_id"], rows[2]["sender_id"])
        self.assertEqual([row["forwarded"] for row in rows], [False] * 4 + [True] * 3)
        self.assertTrue(all(row["phrase_id"] == tg.phrase_id("") for row in rows[4:]))

    async def test_coverage_resets_on_gap_or_rotation_and_empty_is_real(self):
        await self.warm()
        self.assertEqual(await tg.telegram_rows(self.clock), ([], self.clock))
        self.clock += 121
        await self.unavailable("bot warming up (10m)")
        self.assertEqual(self.state.first, self.clock)
        self.clock += 45
        self.conf["TELEGRAM_CHAT_IDS"] = str(_SECOND)
        await self.unavailable("bot warming up (10m)")
        self.assertEqual(self.state.first, self.clock)
        self.conf["ENABLE_TELEGRAM_BOT"] = "false"
        await self.unavailable("bot disabled")
        self.assertFalse(tg._SESSIONS)

    async def test_retention_and_window_bounds(self):
        self.add(1, date=self.clock - 1)  # Pre-start backlog.
        self.add(2, date=self.clock)
        self.add(3, date=self.clock + 1)
        await self.warm()
        self.add(4, date=self.clock)
        rows, _ = await tg.telegram_rows(self.clock)
        self.assertEqual([row["posted_at"] for row in rows], [self.clock - 600, self.clock - 599])
        self.clock += 35
        rows, _ = await tg.telegram_rows(self.clock)
        self.assertEqual([row["posted_at"] for row in rows], [self.clock - 35])
        self.assertEqual(len(self.state.events), 1)

    async def test_membership_change_or_update_gaps_force_warmup(self):
        await self.warm()
        self.add(12)
        self.add(14)
        await self.unavailable("bot coverage gap")
        self.assertFalse(self.state.events)
        self.clock += 20
        await self.unavailable("bot warming up (10m)")
        self.clock += 20
        self.queue.append({"update_id": 15, "my_chat_member": {
            "chat": {"type": "supergroup", "id": _GROUP}, "date": self.clock - 2}})
        await self.unavailable("bot membership changed")
        self.assertFalse(self.state.first)

    async def test_queue_is_bounded_and_offset_advances(self):
        for number in range(301):
            self.add(number, chat=42)
        await self.unavailable("bot queue backlog")
        self.assertEqual([p["offset"] for p in self.polls], [0, 100, 200])
        self.assertFalse(self.state.events)
        self.clock += 30
        await self.unavailable("bot warming up (10m)")
        self.assertEqual(self.polls[-1]["offset"], 300)
        self.assertEqual(self.state.offset, 301)

    async def test_bad_updates_or_http_fail_closed_without_raw_errors(self):
        for response, status in (
            (httpx.Response(401), "bot access denied"),
            (httpx.Response(409), "dedicated bot needed"),
            (httpx.Response(302, headers={"Location": "https://example.invalid"}), "bot request failed"),
            (httpx.Response(200, content=b'{"ok":true,"ok":true,"result":[]}'), "bot read incomplete"),
            (httpx.Response(200, content=b"x" * (tg._MAX_BODY + 1)), "bot read incomplete"),
            (httpx.Response(200, json={"ok": True, "result": []}, headers={"Age":"20"}), "bot read incomplete"),
            (httpx.Response(200, json={"ok": False, "description": _TOKEN}), "bot read incomplete"),
            (httpx.ConnectError("https://api.telegram.org/bot" + _TOKEN), "bot read incomplete"),
            ([{"update_id": False}], "bot read incomplete"),
            ([{"update_id": 32, "message": {"chat": {"id": _GROUP, "type": "supergroup"},
                                          "message_id": 1, "date": self.clock+999999}}],
             "bot read incomplete"),
        ):
            with self.subTest(reason=status):
                self.replace = {"getUpdates": response}
                exc = await self.unavailable(status)
                self.assertNotIn(_TOKEN, repr(exc) + repr(self.state))
                self.assertIsNone(exc.__context__)
                self.assertFalse(self.state.first)
                self.assertFalse(self.state.events)
                self.clock += 301

    async def test_retry_after_enforced_across_scans(self):
        self.replace["getUpdates"] = httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 90}})
        await self.unavailable("bot rate limited")
        self.replace.clear()
        self.clock += 89
        await self.unavailable("bot rate limited")
        self.assertEqual(len(self.polls), 1)
        self.clock += 1
        await self.unavailable("bot warming up (10m)")
        self.assertEqual(len(self.polls), 2)
