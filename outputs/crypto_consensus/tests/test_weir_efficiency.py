"""In-memory Weir pages, paired Telegram evidence and real temporary quota journals."""
import asyncio
import tempfile
import unittest
from email.utils import formatdate
from pathlib import Path
from unittest.mock import patch

import httpx

from agents.common import Context
from agents.market import x_sentiment
from core.models import Candidate, Plan
from data import social, tg_guest, tg_stream, weir, weir_quota as quota
from tests.test_weir import BASE, END, KEY, MINT, NOW, post


def recent(n=10):
    return [post(i, 25 * i) for i in range(1, n + 1)]


def older(n=5):
    return [post(i + 20, 300 + 25 * i) for i in range(1, n + 1)]


class PageEfficiency(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.env = {"ENABLE_WEIR": "true", "WEIR_API_KEY": KEY, "WEIR_DAILY_CREDITS": "50"}
        for module in (social, weir):
            self.enterContext(patch.object(module, "getenv", self.env.get))
        for module in (social.time, weir, quota):
            self.enterContext(patch.object(module, "time", return_value=NOW))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(quota, "_PATH", Path(folder) / "quota.sqlite3"))
        self.pages = []
        self.requests = []
        self.charged = 0
        self.page = 0
        self.second_sent = asyncio.Event()
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.MockTransport(self.handler)))

    def handler(self, request):
        self.requests.append(request)
        headers = {"Date": formatdate(NOW, usegmt=True)}
        left = BASE["balance"] - self.charged
        if request.method == "GET":
            usage = dict(BASE, balance=left, available=left,
                         freeGrant=dict(BASE["freeGrant"], remaining=left))
            return httpx.Response(200, json={"data": usage, "meta": {"requestId": "usage"}},
                                  headers=headers)
        rows = self.pages[self.page]
        self.page += 1
        bill = len(rows) + 1
        self.charged += bill
        headers.update({"x-credits-charged": str(bill), "x-credits-remaining": str(left - bill)})
        meta = {"requestId": str(self.page), "nextCursor": None}
        if self.page < len(self.pages):
            meta["nextCursor"] = "opaque"
        if self.page == 2:
            self.second_sent.set()
        return httpx.Response(200, json={"data": rows, "meta": meta}, headers=headers)

    async def scan(self, *pages):
        self.pages = pages
        token = Candidate(MINT, "DEMO", 1., NOW)
        out = await social.enrich_social(self.client, token, x_reader=weir.weir_reader)
        vote = await x_sentiment(Context(out, Plan(.50, .10), NOW, 10., 10., 0))
        return out, vote["vote"]

    async def test_no_member_posts_dont_force_impossible_second_page(self):
        self.env.update(TELEGRAM_CONSENT_CONFIRMED="true", ENABLE_TELEGRAM_BOT="true",
                        ENABLE_TELEGRAM_MEMBER="true")
        # The ninth current author is followed by a raw, excluded older quote.
        # The next page can supply only older posts, never author number ten.
        first = recent(9) + [dict(post(20, 301), quotedPost={})]
        with patch.object(tg_guest, "enabled", return_value=True), patch.object(
                tg_guest, "sample", return_value=([], NOW, "No opt-ins for this mint")) as tg:
            out, vote = await self.scan(first, older())
        tg.assert_called_once_with(MINT, NOW)
        self.assertEqual((out.x_status, out.x_at, out.x_independent, vote),
                         (weir._SPARSE, None, None, "NO"))
        self.assertEqual((self.page, self.charged), (1, 11))
        self.assertTrue(quota.usage_text(50).startswith("11 free credits used or reserved"))
        usage, search = self.requests
        self.assertEqual(usage.extensions["timeout"]["read"], 4)
        self.assertEqual(usage.extensions["timeout"]["connect"], 3)
        self.assertEqual(search.extensions["timeout"]["read"], 4)
        self.assertEqual(search.extensions["timeout"]["connect"], 2)

    async def test_two_windows_cannot_share_the_last_slots(self):
        quota.seed_usage(32, observed_at=NOW - 3600)  # At most 8 + 8 including a full last page.
        first = recent(8)
        first[-1]["author"] = first[-2]["author"] = first[-3]["author"]
        out, vote = await self.scan(first, [])
        self.assertEqual((out.x_status, vote, self.charged, self.page), (weir._SPARSE, "NO", 9, 1))
        self.assertTrue(quota.usage_text(50).startswith("41 free credits used or reserved"))

    async def test_latest_first_rejects_a_stale_page(self):
        out, vote = await self.scan([post(1, 106)], [])
        self.assertEqual((out.x_status, vote, self.charged, self.page), (weir._SPARSE, "NO", 2, 1))
        # A different mint did not return bad posts. It was never queried.
        with self.assertRaises(weir.WeirUnavailable) as wait:
            await weir.weir_reader(self.client, "1" * 32, END)
        self.assertEqual((wait.exception.status, len(self.requests)), (weir._COOL, 2))

    async def test_split_timestamp_can_appear_on_both_pages_and_reach_yes(self):
        first = recent(8) + [post(9, 300)]
        out, vote = await self.scan(first, [post(10, 300), *older(8)])
        self.assertEqual((out.x_velocity_pct, out.x_independent, vote, self.page), (25., 10, "YES", 2))

    async def test_all_valid_partitions_keep_their_cursor_at_exact_freshness_boundary(self):
        posts = [post(i + 1, 105 + i * 10) for i in range(10)] + older(8)
        for split in range(1, len(posts)):
            first = posts[:split]
            rows = weir._rows(first, MINT, END)
            cutoff = min(weir._stamp(p["createdAt"]) for p in first)
            self.assertTrue(social.x_page_possible(rows, MINT, END, cutoff, len(posts) - split, NOW),
                            f"Lost a valid completion after row {split}")

    async def test_slow_telegram_cannot_lose_its_page_two_copy_check(self):
        self.env.update(ENABLE_TELEGRAM_BOT="true", TELEGRAM_CONSENT_CONFIRMED="true")

        async def telegram(end):
            await self.second_sent.wait()
            words = social.normalize_words(post(30)["text"], MINT)
            return [{"sender_id": "4", "id": "8", "posted_at": end - 45,
                     "mint": MINT, "phrase_id": tg_stream.phrase_id(words)}], end

        with patch.object(tg_guest, "enabled", return_value=False), patch.object(
                tg_stream, "telegram_rows", side_effect=telegram):
            out, vote = await self.scan([post(1, 301)], [post(30, 350)])
        self.assertEqual((self.page, out.tg_x_copies, out.tg_independent, vote), (2, 1, 0, "NO"))

    async def test_copied_words_cannot_turn_eleven_percent_growth_into_thirty_three(self):
        clones = [dict(post(i, i - 8), text=f"Copy this {MINT} @user{i}") for i in (11, 12)]
        out, vote = await self.scan(clones + recent(), older(9))
        self.assertEqual((out.x_mentions, out.x_independent, out.x_velocity_pct, out.x_bot_pct, vote),
                         (12, 10, 11.11, 16.67, "NO"))

    async def test_copied_words_cannot_refresh_stale_independent_posts(self):
        clones = [dict(post(i, i - 8), text=f"Copy this {MINT} @user{i}") for i in (11, 12)]
        stale = [post(i, 110 + i * 10) for i in range(1, 11)]
        out, vote = await self.scan(clones + stale + older())
        self.assertEqual((out.x_status, out.x_at, out.x_velocity_pct, vote),
                         ("no fresh mentions", None, None, "NO"))

    async def test_copied_words_cannot_fill_previous_window(self):
        previous = older()
        previous[-1]["text"] = previous[-2]["text"]
        out, vote = await self.scan(recent() + previous)
        self.assertEqual((out.x_status, out.x_at, vote), ("needs two active 5m windows", None, "NO"))

    async def test_large_prior_baseline_proves_further_older_posts_cannot_fix_growth(self):
        out, vote = await self.scan(recent() + older(9), [])
        self.assertEqual((out.x_status, vote, self.page, self.charged), (weir._SPARSE, "NO", 1, 20))

    async def test_older_posts_cannot_dilute_known_coordination(self):
        clones = [dict(post(i, i - 8), text=f"Copy this {MINT} @user{i}") for i in range(11, 15)]
        out, vote = await self.scan(clones + recent() + older(1), older()[1:])
        self.assertEqual((out.x_status, vote, self.page), (weir._SPARSE, "NO", 1))

    async def test_exact_quarter_coordinated_still_permits_second_page(self):
        clones = [dict(post(i, i - 10), text=f"Copy this {MINT} @user{i}") for i in range(11, 15)]
        # Twelve independent authors plus four copies in the recent window.
        first = clones + recent() + [post(15, 275), post(16, 299)] + older(1)
        out, vote = await self.scan(first, older(9)[1:])
        self.assertEqual((out.x_bot_pct, out.x_independent, vote, self.page), (25., 12, "YES", 2))
