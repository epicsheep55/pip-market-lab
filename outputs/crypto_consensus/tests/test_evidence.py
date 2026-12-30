"""Offline coverage for wallet flow, stale data, history and social evidence."""
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from agents.common import Context
from agents.market import social_sentiment
from core.models import Candidate, MAX_AGE, Plan
from data import evidence

MINT = "A" * 44
POOL = "B" * 44
DEV = "C" * 44
BUYER = "D" * 44
SMALL = "E" * 44
OTHER = "F" * 44
NOW = 1_800_000_015


def swap(uid, wallet, amount, age, price=1):
    attrs = {
        "tx_from_address": wallet,
        "tx_hash": uid,
        "block_timestamp": datetime.fromtimestamp(NOW - age, UTC).isoformat(),
        "is_anomalous": False,
        "from_token_address": MINT if amount < 0 else OTHER,
        "to_token_address": MINT if amount > 0 else OTHER,
        "volume_in_usd": str(abs(amount)),
        "price_to_in_usd" if amount > 0 else "price_from_in_usd": str(price),
    }
    return {"id": uid, "attributes": attrs}


def sample():
    return [
        swap("1", BUYER, 500, 98, 1),
        swap("2", SMALL, 100, 72, 1.1),
        swap("3", BUYER, -100, 64, 1.2),
        swap("4", OTHER, -50, 23, 1.5),
        swap("5", SMALL, 50, 2, 2),
    ]


