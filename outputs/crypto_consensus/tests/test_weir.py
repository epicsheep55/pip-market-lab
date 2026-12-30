"""Synthetic Weir responses only. No live network, authentication, or user files."""
import asyncio
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime
from email.utils import formatdate
from pathlib import Path
from unittest.mock import patch

import httpx

from data import weir, weir_quota as quota


NOW = int(datetime(2026, 12, 15, 16, tzinfo=UTC).timestamp())
END = NOW - 15
MINT = "So11111111111111111111111111111111111111112"
KEY = "weir_test_fake-key-for-offline-fixtures"
BASE = {
    "balance": 1500, "reserved": 0, "available": 1500,
    "freeGrant": {"remaining": 1500, "granted": 2000,
                  "resetsAt": "2027-01-01T00:00:00.000Z"},
    "spendingPaused": False, "tier": "free", "referralCredits": None,
}


def post(i, age=45):
    return {
        "id": str(i), "author": {"id": str(i + 123)},
        "text": f"Public observation {i} about {MINT}",
        "inReplyToId": None, "quotedPost": None, "retweetedPost": None,
        "createdAt": datetime.fromtimestamp(END - age, UTC).isoformat(),
    }


class FreeReader(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.env = {"ENABLE_WEIR": "true", "WEIR_API_KEY": KEY, "WEIR_DAILY_CREDITS": "50"}
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(quota, "_PATH", self.folder / "initial.sqlite3"))
        self.enterContext(patch.object(quota, "time", return_value=NOW))
        self.db = 0
        self.enterContext(patch.object(weir, "getenv", self.env.get))
        self.wall = self.enterContext(patch.object(weir, "time", return_value=NOW))
        self.tick = self.enterContext(patch.object(weir, "monotonic", return_value=2000))
        self.usage = deepcopy(BASE)
        self.rows = [post(2), post(1, 600)]
        self.meta = {"requestId": "test-search", "nextCursor": None}
        self.seen = []
        self.usage_headers, self.post_headers = {}, {}
        self.override = None

    async def handler(self, request):
        self.seen.append(request)
        await asyncio.sleep(0)
        if self.override:
            return self.override(request)
        headers = {"Date": formatdate(self.wall.return_value, usegmt=True)}
        if request.url.path == "/v1/usage":
            return httpx.Response(200, json={"data": self.usage, "meta": {"requestId": "test"}},
                                  headers=headers | self.usage_headers)
        charged = 1 + len(self.rows)
        headers.update({"x-credits-charged": str(charged),
                        "x-credits-remaining": str(self.usage["balance"] - charged)})
        return httpx.Response(200, json={"data": self.rows, "meta": self.meta},
                              headers=headers | self.post_headers)

    async def client(self, shared=False):
        # Independent examples have separate ledgers unless a restart is being tested.
        if not shared:
            self.db += 1
            quota._PATH = self.folder / f"quota-{self.db}.sqlite3"
        return await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.MockTransport(self.handler), follow_redirects=True))

    def used(self):
        with closing(sqlite3.connect(quota._PATH)) as db:
            return db.execute("SELECT sum(coalesce(billed, held)) FROM quota").fetchone()[0]

    def paginate(self, pages, extra=False, after_first=None):
        credit = 1500
        count = 0

        def handler(request):
            nonlocal credit, count
            headers = {"Date": formatdate(NOW, usegmt=True)}
            if request.method == "GET":
                usage = dict(BASE, balance=credit, available=credit,
                             freeGrant=dict(BASE["freeGrant"], remaining=credit))
                if after_first and count:
                    usage.update(after_first)
                return httpx.Response(200, json={"data": usage, "meta": {"requestId": "usage"}},
                                      headers=headers)
            rows = pages[count]
            count += 1
            if isinstance(rows, Exception):
                raise rows
            credit -= len(rows) + 1
            headers.update({"x-credits-charged": str(len(rows) + 1),
                            "x-credits-remaining": str(credit)})
            meta = {"requestId": f"page-{count}", "nextCursor": None}
            if count < len(pages) or extra:
                meta["nextCursor"] = f"opaque.value={count}"
            return httpx.Response(200, json={"data": rows, "meta": meta}, headers=headers)

        self.override = handler

    async def blocked(self, status=None, client=None, mint=MINT, end=END):
        with self.assertRaises(weir.WeirUnavailable) as cm:
            await weir.weir_reader(client or await self.client(), mint, end)
        self.assertIn(cm.exception.status, weir.WEIR_STATUSES)
        self.assertNotIn(KEY, str(cm.exception))
        if status:
            self.assertEqual(cm.exception.status, status)

    async def test_two_fixed_requests_only_and_minimal_ephemeral_rows(self):
        client = await self.client()
        header, rows = await weir.weir_reader(client, MINT, END)
        usage, search = self.seen
        self.assertEqual([(r.method, str(r.url)) for r in self.seen], [
            ("GET", "https://api.weirapp.io/v1/usage"),
            ("POST", "https://api.weirapp.io/v1/x/search")])
        for request in (usage, search):
            self.assertEqual(request.headers["Authorization"], "Bearer " + KEY)
            self.assertNotIn(KEY, str(request.url))
            self.assertNotIn(KEY.encode(), request.content)
        self.assertNotIn("authorization", client.headers)
        self.assertEqual(json.loads(search.content), {
            "phrase": MINT, "query": "-filter:nativeretweets -filter:quote", "onlyOriginal": True,
            "sort": "latest", "limit": 20,
            "since": datetime.fromtimestamp(END - 600, UTC).isoformat(),
            "until": datetime.fromtimestamp(END, UTC).isoformat()})
        self.assertEqual(header, {"type": "coverage", "from": END - 600,
                                  "through": END, "events": 2})
        self.assertEqual(rows[1], {"id": "1", "sender_id": "124", "posted_at": END - 600,
                                   "text": post(1)["text"]})

    async def test_end_to_end_x_only_aggregate_no_secret_or_post_body(self):
        from core.models import Candidate
        from data import social

        self.enterContext(patch.object(social, "getenv", self.env.get))
        self.enterContext(patch.object(social.time, "time", return_value=NOW))
        self.rows = [post(i, i * 27) for i in range(1, 11)]
        self.rows += [post(i, i * 35) for i in range(11, 16)]
        client = await self.client()
        token = Candidate(MINT, "DEMO", 1.0, NOW)
        out = await social.enrich_social(client, token, x_reader=weir.weir_reader)
        self.assertEqual((out.x_status, out.x_mentions, out.x_independent, out.x_velocity_pct),
                         ("activity observed", 10, 10, 100.0))
        self.assertEqual((out.tg_status, out.tg_mentions), ("off", None))
        self.assertNotIn(KEY, str(out))
        self.assertNotIn("Public observation", str(out))
        wait = await social.enrich_social(client, token, x_reader=weir.weir_reader)
        self.assertEqual(wait.x_status, "Weir free sample cooling down")
        self.assertIsNone(wait.x_mentions)
        self.assertEqual(len(self.seen), 2)

    async def test_terminal_full_page_needs_explicit_completion_and_exact_receipt(self):
        self.rows = [post(i, 10 + i * 12) for i in range(1, 13)]
        self.rows += [post(i, 315 + i * 10) for i in range(13, 21)]
        header, rows = await weir.weir_reader(await self.client(), MINT, END)
        self.assertEqual((header["events"], len(rows), self.used()), (20, 20, 21))
        self.meta.pop("nextCursor")
        for n in (20, 17, 0):
            self.rows = self.rows[:n]
            await self.blocked(weir._BAD)
            self.assertEqual(self.used(), n + 1)

    async def test_terminal_full_page_two_can_supply_last_independent_author(self):
        quota.seed_usage(32, observed_at=NOW - 3600)
        posts = [post(i, i * 27) for i in range(1, 11)]
        posts += [post(i, i * 35) for i in range(11, 16)]
        self.paginate([posts[:7] + [dict(post(33, 199), quotedPost={})], posts[7:]])
        header, rows = await weir.weir_reader(await self.client(shared=True), MINT, END)
        self.assertEqual((header["events"], len(rows), self.used()), (15, 15, 50))

    async def test_early_budget_leaves_20_credits_and_protects_priority_after_restart(self):
        rows = [post(i, i * 10) for i in range(1, 19)] + [post(i, 310+i) for i in range(19, 28)]
        self.paginate([rows[:9],rows[9:18],rows[18:]])
        client = await self.client()
        head, rows = await weir.weir_reader(client, MINT, END, early=True)
        self.assertEqual([json.loads(r.content)["limit"] for r in self.seen
                          if r.method == "POST"], [9, 9, 9])
        self.assertEqual((len(rows), self.used()), (27, 30))
        with self.assertRaises(quota.Cooling) as pause:
            quota.start(50, NOW + 1)
        # The third page checks the remaining free grant again. Advance to
        # the actual recorded cooldown, not a two-page estimate.
        later = NOW + 1 + pause.exception.seconds
        self.assertGreaterEqual(later, NOW + 28600)
        self.assertLess(later, NOW + 8 * 3600)
        with self.assertRaises(quota.ReservedForDecision):
            quota.start(50, later, early=True)
        decision = quota.start(50, later)
        self.assertEqual((decision.remaining, decision.size), (20, 9))

    async def test_early_empty_terminal_page_proves_complete_fifteen_post_sample(self):
        from agents.market import x_sentiment
        from core.models import Candidate
        from types import SimpleNamespace
        from data import social

        self.enterContext(patch.object(social, "getenv", self.env.get))
        self.enterContext(patch.object(social.time, "time", return_value=NOW))
        posts = [post(i, i*25) for i in range(1, 11)]
        posts += [post(i, i*35) for i in range(11, 16)]
        self.paginate([posts[:9], posts[9:], []])
        c = Candidate(MINT, "DEMO", 1., NOW)
        out = await social.enrich_social(await self.client(), c, x_reader=weir.weir_reader, early=True)
        vote = await x_sentiment(SimpleNamespace(token=out, now=NOW))
        self.assertEqual((vote["vote"], out.x_independent, self.used()), ("YES", 10, 18))
        self.assertEqual([r.method for r in self.seen], ["GET", "POST"]*3)
        first, second, last = [json.loads(r.content) for r in self.seen if r.method=="POST"]
        self.assertEqual(first["limit"], 9)
        self.assertEqual(second, dict(first, cursor="opaque.value=1"))
        self.assertEqual(last, dict(first, cursor="opaque.value=2"))
        self.assertEqual(out.x_at, END-25)

    async def test_early_third_page_enforces_receipt_free_tier_and_terminal(self):
        posts = [post(i, i*25) for i in range(1, 11)]
        posts += [post(i, i*35) for i in range(11, 16)]
        for reason, used in (("ongoing",18), ("repeat",17), ("bad receipt",27),
                             ("purchase",17), ("timeout",27), ("revoke",17)):
            with self.subTest(reason=reason):
                self.seen.clear()
                self.env["ENABLE_WEIR"] = "true"
                self.paginate([posts[:9], posts[9:], []], extra=reason=="ongoing")
                normal = self.override
                def respond(req):
                    received = normal(req)
                    if reason == "repeat" and len(self.seen)==4:
                        doc = received.json()
                        doc["meta"]["nextCursor"] = "opaque.value=1"
                        return httpx.Response(200, json=doc, headers=received.headers)
                    if len(self.seen)==5:
                        if reason=="purchase":
                            doc = received.json()
                            doc["data"]["tier"] = "t1"
                            return httpx.Response(200, json=doc, headers=received.headers)
                        if reason=="revoke":
                            self.env["ENABLE_WEIR"]="false"
                    if len(self.seen)==6:
                        if reason=="bad receipt":
                            received.headers["x-credits-charged"]="2"
                        if reason=="timeout":
                            raise httpx.ReadTimeout("no third page")
                    return received
                self.override=respond
                with self.assertRaises(weir.WeirUnavailable):
                    await weir.weir_reader(await self.client(), MINT, END, early=True)
                self.assertEqual(self.used(),used)
                self.assertLessEqual(len(self.seen),6)

    async def test_early_remaining_pages_preserve_short_first_page_and_bound(self):
        # The first page is short. Counting only one remaining page would
        # reject five earlier plus ten current before page two is requested.
        posts = [post(i,i*25) for i in range(1,11)]+[post(i,i*35) for i in range(11,16)]
        self.paginate([posts[:3], posts[3:9], posts[9:]])
        header,rows = await weir.weir_reader(await self.client(), MINT, END,
                                             needs_comparison=lambda: False, early=True)
        self.assertEqual((len(rows),header["events"],self.used()), (15,15,18))

    async def test_early_third_page_refuses_overlap_and_out_of_order_results(self):
        posts = [post(i,i*25) for i in range(1,11)]+[post(i,i*35) for i in range(11,16)]
        for invalid in (posts[-1],post(64,2)):
            self.paginate([posts[:9], posts[9:], [invalid]])
            with self.assertRaises(weir.WeirUnavailable):
                await weir.weir_reader(await self.client(),MINT,END,early=True)
            self.assertEqual(self.used(),19)

    async def test_no_early_call_without_unused_full_allowance(self):
        self.env.update(WEIR_DAILY_CREDITS="25")
        for limit in ("25", "50"):
            self.env["WEIR_DAILY_CREDITS"] = limit
            if limit == "50":
                quota.seed_usage(1, observed_at=NOW-3600)
            with self.assertRaises(weir.WeirUnavailable) as cm:
                await weir.weir_reader(await self.client(shared=True), MINT, END, early=True)
            self.assertEqual(cm.exception.status, weir._SAVED)
            self.assertFalse(self.seen)
        self.assertEqual(self.used(), 1)
        self.rows = []
        await weir.weir_reader(await self.client(shared=True), MINT, END)
        self.assertEqual(self.used(), 2)

    async def test_fresh_x_can_help_next_real_vote_but_never_counts_twice(self):
        from dataclasses import replace
        import os
        from core.pipeline import early_x_slot, x_slot
        from core.voting_engine import VotingEngine
        from data import social, x_window, mock
        from live.tokens import USDC
        from tests.test_balance_votes import _funded

        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.enterContext(patch.object(social.time, "time", return_value=NOW))
        clock = self.enterContext(patch.object(x_window, "time", return_value=NOW))
        elapsed = self.enterContext(patch.object(x_window, "monotonic", return_value=400))
        rows = [post(i, i * 20) for i in range(1, 11)]
        rows += [post(i, i * 35) for i in range(11, 16)]
        self.paginate([rows[:9], rows[9:]])
        client = await self.client()
        c = mock.strong(NOW, source="live", mint=MINT, quote_mint=USDC, ticket=.82,
                        dev_at=None, dev_prior_launches=None, whale_dominance_pct=66,
                        x_link="https://x.com/Example", x_at=None, x_mentions=None, x_independent=None,
                        tg_at=None, tg_mentions=None, tg_independent=None, tg_x_copies=None,
                        tg_forwarded=None, social_at=None, social_mentions=None,
                        social_velocity_pct=None, bot_pct=None)
        book = _funded("8.27", armed=True, authorized=True, pending=False)
        self.assertEqual(await early_x_slot([c], book, NOW), 0)
        nine = replace(c, whale_dominance_pct=40)
        self.assertIsNone(await early_x_slot([c, nine], book, NOW))
        self.assertEqual(await x_slot([c, nine], book, NOW), 1)
        for change in (dict(pending=True), dict(authorized=False), dict(armed=False),
                       dict(positions=[{}]), dict(reference_only=True), dict(equity=0)):
            self.assertIsNone(await early_x_slot([c], book | change, NOW))
        for change in (dict(top10_pct=55), dict(dev_dumps=1), dict(impact_pct=1.001),
                       dict(x_link="https://example.com"), dict(quote_at=NOW-61),
                       dict(btc_change_pct=-8), dict(migration_verified=False)):
            self.assertIsNone(await early_x_slot([replace(c, **change)], book, NOW))
        async def see(token, early=False):
            return await social.enrich_social(client, token, x_reader=weir.weir_reader,
                                              reuse_weir=True, early=early)
        first = await see(c, True)
        decision = (await VotingEngine().evaluate(first, book, NOW))[0]
        self.assertEqual((decision.yes, decision.approved, first.x_independent), (9, False, 10))
        for change in (dict(faults=("fault",)),dict(vetoes=("RUG_GUARD",)),dict(yes=8)):
            x_window.mark_near_miss(client, first, replace(decision, **change))
            self.assertIsNone(x_window._WINDOWS[client].revisit)
        x_window.mark_near_miss(client, first, decision)
        saved = x_window._WINDOWS[client]
        self.assertIsNotNone(saved.revisit)
        self.assertNotIn(KEY, str(saved))
        self.assertNotIn("observation", str(saved.sample))
        self.assertNotIn("124", [p.author for p in saved.sample.posts])
        clock.return_value += 30
        social.time.time.return_value += 30
        elapsed.return_value += 30
        updated = replace(nine,observed_at=NOW+30,quote_full=False,quote_pool="",quote_mint_in_scope="")
        for missed in (nine, replace(updated,pair="other"),replace(updated,quote_mint="other")):
            self.assertFalse(x_window.take_revisit(client, [missed], NOW+30))
            self.assertFalse(x_window.take_revisit(client, [updated], NOW+30))
            x_window._WINDOWS[client] = saved
        self.assertEqual(x_window.take_revisit(client,[updated],NOW+30), ((nine.mint, nine.pair),))
        self.assertFalse(x_window.take_revisit(client,[updated],NOW+30))
        second = await see(nine)
        self.assertEqual((len(self.seen), self.used(), first.x_at, second.x_at), (4, 17, END-20, END-20))
        self.assertIn("X window reused", second.notes)
        decision = (await VotingEngine().evaluate(second, book, NOW+30))[0]
        self.assertEqual((decision.yes, decision.approved), (10, True))
        for change in (dict(pair="other", quote_pool="other"), dict(mint="X"*40, quote_mint_in_scope="X"*40)):
            self.assertIsNone((await see(replace(nine, **change))).x_at)
            self.assertNotIn(client, x_window._WINDOWS)
            self.assertIsNone((await see(nine)).x_at)
            x_window._WINDOWS[client] = saved
        self.assertIsNone((await see(replace(nine, quote_pool="other"))).x_at)
        self.assertNotIn(client, x_window._WINDOWS)
        x_window._WINDOWS[client] = saved
        elapsed.return_value += 46
        self.assertIsNone((await see(nine)).x_at)
        self.assertNotIn(client, x_window._WINDOWS)
        self.assertEqual(self.used(), 17)

    async def test_credentials_and_filters_before_io(self):
        for key in ("", KEY + "\nInvalid", "non_weir_key_1234567890"):
            self.env["WEIR_API_KEY"] = key
            await self.blocked("Weir needs a free key")
        self.env["WEIR_API_KEY"] = KEY
        for option in ("ENABLE_X_SOCIAL", "ENABLE_X_EXPORT", "ENABLE_WEIR"):
            self.env[option] = "false" if option == "ENABLE_WEIR" else "true"
            await self.blocked("Weir off")
            self.env.pop(option)
        self.env["ENABLE_WEIR"] = "true"
        for mint in ("", MINT + '"', "A" * 33, "B" * 44 + "B"):
            await self.blocked(mint=mint)
        for end in (NOW - 121, NOW + 1, True, float("nan")):
            await self.blocked(end=end)
        self.assertEqual(self.seen, [])

    async def test_any_purchased_mixed_reserved_ambiguous_or_held_balance_prevents_search(self):
        grant = BASE["freeGrant"]
        for change in (
                {"tier": "t1"}, {"reserved": 1}, {"available": 0},
                {"balance": 1501}, {"balance": 1500.0}, {"freeGrant": None},
                {"spendingPaused": True}, {"reserved": False},
                {"spendingPaused": 0}, {"unknownCredit": 1}, {"referralCredits": {}},
                {"freeGrant": dict(grant, remaining=1501)},
                {"freeGrant": dict(grant, granted=1000)},
                {"freeGrant": dict(grant, resetsAt="2026-12-01T00:00:00Z")},
                {"freeGrant": dict(grant, resetsAt="2027-01-01T00:00:00")},
                {"freeGrant": dict(grant, remaining=25), "balance": 25, "available": 25}):
            with self.subTest(change=change):
                self.usage = BASE | change
                await self.blocked()
        for name in BASE:
            self.usage = {k: v for k, v in BASE.items() if k != name}
            await self.blocked()
        self.assertTrue(self.seen)
        self.assertTrue(all(r.method == "GET" for r in self.seen))

    async def test_reject_cached_balance_and_unsafe_responses(self):
        for hdr in ({"Age": "2"}, {"Date": formatdate(NOW - 31, usegmt=True)},
                    {"Content-Encoding": "unknown"}, {"Content-Length": "1000001"},
                    {"x-credits-remaining": "100"}, {"x-credits-charged": "1"}):
            self.usage_headers = hdr
            await self.blocked()
        self.assertTrue(all(r.method == "GET" for r in self.seen))

    async def test_revoke_while_usage_request_is_running(self):
        def revoke(request):
            self.env["ENABLE_WEIR"] = "false"
            return httpx.Response(200, json={"data": BASE, "meta": {"requestId": "test"}},
                                  headers={"Date": formatdate(NOW, usegmt=True)})

        self.override = revoke
        await self.blocked("Weir off")
        self.assertEqual([r.method for r in self.seen], ["GET"])

    async def test_malformed_rows_cutoff_duplicates_and_pagination(self):
        good = post(4)
        for rows in ([post(1, 601)], [post(1, 0)], [good, good], [good, dict(good, text="new")],
                     [dict(good, author={})], [dict(good, text=None)],
                     [dict(good, createdAt="2026-12-15T15:59:00")],
                     [{k: v for k, v in good.items() if k != "retweetedPost"}],
                     [post(i + 1) for i in range(21)], [post(i + 1) for i in range(25)]):
            self.rows = rows
            await self.blocked("Weir result incomplete")
        self.rows = [good]
        for cursor in ("", "a b", False):
            self.meta["nextCursor"] = cursor
            await self.blocked("Weir result incomplete")

    async def test_skip_quoted_forwarded_replies_and_false_mint_matches(self):
        self.rows += [dict(post(3), inReplyToId="123"), dict(post(4), quotedPost={}),
                      dict(post(5), retweetedPost={}), dict(post(6), text="RT @user " + MINT),
                      dict(post(7), text=MINT.lower()), dict(post(8), text=MINT + "x")]
        header, rows = await weir.weir_reader(await self.client(), MINT, END)
        self.assertEqual(header["events"], 2)
        self.assertEqual([r["id"] for r in rows], ["2", "1"])

    async def test_billing_must_reconcile(self):
        for change in ({"x-credits-remaining": "1496"}, {"x-credits-charged": "0"}):
            self.post_headers = change
            await self.blocked("Weir free-only check failed")

    async def test_no_retry_or_redirect_and_no_provider_text(self):
        for status in (302, 401, 402, 403, 429, 500):
            self.override = lambda r: httpx.Response(status, text=KEY,
                                                     headers={"Location": "https://invalid.test/"})
            await self.blocked()
        self.assertEqual(len(self.seen), 6)
        self.assertTrue(all(r.url.host == "api.weirapp.io" for r in self.seen))

        def failed(request):
            raise httpx.ReadError(KEY)

        self.override = failed
        await self.blocked("Weir unavailable")

    async def test_concurrent_callers_share_usage_gate_and_pace_by_grant(self):
        client = await self.client()
        results = await asyncio.gather(*(
            weir.weir_reader(client, MINT, END) for _ in range(4)), return_exceptions=True)
        self.assertEqual(sum(isinstance(r, tuple) for r in results), 1)
        self.assertEqual(len(self.seen), 2)
        self.tick.return_value += 1801
        await self.blocked("Weir free sample cooling down", client)
        self.tick.return_value += 1500
        self.wall.return_value += 3301
        self.rows = []
        await weir.weir_reader(client, MINT, END + 3301)
        self.assertEqual(len(self.seen), 4)

    async def test_empty_search_uses_one_credit_and_minimum_cooldown(self):
        client = await self.client()
        self.rows = []
        header, rows = await weir.weir_reader(client, MINT, END)
        self.assertEqual((header["events"], rows), (0, []))
        self.tick.return_value += 1799
        await self.blocked("Weir free sample cooling down", client)
        self.tick.return_value += 1
        self.wall.return_value += 1800
        await weir.weir_reader(client, MINT, END + 1800)
        self.assertEqual(len(self.seen), 4)

    async def test_backoff_does_not_repeat_402_or_ignore_retry_after(self):
        for status, expected in ((402, "Weir free credits low"), (429, "Weir rate limited")):
            client = await self.client()
            self.override = lambda r: httpx.Response(status, headers={"Retry-After": "7200"})
            await self.blocked(expected, client)
            self.tick.return_value += 3600
            await self.blocked(expected, client)
        self.assertEqual(len(self.seen), 2)

    async def test_no_daily_authorization_means_no_credentials_sent_or_journal(self):
        del self.env["WEIR_DAILY_CREDITS"]
        await self.blocked("Weir daily limit off")
        for value in ("0", "", "01", "51", "-1", "25.0", "+25", "XX", "２５"):
            self.env["WEIR_DAILY_CREDITS"] = value
            await self.blocked("Weir daily limit off")
        self.assertEqual(self.seen, [])
        self.assertEqual(list(self.folder.iterdir()), [])

    async def test_one_post_then_empty_page_and_cross_restart_cooldown(self):
        client = await self.client()
        quota.seed_usage(2, observed_at=NOW - 1800)
        self.paginate([[post(1)], []])
        header, rows = await weir.weir_reader(client, MINT, END)
        self.assertEqual((header["events"], len(rows), self.used()), (1, 1, 5))
        self.assertEqual([r.method for r in self.seen], ["GET", "POST", "GET", "POST"])
        first, second = (json.loads(self.seen[i].content) for i in (1, 3))
        self.assertEqual(first["limit"], 20)
        self.assertEqual(second, dict(first, cursor="opaque.value=1"))
        await self.blocked("Weir free sample cooling down", await self.client(shared=True))
        self.assertEqual(len(self.seen), 4)

    async def test_two_page_sample_with_twenty_five_credit_limit(self):
        self.env["WEIR_DAILY_CREDITS"] = "25"
        for seed, limit in ((0, 11), (2, 10)):
            client = await self.client()
            if seed:
                quota.seed_usage(seed, observed_at=NOW - 3600)
            self.paginate([[post(i, i * 25) for i in range(1, limit + 1)],
                           [post(i, i * 35) for i in range(limit + 1, 16)]])
            header, rows = await weir.weir_reader(client, MINT, END)
            self.assertEqual(json.loads(self.seen[-1].content)["limit"], limit)
            self.assertEqual((header["events"], len(rows), self.used()), (15, 15, seed + 17))

    async def test_no_search_or_usage_lookup_if_daily_room_cannot_fit_fifteen_posts(self):
        client = await self.client()
        quota.seed_usage(33, observed_at=NOW - 3600)
        await self.blocked("Weir daily allowance too low for a 15-post sample", client)
        self.assertEqual(self.seen, [])
        self.assertEqual(self.used(), 33)

    async def test_smallest_viable_sample_can_still_produce_a_real_voter_yes(self):
        from agents.common import Context
        from agents.market import x_sentiment
        from core.models import Candidate, Plan
        from data import social

        self.enterContext(patch.object(social, "getenv", self.env.get))
        self.enterContext(patch.object(social.time, "time", return_value=NOW))
        client = await self.client()
        quota.seed_usage(32, observed_at=NOW - 3600)
        posts = [post(i, i * 27) for i in range(1, 11)]
        posts += [post(i, i * 35) for i in range(11, 16)]
        self.paginate([posts[:8], posts[8:]])
        token = Candidate(MINT, "DEMO", 1., NOW)
        out = await social.enrich_social(client, token, x_reader=weir.weir_reader)
        vote = await x_sentiment(Context(out, Plan(.50, .10), NOW, 10., 10., 0))
        self.assertEqual((vote["vote"], out.x_independent, self.used()), ("YES", 10, 49))
        first, second = (json.loads(r.content) for r in self.seen if r.method == "POST")
        self.assertEqual(first["limit"], 8)
        self.assertEqual(first["phrase"], MINT)
        self.assertEqual(first["query"], "-filter:nativeretweets -filter:quote")
        self.assertEqual(second, dict(first, cursor="opaque.value=1"))

    async def test_filtered_first_page_can_make_second_page_useless(self):
        client = await self.client()
        quota.seed_usage(32, observed_at=NOW - 3600)
        self.env["ENABLE_TELEGRAM_PUBLIC"] = "true"  # Channel sizes never use post text.
        # With 8+8 as the maximum, losing two rows to reposts ends this attempt.
        first = [post(i) for i in range(1, 7)] + [dict(post(i), retweetedPost={}) for i in (7, 8)]
        self.paginate([first, []])
        await self.blocked("Weir result incomplete · too few eligible posts to finish", client)
        self.assertEqual([r.method for r in self.seen], ["GET", "POST"])
        self.assertEqual(self.used(), 41)
        await self.blocked("Weir free sample cooling down", await self.client(shared=True))
        self.assertEqual(len(self.seen), 2)

    async def test_sparse_x_finishes_copy_check_for_consented_telegram_posts(self):
        from agents.common import Context
        from agents.market import tg_scanner
        from core.models import Candidate, Plan
        from data import social, tg_stream

        self.env.update(ENABLE_TELEGRAM_BOT="true", TELEGRAM_CONSENT_CONFIRMED="true")
        self.enterContext(patch.object(social, "getenv", self.env.get))
        self.enterContext(patch.object(social.time, "time", return_value=NOW))
        client = await self.client()
        quota.seed_usage(32, observed_at=NOW - 3600)
        self.paginate([[post(1)], []])
        # Ten nominal authors, but one repeats the only observed X post.
        rows = [{"id": str(i), "sender_id": str(i), "mint": MINT,
                 "posted_at": NOW - (i * 27 if i <= 10 else i * 35),
                 "phrase_id": tg_stream.phrase_id(social.normalize_words(post(i)["text"], MINT))}
                for i in range(1, 16)]
        token = Candidate(MINT, "DEMO", 1., NOW)
        with patch.object(tg_stream, "telegram_rows", return_value=(rows, NOW)):
            out = await social.enrich_social(client, token, x_reader=weir.weir_reader)
        vote = await tg_scanner(Context(out, Plan(.50, .10), NOW, 10., 10., 0))
        self.assertEqual((out.tg_x_copies, out.tg_independent, vote["vote"]), (1, 9, "NO"))
        self.assertIsNone(out.x_at)
        self.assertEqual((len(self.seen), self.used()), (4, 35))

    async def test_no_partial_evidence_when_cursor_remains_or_pages_overlap(self):
        for second, extra in (([], True), ([post(1)], False), ([post(2, 10)], False),
                              ([post(i + 2, 300) for i in range(20)], True)):
            self.paginate([[post(1)], second], extra=extra)
            await self.blocked("Weir result incomplete")
            self.assertEqual(self.used(), 3 + len(second))

    async def test_free_only_eligibility_rechecked_on_page_two(self):
        for change in ({"tier": "t1"}, {"reserved": 1}, {"balance": 1497,
                       "available": 1497, "freeGrant": dict(BASE["freeGrant"], remaining=1497)}):
            self.seen.clear()
            self.paginate([[post(1)], []], after_first=change)
            await self.blocked("Weir free-only check failed")
            self.assertEqual([r.method for r in self.seen], ["GET", "POST", "GET"])
            self.assertEqual(self.used(), 2)

    async def test_timeout_and_bad_receipt_keep_maximum_reservation(self):
        self.post_headers = {"x-credits-remaining": "1"}
        await self.blocked("Weir free-only check failed")
        self.assertEqual(self.used(), 21)
        self.paginate([[post(1)], httpx.ReadTimeout("synthetic")])
        await self.blocked("Weir unavailable")
        self.assertEqual(self.used(), 2 + 21)

    async def test_interrupted_post_remains_charged_at_maximum_and_cannot_restart(self):
        posted = asyncio.Event()

        async def handler(request):
            if request.method == "GET":
                return await self.handler(request)
            posted.set()
            await asyncio.Event().wait()

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            work = asyncio.create_task(weir.weir_reader(client, MINT, END))
            await asyncio.wait_for(posted.wait(), 3)
            work.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await work
        self.assertEqual(self.used(), 21)
        await self.blocked("Weir free sample cooling down", await self.client(shared=True))
        self.assertEqual(self.used(), 21)

    async def test_disabling_during_search_uses_receipt_but_discards_the_result(self):
        self.paginate([[post(1)]])
        fetch = self.override

        def revoke(request):
            if request.method == "POST":
                self.env["WEIR_DAILY_CREDITS"] = "0"
            return fetch(request)

        self.override = revoke
        await self.blocked("Weir daily limit off")
        self.assertEqual(self.used(), 2)

    async def test_multiple_clients_share_one_reservation_before_io(self):
        clients = [await self.client(shared=True) for _ in range(5)]
        results = await asyncio.gather(*(weir.weir_reader(client, MINT, END)
                                         for client in clients), return_exceptions=True)
        self.assertEqual(sum(isinstance(r, tuple) for r in results), 1)
        self.assertEqual(self.used(), 3)
        self.assertEqual(len(self.seen), 2)
