"""Credential diagnostics against synthetic HTTP responses only."""
import io
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx

from data import connection_checks as checks


NOW = datetime(2026, 12, 15, tzinfo=UTC).timestamp()
BOT = "123456:" + "offline_" * 5
KEY = "weir_test_synthetic-fake-key"
IDENTITY = "private-test-identity"
WHO = "https://api.weirapp.io/v1/whoami"
USAGE = "https://api.weirapp.io/v1/usage"
ME = f"https://api.telegram.org/bot{BOT}/getMe"


class ConnectionChecks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.env = {"ENABLE_TELEGRAM_PUBLIC": "true", "TELEGRAM_BOT_TOKEN": BOT,
                    "ENABLE_WEIR": "true", "WEIR_API_KEY": KEY}
        self.enterContext(patch.object(checks, "os", SimpleNamespace(getenv=self.env.get)))
        self.enterContext(patch.object(checks.weir, "getenv", self.env.get))
        self.enterContext(patch.object(checks.weir, "time", return_value=NOW))
        self.clock = SimpleNamespace(time=lambda: NOW, monotonic=Mock(return_value=10))
        self.enterContext(patch.object(checks, "time", self.clock))
        self.enterContext(patch.object(checks.tg_stream, "_transport",
                                       side_effect=lambda: httpx.MockTransport(self.respond)))
        self.requests = []
        self.custom = {}
        self.scopes = ["read:x", "usage:read"]
        self.bot = {"id": 123456, "is_bot": True, "username": IDENTITY}
        self.usage = {
            "tier": "free", "balance": 1998, "available": 1998, "reserved": 0,
            "referralCredits": None, "spendingPaused": False,
            "freeGrant": {"granted": 2000, "remaining": 1998, "resetsAt": "2027-01-01T00:00:00Z"},
        }
        self.headers = {"Date": formatdate(NOW, usegmt=True), "x-credits-charged": "0"}

    def respond(self, request):
        url = str(request.url)
        self.requests.append(request)
        if url in self.custom:
            response = self.custom[url]
            if isinstance(response, Exception):
                raise response
            return response
        if url == ME:
            return httpx.Response(200, json={"ok": True, "result": self.bot})
        if url == WHO:
            return httpx.Response(200, json={"data": {"scopes": self.scopes, "id": IDENTITY}})
        if url == USAGE:
            return httpx.Response(200, headers=self.headers,
                                  json={"data": self.usage, "meta": {"requestId": IDENTITY}})
        return httpx.Response(404)

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self.respond),
                                 trust_env=False, follow_redirects=True)

    def urls(self):
        return [str(r.url) for r in self.requests]

    async def check(self):
        async with self.client() as client:
            rows = await checks.connection_checks(client)
        for sensitive in (BOT, KEY, IDENTITY):
            self.assertNotIn(sensitive, str(rows))
        return rows

    async def test_auth_and_usage_only_no_posts_or_chat_polling(self):
        self.assertEqual(await self.check(), {
            "Channel sizes": "Bot verified · public channel sizes only",
            "X connection": "Weir verified · 1,998 free credits at last check",
        })
        self.assertCountEqual(self.urls(), [ME, WHO, USAGE])
        for req in self.requests:
            if str(req.url) == ME:
                self.assertEqual((req.method, req.content), ("POST", b"{}"))
                self.assertNotIn("Authorization", req.headers)
            else:
                self.assertEqual((req.method, req.content), ("GET", b""))
                self.assertEqual(req.headers["Authorization"], "Bearer " + KEY)

    async def test_cache_is_a_snapshot_expires_at_ten_minutes_and_tracks_credentials(self):
        async with self.client() as client:
            first = await checks.connection_checks(client)
            first.clear()
            self.clock.monotonic.return_value = 609
            self.assertEqual(len(await checks.connection_checks(client)), 2)
            self.assertEqual(len(self.requests), 3)
            self.clock.monotonic.return_value = 610
            await checks.connection_checks(client)
            self.assertEqual(len(self.requests), 6)
            self.env["WEIR_API_KEY"] = KEY + "-rotated"
            await checks.connection_checks(client)
            self.assertEqual(self.urls().count(WHO), 3)
            self.env["ENABLE_TELEGRAM_BOT"] = "true"
            rows = await checks.connection_checks(client)
            self.assertIn("opt-in groups", rows["Channel sizes"])
            self.assertEqual(self.urls().count(ME), 4)
            self.env.clear()
            self.assertEqual(await checks.connection_checks(client), {})
            self.assertEqual(len(self.requests), 12)

    async def test_missing_keys_and_conflicting_reader_never_make_requests(self):
        self.env.update(TELEGRAM_BOT_TOKEN="", WEIR_API_KEY="")
        self.assertEqual(await self.check(), {"Channel sizes": "bot settings missing or invalid",
                                             "X connection": "Weir needs a free key"})
        self.env.update(WEIR_API_KEY=KEY, ENABLE_X_EXPORT="true")
        self.assertEqual((await self.check())["X connection"], "Weir off")
        self.assertFalse(self.requests)

    async def test_missing_read_scope_blocks_usage_and_unknown_scopes_stay_private(self):
        self.scopes = ["usage:read", IDENTITY]
        self.assertEqual((await self.check())["X connection"], "Weir needs X read permission")
        self.assertNotIn(USAGE, self.urls())
        self.scopes += ["read:social", "monitors:write"]
        self.assertIn("narrower read:x key recommended", (await self.check())["X connection"])

    async def test_no_redirects_and_no_arbitrary_failure_details(self):
        for code, status in ((401, "Weir key rejected"), (403, "Weir key rejected"),
                             (429, "Weir rate limited"), (302, "Weir identity unavailable")):
            with self.subTest(code=code):
                self.requests.clear()
                self.custom[WHO] = httpx.Response(code, text=KEY, headers={"Location": "https://example.invalid/"})
                self.custom[ME] = httpx.Response(403, text=BOT)
                self.assertEqual(await self.check(), {"X connection": status, "Channel sizes": "bot access denied"})
                self.assertCountEqual(self.urls(), [ME, WHO])

    async def test_bad_identity_response_does_not_trigger_usage(self):
        for body in (b'{"data":{"scopes":["read:x"],"scopes":["read:x"]}}',
                     b'{"data":{"scopes":["read:x"]}}' + b" " * 32768, b"not json"):
            self.custom[WHO] = httpx.Response(200, content=body)
            self.assertNotIn("verified", (await self.check())["X connection"])
        self.assertNotIn(USAGE, self.urls())

    async def test_paid_mixed_or_charged_usage_is_not_verified(self):
        for field, bad in (("balance", 2000), ("tier", "paid"), ("reserved", 1)):
            with self.subTest(field=field), patch.dict(self.usage, {field: bad}):
                self.assertEqual((await self.check())["X connection"], "Weir free-only check failed")
        self.headers["x-credits-charged"] = "1"
        self.assertEqual((await self.check())["X connection"], "Free usage check unavailable")
        self.usage.update(balance=10, available=10)
        self.usage["freeGrant"]["remaining"] = 10
        self.assertEqual((await self.check())["X connection"], "Free usage check unavailable")

    async def test_charged_or_ambiguous_identity_stops_before_usage(self):
        for charged in ("1", "-1", "0.0", "0, 0", ""):
            with self.subTest(charged=charged):
                self.requests.clear()
                self.custom[WHO] = httpx.Response(200, headers={"x-credits-charged": charged},
                                                  json={"data": {"scopes": self.scopes}})
                self.assertEqual((await self.check())["X connection"], "Free identity check unavailable")
                self.assertCountEqual(self.urls(), [ME, WHO])

    async def test_optional_credit_receipts_must_match_the_free_grant(self):
        for identity, usage, valid in (("1998", "1998", True), ("1998", "0", False),
                                       ("0", "1998", False), ("1998", "1998, 1998", False)):
            with self.subTest(identity=identity, usage=usage):
                self.requests.clear()
                self.custom[WHO] = httpx.Response(
                    200, headers={"x-credits-charged": "0", "x-credits-remaining": identity},
                    json={"data": {"scopes": self.scopes}})
                self.headers["x-credits-remaining"] = usage
                status = (await self.check())["X connection"]
                self.assertEqual(status, "Weir verified · 1,998 free credits at last check"
                                 if valid else "Free usage check unavailable")
                self.assertCountEqual(self.urls(), [ME, WHO, USAGE])

    async def test_bot_must_match_exact_integer_id_and_bot_flag(self):
        for info in ({"id": 123455}, {"id": "123456"}, {"is_bot": 1}, {"is_bot": False}):
            with self.subTest(info=info), patch.dict(self.bot, info):
                rows = await self.check()
                self.assertEqual(rows["Channel sizes"], "Bot identity not verified")
                self.assertIn("Weir verified", rows["X connection"])

    async def test_console_redacts_network_errors_without_touching_local_profile(self):
        self.custom.update({ME: RuntimeError(BOT), WHO: TimeoutError(KEY)})
        output = io.StringIO()
        with patch("data.social_access.refresh_social_access"), \
                patch.object(checks.httpx, "AsyncClient", return_value=self.client()), redirect_stdout(output):
            await checks.check_local()
        printed = output.getvalue()
        self.assertIn("Bot check unavailable", printed)
        self.assertIn("Weir identity unavailable", printed)
        self.assertIn("No searches or trades requested.", printed)
        self.assertNotIn(BOT, printed)
        self.assertNotIn(KEY, printed)
        self.assertCountEqual(self.urls(), [ME, WHO])
