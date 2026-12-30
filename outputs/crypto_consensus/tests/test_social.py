"""All requests go to an in-memory transport. No real keys, messages or API calls."""
import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from agents.common import Context
from agents.market import social_sentiment
from core.models import Candidate, Plan
from data import social
from data.tg_stream import TelegramUnavailable, phrase_id
from data.weir import WeirUnavailable

NOW = 1_780_000_000
MINT = "Ao9" * 14
SAMPLE = Candidate(MINT, "SAMPLE", 0.001, NOW, notes=("audit",))


def sample():
    ages = [600, 540, 460, 390, 320, 300, 250, 200, 175, 130, 100, 75, 40]
    return [
        {"id": str(i), "author_id": f"a{i}", "created_at": social._utc(NOW - 15 - age),
         "text": f"Discussion {i} about {MINT}"}
        for i, age in enumerate(ages)
    ]


def exported():
    return [
        {"id": row["id"], "sender_id": row["author_id"], "mint": MINT,
         "posted_at": social.datetime.fromisoformat(row["created_at"]).timestamp() + 15}
        for row in sample()
    ]


def authored(label="Original observation"):
    return [dict(row, text=f"{label} {row['id']} on {MINT}") for row in exported()]


class SocialTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.config = {}
        self.enterContext(patch.object(social, "getenv", self.config.get))
        self.enterContext(patch.object(social, "_x_resume", 0))
        self.enterContext(patch.object(social.time, "time", return_value=NOW))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "telegram.jsonl"
        self.enterContext(patch.object(social, "_EXPORT", self.path))
        self.x_path = self.path.parent / "x.jsonl"
        self.ledger = self.path.parent / "x-usage.sqlite3"
        self.enterContext(patch.object(social, "_X_EXPORT", self.x_path))
        self.enterContext(patch.object(social, "_X_LEDGER", self.ledger))
        self.calls = []
        self.response = self.ok(sample())

        async def handler(request):
            self.calls.append(request)
            await asyncio.sleep(0)
            if isinstance(self.response, Exception):
                raise self.response
            return self.response

        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
        )

    @staticmethod
    def ok(rows, **meta):
        return httpx.Response(200, json={"data": rows, "meta": {"result_count": len(rows), **meta}})

    def enable_x(self):
        self.config.update(ENABLE_X_SOCIAL="true", X_BEARER_TOKEN="dummy-for-tests",
                           X_DAILY_POST_LIMIT="2000")

    def export(self, rows):
        self.config.update(ENABLE_TELEGRAM_EXPORT="true", TELEGRAM_CONSENT_CONFIRMED="true")
        if rows and rows[0].get("type") == "coverage":
            rows = [dict({"public": True, "consented": True}, **rows[0]), *rows[1:]]
        else:
            start = min((int(row["posted_at"]) for row in rows), default=NOW - 600)
            rows = [{"type": "coverage", "from": start, "through": NOW,
                     "events": len(rows), "public": True, "consented": True}, *rows]
        self.path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")

    def x_export(self, rows, **header):
        self.config.update(ENABLE_X_EXPORT="true")
        cursor = {"type": "coverage", "from": NOW - 600, "through": NOW, "events": len(rows)}
        self.x_path.write_text("\n".join(map(json.dumps, [dict(cursor, **header), *rows])),
                               encoding="utf-8")

    async def test_no_network_without_opt_in_or_for_demo_invalid_and_existing_inputs(self):
        self.config.update(X_BEARER_TOKEN="dummy-for-tests")
        self.assertIs(await social.enrich_social(self.client, SAMPLE), SAMPLE)
        self.enable_x()
        self.config.update(ENABLE_TELEGRAM_EXPORT="true")
        for c in [replace(SAMPLE, source="mock"), replace(SAMPLE, mint='bad" query'),
                  replace(SAMPLE, social_mentions=12, social_velocity_pct=50, bot_pct=5)]:
            self.assertIs(await social.enrich_social(self.client, c), c)
        self.assertFalse(self.calls)

    async def test_x_request_filters_and_distinct_velocity(self):
        self.enable_x()
        rows = sample()
        rows += [rows[-1], dict(rows[-1], id="101", text=MINT + "x"),
                 dict(rows[-1], id="102", text=MINT.lower()),
                 dict(rows[-1], id="103", created_at=social._utc(NOW + 20))]
        self.response = self.ok(rows)
        result = await social.enrich_social(self.client, SAMPLE)
        r, = self.calls
        self.assertEqual((r.method, r.url.host, r.url.path), ("GET", "api.x.com", "/2/tweets/search/recent"))
        self.assertEqual(r.headers["Authorization"], "Bearer dummy-for-tests")
        self.assertEqual(r.url.params["query"], f'"{MINT}" -is:retweet')
        self.assertEqual(r.url.params["start_time"], social._utc(NOW - 615))
        self.assertEqual(r.url.params["end_time"], social._utc(NOW - 15))
        self.assertNotIn("dummy-for-tests", str(r.url))
        self.assertNotIn("dummy-for-tests", str(self.client.headers))
        self.assertEqual((result.social_mentions, result.social_velocity_pct, result.bot_pct), (8, 60, 0))
        self.assertEqual(result.social_at, NOW - 55)
        self.assertEqual(result.notes[0], "audit")
        self.assertEqual((result.x_mentions, result.x_velocity_pct, result.x_bot_pct), (8, 60, 0))
        self.assertEqual((result.x_at, result.x_earliest_at), (NOW - 55, NOW - 615))
        self.assertIsNone(result.tg_mentions)
        self.assertEqual(result.tg_status, "off")

    async def test_wording_and_repeated_senders(self):
        self.enable_x()
        rows = sample()
        rows[-1]["author_id"] = rows[-2]["author_id"]
        rows[-3]["text"] = f"BoOsT! {MINT} https://a.example"
        rows[-4]["text"] = f"boost {MINT} https://b.example"
        self.response = self.ok(rows)
        result = await social.enrich_social(self.client, SAMPLE)
        self.assertEqual((result.social_mentions, result.social_velocity_pct, result.bot_pct), (7, 40, 50))
        self.assertEqual((result.x_independent, result.x_bot_pct), (5, 50))

    async def test_missing_sparse_stale_partial_and_truncated_fail_closed(self):
        self.enable_x()
        for response in [
            self.ok(sample(), next_token="has-more"), self.ok(sample(), result_count=80),
            self.ok(sample() * 8), self.ok(sample()[1:]), self.ok(sample()[:-3]),
            self.ok([dict(row, author_id="one") for row in sample()]),
            self.ok(sample() + [dict(sample()[1], author_id="changed")]),
            httpx.Response(200, json={"errors": [{"title": "partial"}]}),
            httpx.Response(200, content=b'{"errors":["missing"],"errors":null,"meta":{}}'),
            httpx.Response(200, content=b"not json"),
            httpx.Response(302, headers={"Location": "https://example.invalid"}),
            httpx.ReadTimeout("dummy-for-tests"), TimeoutError("dummy-for-tests"),
        ]:
            self.response = response
            before = len(self.calls)
            result = await social.enrich_social(self.client, SAMPLE)
            self.assertEqual(len(self.calls), before + 1)
            self.assertNotIn("dummy-for-tests", repr(result))
            self.assertIsNone(result.social_mentions)
            self.assertIsNone(result.bot_pct)

    async def test_429_queued_and_future_requests_stay_local(self):
        self.enable_x()
        self.response = httpx.Response(429, headers={"retry-after": "80", "x-rate-limit-reset": str(NOW + 150)})
        results = await asyncio.gather(*(social.enrich_social(self.client, SAMPLE) for _ in range(5)))
        self.assertEqual(len(self.calls), 1)
        self.assertGreater(social._x_resume - social.time.monotonic(), 145)
        self.assertTrue(all("rate limited" in r.notes[-1] for r in results))

    async def test_telegram_exact_text_and_metadata_only(self):
        rows = exported()
        rows[-1].pop("mint")
        rows[-1]["text"] = f"A post about {MINT}."
        self.export(rows + [dict(rows[3], id="other", mint="other")])
        result = await social.enrich_social(self.client, SAMPLE)
        self.assertEqual((result.social_mentions, result.social_velocity_pct, result.bot_pct), (8, 60, 0))
        self.assertFalse(self.calls)
        self.assertNotIn("A post", repr(result))
        for raw in [b"{", b" " * (social._MAX_BYTES + 1)]:
            self.path.write_bytes(raw)
            self.assertIsNone((await social.enrich_social(self.client, SAMPLE)).social_mentions)

    async def test_both_sources_must_cover_both_windows(self):
        self.enable_x()
        # X has a 15-second indexing delay. This export covers both start times.
        self.export([dict(exported()[0], id="older", posted_at=NOW - 620), *exported()])
        result = await social.enrich_social(self.client, SAMPLE)
        self.assertEqual((result.social_mentions, result.social_velocity_pct), (16, 60))
        self.assertEqual(result.social_at, NOW - 55)
        context = Context(result, Plan(25, .5), NOW, 500, 500, 0)
        self.assertEqual((await social_sentiment(context))["vote"], "YES")
        self.assertEqual((await social_sentiment(replace(context, now=NOW + 66)))["vote"], "NO")
        self.export(exported()[-6:])
        self.response = self.ok(sample())
        second = await social.enrich_social(self.client, SAMPLE)
        self.assertIsNone(second.social_mentions)
        self.assertIsNone(second.tg_mentions)
        self.assertEqual(second.x_mentions, 8)
        self.assertEqual(len(self.calls), 2)  # Incomplete Telegram cannot silence X.

    async def test_x_rolling_export_is_independent_and_does_not_spend_api_credit(self):
        rows = authored()
        self.x_export([*rows, rows[-1], dict(rows[0], id="other", text=MINT + "z")])
        c = await social.enrich_social(self.client, SAMPLE)
        self.assertEqual((c.x_mentions, c.x_independent, c.x_velocity_pct, c.x_bot_pct), (8, 8, 60, 0))
        self.assertEqual((c.x_at, c.x_earliest_at), (NOW - 40, NOW - 600))
        self.assertEqual(c.x_status, "activity observed")
        self.assertEqual(c.tg_status, "off")
        self.assertIsNone(c.tg_mentions)
        self.assertFalse(self.calls)
        self.assertFalse(self.ledger.exists())
        self.assertNotIn("Original observation", repr(c))

    async def test_x_export_requires_coverage_consistent_identity_and_unique_json_keys(self):
        rows = authored()
        for bad in [{"events": 5}, {"through": NOW + 1}, {"through": NOW - 121},
                    {"from": NOW - 599}, {"from": False}]:
            self.x_export(rows, **bad)
            self.assertIsNone((await social.enrich_social(self.client, SAMPLE)).x_mentions)
        for other in [dict(rows[-1], sender_id="other"), dict(rows[-1], id=" "),
                      dict(rows[-1], sender_id=True), dict(rows[-1], posted_at=NOW + 1),
                      dict(rows[-1], forwarded="false"), dict(rows[-1], id="untrusted\nidentifier")]:
            self.x_export([*rows, other])
            result = await social.enrich_social(self.client, SAMPLE)
            self.assertIsNone(result.x_mentions)
            self.assertIsNone(result.x_independent)
            self.assertNotIn("untrusted", repr(result))
        self.x_path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        self.assertIn("coverage", (await social.enrich_social(self.client, SAMPLE)).x_status)
        self.x_export(rows)
        self.x_path.write_text(self.x_path.read_text().replace('"id": "1"', '"id": "2","id": "1"'))
        self.assertIsNone((await social.enrich_social(self.client, SAMPLE)).x_mentions)
        self.assertFalse(self.calls)

    async def test_each_api_and_export_pair_is_mutually_exclusive(self):
        self.x_export(authored())
        self.export(authored("Different words"))
        self.enable_x()
        self.config["ENABLE_TELEGRAM_BOT"] = "true"
        with patch("data.tg_stream.telegram_rows") as bot:
            c = await social.enrich_social(self.client, SAMPLE)
            bot.assert_not_awaited()
        self.assertIn("choose one", c.x_status)
        self.assertIn("choose one", c.tg_status)
        self.assertIsNone(c.x_mentions)
        self.assertIsNone(c.tg_mentions)
        self.assertFalse(self.ledger.exists())
        self.assertFalse(self.calls)

    async def test_telegram_survives_failed_x_and_does_not_claim_verified_copy_coverage(self):
        self.enable_x()
        self.export(authored())
        self.response = httpx.Response(429, content=b"private provider message")
        c = await social.enrich_social(self.client, SAMPLE)
        self.assertIn("rate limited", c.x_status)
        self.assertEqual((c.tg_mentions, c.tg_independent, c.tg_velocity_pct), (8, 8, 60))
        self.assertIsNone(c.x_mentions)
        self.assertIsNone(c.tg_x_copies)
        self.assertIsNone(c.social_mentions)
        self.assertNotIn("private provider message", repr(c))

    async def test_observed_x_copies_and_telegram_forwards_create_no_independent_evidence(self):
        x, tg = authored("First window"), authored("Another first window")
        for a, b in zip(x[-8:], tg[-8:], strict=True):
            a["text"] = f"BUY TODAY {MINT} @x_user https://x.invalid/{a['id']}"
            b["text"] = f"Ｂｕｙ, today! https://t.invalid/{MINT}?tracking={b['id']}"
        tg[-1]["forwarded"] = True
        tg[-2]["forward_origin"] = {"hidden_user": "private origin"}
        tg[-3]["is_automatic_forward"] = True
        self.x_export(x)
        self.export(tg)
        result = await social.enrich_social(self.client, SAMPLE)
        self.assertEqual((result.x_mentions, result.x_independent, result.x_bot_pct), (8, 0, 100))
        self.assertEqual((result.tg_forwarded, result.tg_x_copies, result.tg_independent), (3, 5, 0))
        self.assertIsNone(result.tg_mentions)
        self.assertIsNone(result.social_mentions)
        self.assertNotIn("BUY TODAY", repr(result))
        self.assertNotIn("private origin", repr(result))

    async def test_telegram_bot_fingerprints_share_the_x_copy_filter(self):
        self.enable_x()
        self.config.update(ENABLE_TELEGRAM_BOT="true", TELEGRAM_CONSENT_CONFIRMED="true")
        rows = exported()
        for row in rows:
            row["phrase_id"] = phrase_id(f"group discussion {row['id']}")
        rows[-1]["phrase_id"] = phrase_id(social.normalize_words(sample()[-1]["text"], MINT))
        rows[-2]["forwarded"] = True
        with patch("data.tg_stream.telegram_rows", return_value=(rows, NOW)) as read:
            c = await social.enrich_social(self.client, SAMPLE)
            read.assert_awaited_once_with(NOW)
        self.assertEqual((c.x_independent, c.tg_independent, c.tg_mentions), (8, 6, 6))
        self.assertEqual((c.tg_forwarded, c.tg_x_copies, c.tg_at), (1, 1, NOW - 100))
        self.assertNotIn(rows[-1]["phrase_id"], repr(c))
        self.assertNotIn("group discussion", repr(c))

    async def test_source_timeout_and_bot_warmup_cannot_block_x_or_reuse_old_evidence(self):
        self.x_export(authored())
        self.config.update(ENABLE_TELEGRAM_BOT="true", TELEGRAM_CONSENT_CONFIRMED="true")
        with patch("data.tg_stream.telegram_rows", side_effect=TelegramUnavailable("bot warming up (10m)")):
            c = await social.enrich_social(self.client, SAMPLE)
        self.assertEqual(c.tg_status, "bot warming up (10m)")
        self.assertEqual(c.x_mentions, 8)

        async def stalled(end):
            await asyncio.Event().wait()

        stale = replace(c, tg_at=NOW, tg_independent=8, tg_mentions=8, tg_velocity_pct=60, tg_bot_pct=0)
        with patch("data.tg_stream.telegram_rows", new=stalled), patch.object(social, "_SOURCE_TIMEOUT", .5):
            c = await social.enrich_social(self.client, stale)
        self.assertEqual(c.tg_status, "read timed out")
        self.assertEqual(c.x_mentions, 8)
        self.assertIsNone(c.tg_at)
        self.assertIsNone(c.tg_independent)
        self.assertIsNone(c.tg_mentions)
        self.assertIsNone(c.tg_velocity_pct)
        self.assertIsNone(c.tg_bot_pct)
        with patch("data.tg_stream.telegram_rows", side_effect=ValueError("private bot URL")):
            c = await social.enrich_social(self.client, c)
        self.assertNotIn("private bot URL", repr(c))
        self.assertEqual(c.x_independent, 8)
        self.config.clear()
        c = await social.enrich_social(self.client, c)
        self.assertEqual((c.x_status, c.tg_status), ("off", "off"))
        self.assertIsNone(c.x_mentions)
        self.assertIsNone(c.x_independent)
        self.assertIsNone(c.x_at)

    async def test_metadata_bare_addresses_and_legacy_totals_cannot_become_independent_evidence(self):
        self.x_export([dict(r, text=f"{MINT} https://short.invalid") for r in exported()])
        self.export([dict(r, phrase_id=phrase_id(str(r["id"]))) for r in exported()])
        c = await social.enrich_social(self.client, replace(
            SAMPLE, social_at=NOW, social_mentions=120, social_velocity_pct=80, bot_pct=1,
            notes=("Social: user-provided x+telegram aggregates",)))
        self.assertEqual(c.social_mentions, 120)
        self.assertEqual((c.x_independent, c.tg_independent), (0, 0))
        self.assertIsNone(c.x_mentions)
        self.assertIsNone(c.tg_mentions)
        self.assertIsNone(c.tg_x_copies)
        self.assertIn("wording", c.tg_status)
        self.assertFalse(self.calls)

    async def test_x_requires_budget_limit_even_with_bearer_and_opt_in(self):
        self.enable_x()
        for value in ("", "0", "-10", "10", "150", "10001", "100000", "1.0", "none"):
            self.config["X_DAILY_POST_LIMIT"] = value
            result = await social.enrich_social(self.client, SAMPLE)
            self.assertIsNone(result.social_mentions)
            self.assertIn("X_DAILY_POST_LIMIT", result.notes[-1])
        self.assertEqual(self.calls, [])
        self.assertFalse(self.ledger.exists())

    async def test_budget_persists_across_concurrent_clients_and_timeout(self):
        self.enable_x()
        self.config["X_DAILY_POST_LIMIT"] = "100"
        self.response = httpx.ReadTimeout("sensitive details")
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda req: self.calls.append(req) or self.ok(sample()))) as other:
            results = await asyncio.gather(
                social.enrich_social(self.client, SAMPLE), social.enrich_social(other, SAMPLE))
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.ledger.is_file())
        self.assertTrue(any("budget" in r.notes[-1] for r in results))
        self.assertNotIn(b"dummy-for-tests", self.ledger.read_bytes())
        self.assertNotIn(MINT.encode(), self.ledger.read_bytes())
        self.assertIsNone((await social.enrich_social(self.client, SAMPLE)).social_mentions)
        self.assertEqual(len(self.calls), 1)
        with patch.object(social.time, "time", return_value=NOW - 86400):
            result = await social.enrich_social(self.client, SAMPLE)
            self.assertIn("invalid", result.notes[-1])
        self.assertEqual(len(self.calls), 1)
        with patch.object(social.time, "time", return_value=NOW + 86400):
            await social.enrich_social(self.client, SAMPLE)
        self.assertEqual(len(self.calls), 2)

    async def test_unreadable_usage_ledger_does_not_attempt_network(self):
        self.enable_x()
        self.ledger.write_bytes(b"corrupt database")
        result = await social.enrich_social(self.client, SAMPLE)
        self.assertIn("ledger unavailable", result.notes[-1])
        self.assertFalse(self.calls)

    async def test_insufficient_credits_and_unauthorized_back_off(self):
        self.enable_x()
        for status in (401, 402, 403):
            self.response = httpx.Response(status)
            with patch.object(social, "_x_resume", 0):
                before = len(self.calls)
                await social.enrich_social(self.client, SAMPLE)
                await social.enrich_social(self.client, SAMPLE)
                self.assertEqual(len(self.calls), before + 1)

    async def test_telegram_coverage_cursor_prevents_truncation_and_rolls_windows(self):
        lag = 22
        rows = [dict(row, posted_at=row["posted_at"] - lag) for row in exported()]
        header = {"type": "coverage", "from": NOW - lag - 600,
                  "through": NOW - lag, "events": len(rows)}
        self.export([header, *rows])
        r = await social.enrich_social(self.client, SAMPLE)
        self.assertEqual((r.social_mentions, r.social_velocity_pct), (8, 60))
        for bad in [dict(header, events=len(rows) + 1), dict(header, through=NOW + 30),
                    dict(header, through=NOW - 140), dict(header, **{"from": NOW - 600})]:
            self.export([bad, *rows])
            result = await social.enrich_social(self.client, SAMPLE)
            self.assertIsNone(result.social_mentions)
        self.export(rows[1:])
        self.assertIsNone((await social.enrich_social(self.client, SAMPLE)).social_mentions)
        self.assertFalse(self.calls)

    async def test_private_desktop_and_unconsented_telegram_sources_are_never_used(self):
        self.config["ENABLE_TELEGRAM_EXPORT"] = "true"
        with patch.object(social, "_export") as load:
            c = await social.enrich_social(self.client, SAMPLE)
            self.assertIn("consent", c.tg_status)
            load.assert_not_called()
        self.config.clear()
        self.config["ENABLE_TELEGRAM_BOT"] = "true"
        with patch("data.tg_stream.telegram_rows") as bot:
            c = await social.enrich_social(self.client, SAMPLE)
            self.assertIn("consent", c.tg_status)
            bot.assert_not_awaited()
        self.config.clear()
        self.export(authored())
        good = self.path.read_text().splitlines()
        header = json.loads(good[0])
        for bad in [dict(header, public=False), dict(header, consented=False),
                    dict(header, public="yes"), {k: v for k, v in header.items() if k != "consented"}]:
            self.path.write_text("\n".join([json.dumps(bad), *good[1:]]))
            c = await social.enrich_social(self.client, SAMPLE)
            self.assertIsNone(c.tg_mentions)
            self.assertIn("consented", c.tg_status)
        for kind in ("private_group", "private_supergroup", "personal_chat", "private_channel"):
            self.path.write_text(json.dumps({"type": kind, "messages": [{"text": "private text"}]}))
            c = await social.enrich_social(self.client, SAMPLE)
            self.assertIsNone(c.tg_mentions)
            self.assertNotIn("private text", repr(c))
            self.export([dict(row, chat_type=kind) for row in authored()])
            self.assertIsNone((await social.enrich_social(self.client, SAMPLE)).tg_mentions)
        self.assertFalse(self.calls)

    async def test_injected_reader_shares_exact_time_identity_and_copy_checks(self):
        rows = [dict(r, posted_at=r["posted_at"] - 15) for r in authored("Provider")]
        header = {"type": "coverage", "from": NOW - 615, "through": NOW - 15, "events": len(rows)}
        reader = AsyncMock(return_value=(header, rows))
        tg = authored()
        tg[-1]["text"] = rows[-1]["text"]
        self.export(tg)
        c = await social.enrich_social(self.client, SAMPLE, x_reader=reader)
        reader.assert_awaited_once_with(self.client, MINT, NOW - 15)
        self.assertEqual((c.x_mentions, c.x_independent, c.x_at), (8, 8, NOW - 55))
        self.assertEqual((c.tg_x_copies, c.tg_mentions), (1, 7))
        for bad in [dict(header, events=-1), dict(header, through=NOW),
                    dict(header, **{"from": NOW - 600})]:
            reader.return_value = bad, rows
            c = await social.enrich_social(self.client, SAMPLE, x_reader=reader)
            self.assertIsNone(c.x_mentions)
            self.assertEqual(c.tg_mentions, 8)
        reader.return_value = header, [dict(r, sender_id=" ") for r in rows]
        c = await social.enrich_social(self.client, SAMPLE, x_reader=reader)
        self.assertIsNone(c.x_mentions)
        self.assertIsNone(c.tg_x_copies)
        self.assertFalse(self.calls)
        self.assertFalse(self.ledger.exists())

    async def test_external_reader_cannot_leak_provider_errors_or_overlap_x_api(self):
        reader = AsyncMock(side_effect=ValueError("secret-key-or-post"))
        result = await social.enrich_social(self.client, SAMPLE, x_reader=reader)
        self.assertNotIn("secret-key-or-post", repr(result))
        self.assertIsNone(result.x_mentions)
        reader.side_effect = WeirUnavailable("Weir free credits low")
        result = await social.enrich_social(self.client, SAMPLE, x_reader=reader)
        self.assertEqual(result.x_status, "Weir free credits low")
        reader.reset_mock()
        for flag in ("ENABLE_X_SOCIAL", "ENABLE_X_EXPORT"):
            self.config.clear()
            self.config[flag] = "true"
            c = await social.enrich_social(self.client, SAMPLE, x_reader=reader)
            self.assertIn("choose one", c.x_status)
            self.assertIsNone(c.x_mentions)
        reader.assert_not_awaited()
        self.config.update(ENABLE_X_SOCIAL="true", ENABLE_WEIR="true", ENABLE_X_EXPORT="false")
        result = await social.enrich_social(self.client, SAMPLE)
        self.assertIn("choose one", result.x_status)
        self.assertFalse(self.calls)

    async def test_an_empty_feed_is_distinct_from_disabled_missing_or_stale(self):
        empty = replace(SAMPLE, notes=("Social: no fresh, comparable mention counts",))
        c = await social.enrich_social(self.client, empty)
        self.assertEqual((c.x_status, c.tg_status), ("off", "off"))
        self.config.update(ENABLE_X_EXPORT="true")
        c = await social.enrich_social(self.client, empty)
        self.assertEqual(c.x_status, "export missing")
        self.assertIsNone(c.x_independent)
        self.x_export([])
        c = await social.enrich_social(self.client, empty)
        self.assertEqual(c.x_status, "no original mint mentions")
        self.assertEqual(c.x_independent, 0)
        self.x_export(authored()[:-3])
        c = await social.enrich_social(self.client, empty)
        self.assertEqual(c.x_status, "no fresh mentions")
        self.assertIsNone(c.x_at)
        self.assertIsNone(c.x_mentions)
        self.assertFalse(self.calls)

    async def test_english_claim_labels_count_unique_uncorroborated_phrases_only(self):
        rows = authored()
        rows[1]["text"] = rows[0]["text"]
        phrases = ["liquidity locked", "project migrated", "I think this launched",
                   "buy before listing", "was the pool opened?", "not listed",
                   "new mint announced", "new mint announced"]
        for row, text in zip(rows[-8:], phrases, strict=True):
            row["text"] = f"{text} {MINT}"
        self.x_export(rows)
        c = await social.enrich_social(self.client, SAMPLE)
        self.assertEqual((c.x_claims, c.x_opinions, c.x_unclear), (2, 2, 2))
        self.assertEqual(c.x_earliest_at, NOW - 460)
        self.assertEqual(c.x_independent, 6)
        self.assertNotIn("liquidity locked", repr(c))
        self.assertNotIn("verified", c.x_status)