class Evidence(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "observations.json"
        self.enterContext(patch.object(evidence, "OBSERVATIONS", self.file))
        self.now = NOW
        self.enterContext(patch.object(evidence, "time", SimpleNamespace(
            time=lambda: self.now, monotonic=lambda: self.now - NOW)))
        self.candidate = Candidate(MINT, "TEST", 2, NOW, creator=DEV, pair=POOL)

    async def run_feed(self, rows, report=None, status=200):
        def handler(request):
            self.assertEqual(request.url.path, f"/api/v2/networks/solana/pools/{POOL}/trades")
            return httpx.Response(status, json={"data": rows})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await evidence.enrich(client, self.candidate, report)

    async def test_deduplication_offset_and_completed_closes(self):
        rows = sample()
        c = await self.run_feed([*reversed(rows), rows[0], None, {"attributes": {}}])
        self.assertEqual(c.whale_net_usd, 400)
        self.assertEqual(c.whale_wallets, 1)
        self.assertEqual(c.wash_pct, 25)
        self.assertEqual(c.buy_share_pct, 81.25)
        self.assertEqual(c.closes, (1, 1.2, 1.5))
        self.assertIsNone(c.dev_rugs)
        self.assertIsNone(c.dev_dumps)
        self.assertIsNone(c.bot_pct)

    async def test_social_velocity_and_smart_wallet_config(self):
        self.file.write_text(json.dumps({
            "smart_wallets": [SMALL, []],
            "social": {MINT: {"as_of": NOW, "source": "x+telegram", "previous_5m": 10,
                              "mentions_5m": 25, "suspected_bot_5m": 5}},
            "creators": {DEV: {"as_of": NOW, "rugs": 0, "dumps": 0}},
        }))
        c = await self.run_feed(sample())
        self.assertEqual((c.social_velocity_pct, c.bot_pct, c.social_mentions), (150, 20, 25))
        self.assertEqual(c.social_at, NOW)
        self.assertIn("Social: user-provided x+telegram aggregates", c.notes)
        self.assertEqual((c.whale_net_usd, c.whale_wallets), (550, 2))
        self.assertEqual((c.dev_rugs, c.dev_dumps), (0, 0))

    async def test_user_aggregate_minimum_and_expiry_at_ballot(self):
        row = {"as_of": NOW - MAX_AGE, "source": "x", "previous_5m": 5,
               "mentions_5m": 12, "suspected_bot_5m": 0}
        self.file.write_text(json.dumps({"social": {MINT: row}}))
        c = await self.run_feed([])
        ctx = Context(c, Plan(25, .5), NOW, 500, 500, 0)
        self.assertEqual((await social_sentiment(ctx))["vote"], "YES")
        self.assertEqual((await social_sentiment(replace(ctx, now=NOW + .1)))["vote"], "NO")
        for invalid in ({"previous_5m": 1}, {"previous_5m": True}, {"mentions_5m": 4},
                        {"as_of": NOW + 100}, {"suspected_bot_5m": 13}):
            wrong = dict(row, **invalid)
            self.file.write_text(json.dumps({"social": {MINT: wrong}}))
            self.assertIsNone((await self.run_feed([])).social_mentions)

    async def test_local_zeros_cannot_overwrite_upstream_adverse_flags(self):
        self.file.write_text(json.dumps({"creators": {DEV: {"as_of": NOW, "rugs": 0, "dumps": 0}}}))
        self.candidate = replace(self.candidate, dev_rugs=2, dev_dumps=1)
        c = await self.run_feed([])
        self.assertEqual((c.dev_rugs, c.dev_dumps), (2, 1))

    async def test_rejects_unrelated_stale_and_nonfinite_swaps(self):
        unrelated = swap("other", OTHER, 10000, 12)
        unrelated["attributes"]["to_token_address"] = OTHER
        anomalous = swap("anomaly", SMALL, 9999, 16)
        anomalous["attributes"]["is_anomalous"] = True
        c = await self.run_feed([unrelated, anomalous, swap("stale", BUYER, 1000, MAX_AGE + 1),
                                 swap("future", DEV, -1000, -30), swap("bad", DEV, float("inf"), 10)])
        self.assertIsNone(c.whale_net_usd)
        self.assertIsNone(c.wash_pct)
        self.assertIsNone(c.dev_dumps)
        self.assertEqual(c.closes, ())

    async def test_reports_do_not_mask_negative_evidence(self):
        self.file.write_text(json.dumps({"creators": {DEV: {"as_of": NOW, "rugs": 0, "dumps": 0}}}))
        report = {"mint": MINT, "creator": DEV, "creatorTokens": [
            {"mint": OTHER, "rugged": True}, {"mint": OTHER, "rugged": True}, {}]}
        c = await self.run_feed([swap("1", DEV, -500, 5)], report)
        self.assertEqual((c.dev_rugs, c.dev_dumps), (1, 1))
        self.assertIsNone(c.wash_pct)

    async def test_incomplete_records_and_stale_sidecars_fail_closed(self):
        self.file.write_text(json.dumps({
            "social": {MINT: {"as_of": NOW - MAX_AGE - 1, "source": "telegram",
                              "previous_5m": 100, "mentions_5m": 200, "suspected_bot_5m": 1}},
            "creators": {DEV: {"as_of": NOW + 1, "rugs": 0, "dumps": 0}},
        }))
        report = {"mint": MINT, "creator": DEV, "creatorTokens": [
            {"mint": OTHER, "rugged": False}, {}]}
        c = await self.run_feed([], report, status=429)
        self.assertIsNone(c.social_mentions)
        self.assertIsNone(c.dev_rugs)
        self.assertIsNone(c.dev_dumps)
        self.assertIn("GeckoTerminal: HTTP 429", c.notes)

    async def test_corrupt_sidecar_does_not_drop_live_tape(self):
        self.file.write_text("{")
        c = await self.run_feed(sample())
        self.assertIsNone(c.bot_pct)
        self.assertEqual(c.whale_net_usd, 400)

    async def test_duplicate_aggregate_keys_and_repeated_launch_cannot_clear_creator(self):
        self.file.write_text('{"creators":{"' + DEV + '":{"as_of":' + str(NOW)
                             + ',"rugs":2,"rugs":0,"dumps":0}}}')
        row = {"mint": OTHER, "creator": DEV, "rugged": False, "dumped": False}
        report = {"mint": MINT, "creator": DEV, "creatorTokens": [row, row]}
        c = await self.run_feed([], report)
        self.assertIsNone(c.dev_rugs)
        self.assertIsNone(c.dev_dumps)
        report["creatorTokens"][0] = dict(row, rugged=True)
        c = await self.run_feed([], report)
        self.assertEqual(c.dev_rugs, 1)
        self.assertIsNone(c.dev_dumps)

    async def test_buy_ratio_uses_usd_instead_of_trade_count(self):
        buys = [swap(str(i), BUYER, 1, i) for i in range(4)]
        sparse = await self.run_feed(buys)
        self.assertIsNone(sparse.buy_share_pct)
        c = await self.run_feed([*buys, swap("sale", OTHER, -96, 6)])
        self.assertAlmostEqual(c.buy_share_pct, 4)
        self.assertEqual(c.wash_pct, 0)
        all_buys = await self.run_feed([*buys, swap("fifth", OTHER, 4, 6)])
        self.assertEqual(all_buys.buy_share_pct, 100)

    async def test_creator_split_and_stale_sale_window(self):
        sales = [swap(str(i), DEV, -50, 180 + i) for i in range(5)]
        for event in sales:
            event["attributes"]["tx_hash"] = "same-tx-separate-swaps"
        incomplete = await self.run_feed([*sales[:4], sales[0], swap("expired", DEV, -100, 301)])
        self.assertIsNone(incomplete.dev_dumps)
        c = await self.run_feed(sales)
        self.assertEqual(c.dev_dumps, 1)
        self.assertIsNone(c.buy_share_pct)
        self.assertIsNone(c.wash_pct)
        self.assertIsNone(c.whale_net_usd)

    async def test_creator_sales_accumulate_across_scans_and_expire(self):
        first = swap("1", DEV, -125, 40)
        second = swap("2", DEV, -125, 10)
        replies = [[first], [first], [second]]

        def handler(request):
            if replies:
                return httpx.Response(200, json={"data": replies.pop(0)})
            return httpx.Response(503)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            async def scan(c=self.candidate):
                return await evidence.enrich(client, c, None)

            self.assertIsNone((await scan()).dev_dumps)
            self.assertIsNone((await scan()).dev_dumps)
            self.assertEqual((await scan()).dev_dumps, 1)
            self.assertIsNone((await scan(replace(self.candidate, mint=OTHER))).dev_dumps)
            self.assertIsNone((await scan(replace(self.candidate, creator=OTHER))).dev_dumps)
            self.now = NOW + 260
            self.assertEqual((await scan()).dev_dumps, 1)
            self.now += 1
            self.assertIsNone((await scan()).dev_dumps)

    async def test_adverse_history_cache_does_not_refresh_during_outage(self):
        report = {"mint": MINT, "creator": DEV,
                  "creatorTokens": [{"mint": OTHER, "rugged": True}]}
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
            known = await evidence.enrich(client, self.candidate, report)
            self.assertEqual(known.dev_rugs, 1)
            self.now = NOW + 299
            cached = await evidence.enrich(client, self.candidate, None)
            self.assertEqual(cached.dev_rugs, 1)
            self.assertIsNone(cached.dev_dumps)
            independent = await self.run_feed([])
            self.assertIsNone(independent.dev_rugs)
            self.now += 2
            self.assertIsNone((await evidence.enrich(client, self.candidate, None)).dev_rugs)

    async def test_cooldown_applies_across_pools_until_retry_after(self):
        calls = []

        def handler(request):
            calls.append(request.url.path)
            if len(calls) == 1:
                return httpx.Response(429, headers={"Retry-After": "45"})
            return httpx.Response(200, json={"data": sample()})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            self.assertEqual(await evidence._fetch(client, POOL), ([], "HTTP 429"))
            self.now += 44
            self.assertEqual(await evidence._fetch(client, OTHER), ([], "HTTP 429 cooldown"))
            self.assertEqual(len(calls), 1)
            self.now += 1
            self.assertEqual(await evidence._fetch(client, OTHER), (sample(), "ok"))
            self.assertEqual(len(calls), 2)
        self.assertEqual(evidence._retry_after(formatdate(self.now + 91, usegmt=True)), 91)
        for bad in ("not-a-date", "NaN", "-2", "Infinity", ""):
            self.assertEqual(evidence._retry_after(bad), 60)
        self.assertEqual(evidence._retry_after("10000000"), 86400)

    async def test_response_limit_checks_header_and_actual_bytes(self):
        for header in ("1000001", "0"):
            response = httpx.Response(200, headers={"content-length": header},
                                      content=b"x" * (evidence.MAX_RESPONSE + 1))
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as client:
                self.assertEqual(await evidence._fetch(client, POOL), ([], "oversized tape"))
