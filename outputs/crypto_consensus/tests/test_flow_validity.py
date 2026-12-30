"""Offline checks for trade identity, scope, and provider response integrity."""
import asyncio
import gzip
import json
import unittest
from dataclasses import replace
from itertools import permutations
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from core.pipeline import trade_samples
from data import evidence
from tests.test_flow_evidence import (
    A, B, C, CREATOR, D, E, F, MINT, NOW, POOL, QUOTE, TOKEN, event, sample,
)


def tape(rows):
    return evidence._tape(rows, MINT, CREATOR, set(), NOW, pool=POOL, quote=QUOTE)[0]


class TradeIdentity(unittest.TestCase):
    def test_conflicting_signer_under_a_duplicate_id_disqualifies_all_tx_fills(self):
        first = event(10, E, 300)
        tx = first["attributes"]["tx_hash"]
        conflict = event(10, F, 300)
        second = event(11, E, 100, tx_hash=tx)
        clean = sample()[:4]
        for order in permutations((first, conflict, second)):
            self.assertNotIn("flow_at", tape([*clean, *order]))
        # The two distinct fills from one signer count once each, even on retry.
        for order in permutations((first, first, second)):
            result = tape([*clean, *order])
            self.assertEqual((result["whale_net_usd"], result["flow_wallets"]), (1200, 4))

    def test_out_of_scope_conflicts_cannot_hide_an_offsetting_sale(self):
        rows = sample()
        expected = tape(rows)
        tx = rows[1]["attributes"]["tx_hash"]
        for change in ({"age": 301}, {"age": -1}, {"pool_address": F},
                       {"to_token_address": F}, {"from_token_address": F}):
            for uid in (2, 12):
                conflict = event(uid, E, -100, tx_hash=tx, **change)
                for ordered in ([conflict, *rows], [*rows, conflict]):
                    with self.subTest(change=change, uid=uid):
                        self.assertEqual(tape(ordered), expected)

    def test_identical_fill_with_disputed_outer_pool_is_ambiguous(self):
        clean = sample()[:4]
        fill = event(10, E, 300)
        other = dict(fill, pool_address=F)
        for order in ((fill, other), (other, fill)):
            self.assertNotIn("flow_at", tape([*clean, *order]))
        retry = dict(fill, pool_address=POOL)
        self.assertEqual(tape([*clean, fill, retry]), tape([*clean, fill]))

    def test_ambiguous_buy_cannot_make_a_sibling_sale_standalone(self):
        clean = [event(i, A, 10) for i in range(1, 6)]
        sale = event(6, E, -50)
        tx = sale["attributes"]["tx_hash"]
        buy = event(7, E, 50, tx_hash=tx)
        for siblings in ([buy, dict(buy, pool_address=F)],
                         [event(7, E, 50, tx_hash=tx, from_token_address=None)],
                         [event(7, E, -50, tx_hash=tx, kind="buy")]):
            for order in ([sale, *siblings], [*reversed(siblings), sale]):
                result = tape([*clean, *order])
                self.assertEqual((result["seller_wallets"], result["sale_at"]), (0, None))
        foreign = event(7, E, 50, tx_hash=tx, from_token_address=F)
        self.assertEqual(tape([*clean, sale, foreign])["seller_wallets"], 1)

    def test_status_timezone_and_numeric_format_retries_keep_one_sale(self):
        rows = sample()
        sale = rows[1]
        t = sale["attributes"]
        retry = dict(sale, attributes=dict(t, status="finalized", volume_in_usd=200,
                                            block_timestamp=t["block_timestamp"].replace("+00:00", "Z")))
        for order in ([*rows, retry], [retry, *rows]):
            self.assertEqual(tape(order), tape(rows))

    def test_boolean_dollars_do_not_compare_equal_to_one(self):
        clean = sample()[:4]
        good = event(9, E, 1, volume_in_usd=1)
        bad = event(9, E, 1, volume_in_usd=True)
        for order in ((good, bad), (bad, good)):
            self.assertNotIn("flow_at", tape([*clean, *order]))

    def test_invalid_dollars_on_an_executed_fill_keep_only_creator_warning(self):
        for amount in ("-5", "NaN", "inf", None, "1e-1000000", "2_50", "1000000000000.00001"):
            rows = [*sample(), event(7, A, -5, volume_in_usd=amount), event(8, CREATOR, -250)]
            with self.subTest(amount=amount):
                self.assertEqual(tape(rows), {"dev_dumps": 1})


class PrimaryResponse(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(evidence, "_read_observations", return_value={}))
        self.enterContext(patch.object(evidence, "time",
                                      SimpleNamespace(time=lambda: NOW, monotonic=lambda: 0)))
        self.backup = self.enterContext(patch.object(evidence, "shrine_fallback",
                                                     AsyncMock(return_value=sample())))

        async def skip(client, c, *args, **kwargs):
            return c

        self.enterContext(patch.object(evidence, "observe_launch", skip))

    async def scan(self, payload, status=200, headers=None, token=TOKEN):
        transport = httpx.MockTransport(lambda _: httpx.Response(status, content=payload,
                                                                 headers=headers))
        async with httpx.AsyncClient(transport=transport) as client:
            return await evidence.enrich(client, token, None)

    async def test_successful_primary_retry_replaces_the_previous_backup_label(self):
        prior = await self.scan("", 429)
        self.assertTrue(any(" / Shrine: " in note for note in prior.notes))
        prior = replace(prior, notes=(*prior.notes, "Unrelated audit note"))
        c = await self.scan(json.dumps({"data": sample()}), token=prior)
        self.assertIn("Unrelated audit note", c.notes)
        self.assertEqual(sum(note.startswith("GeckoTerminal: ") for note in c.notes), 1)
        summary = trade_samples([c], [{"at": NOW}])
        self.assertIn("primary limited for 0", summary)
        self.assertIn("backup data for 0", summary)

    async def test_invalid_or_partial_primary_does_not_switch_providers(self):
        good = json.dumps({"data": sample()})
        for status, payload in ((206, good), (200, good[:-1]), (200, '{"data":[],"data":[]}'),
                                (200, good[:-1] + ',"bad":NaN}')):
            with self.subTest(status=status, suffix=payload[-16:]):
                c = await self.scan(payload, status)
                self.assertIsNone(c.flow_at)
                self.backup.assert_not_awaited()
        outage = await self.scan("", 503)
        self.assertEqual(outage.whale_net_usd, 800)
        self.backup.assert_awaited_once()

    async def test_partial_content_with_200_cannot_score_or_switch_provider(self):
        good = json.dumps({"data": sample()})
        for headers in ({"Content-Range": "bytes 0-99/200"}, {"Content-Length": str(len(good)+1)}):
            self.assertIsNone((await self.scan(good, headers=headers)).flow_at)
            self.backup.assert_not_awaited()

    async def test_compression_and_transport_failures_are_distinct(self):
        compressed = gzip.compress(json.dumps({"data": sample()}).encode())
        headers = {"Content-Encoding": "gzip"}
        self.assertEqual((await self.scan(compressed, headers=headers)).whale_net_usd, 800)
        self.assertIsNone((await self.scan(b"bad gzip", headers=headers)).flow_at)
        self.backup.assert_not_awaited()

        def outage(request):
            raise httpx.ReadError("network unavailable", request=request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(outage)) as client:
            self.assertEqual((await evidence.enrich(client, TOKEN, None)).whale_net_usd, 800)
        self.backup.assert_awaited_once()

    async def test_decimal_retry_cannot_hide_unsupported_precision_by_order(self):
        rows = sample()
        # Removing the disputed sale would still leave five valid signatures.
        rows.pop(1)
        short = event(2, A, -200, 37, volume_in_usd="short")
        long = event(2, A, -200, 37, volume_in_usd="long")
        for order in ((short, long), (long, short)):
            body = json.dumps({"data": [*rows, *order]})
            body = body.replace('"short"', '200.0').replace('"long"', '200.' + '0' * 513)
            c = await self.scan(body)
            self.assertIsNone(c.flow_at)
            self.assertIsNone(c.whale_net_usd)

    async def test_unquoted_decimal_cannot_round_into_large_swap(self):
        rows = [event(1, A, 400), event(2, B, 300), event(3, C, 250, volume_in_usd="USD"),
                event(4, D, 4), event(5, E, -4)]
        payload = json.dumps({"data": rows})
        for raw, buyers in (("249.99999999999999999", 2), ("250.0", 3)):
            c = await self.scan(payload.replace('"USD"', raw))
            self.assertEqual(c.whale_wallets, buyers)

    async def test_creator_sale_warning_uses_exact_split_amounts(self):
        rows = [event(1, CREATOR, -100), event(2, CREATOR, -150, volume_in_usd="USD")]
        payload = json.dumps({"data": rows})
        for raw, warning in (("149.99999999999999999", None), ("150.0", 1)):
            for value in (raw, json.dumps(raw)):
                c = await self.scan(payload.replace('"USD"', value))
                self.assertEqual(c.dev_dumps, warning)

    async def test_duplicate_rows_cannot_push_an_offsetting_sale_out_of_view(self):
        rows = sample()
        padded = [*rows, *([rows[0]] * (300 - len(rows))), event(7, A, -100)]
        for order in (padded, list(reversed(padded))):
            c = await self.scan(json.dumps({"data": order}))
            self.assertEqual((c.whale_net_usd, c.flow_wallets), (700, 4))

    async def test_overflow_keeps_creator_warning_without_scoring_a_partial_sample(self):
        rows = [dict(event(i % 250 + 1, A, 1), id=f"fill-{i}") for i in range(300)]
        complete = await self.scan(json.dumps({"data": rows}))
        self.assertEqual(complete.flow_wallets, 1)
        rows.append(event(251, CREATOR, -250))
        for order in (rows, list(reversed(rows))):
            c = await self.scan(json.dumps({"data": order}))
            self.assertEqual(c.dev_dumps, 1)
            self.assertIsNone(c.flow_at)
            self.assertIsNone(c.whale_net_usd)
            self.backup.assert_not_awaited()

    async def test_stalled_gecko_cannot_discard_a_completed_creator_warning(self):
        complete = asyncio.Event()
        deadline = asyncio.timeout(2)
        self.backup.return_value = []

        async def local(read):
            value = read()
            complete.set()
            return value

        async def stalled(*args):
            await complete.wait()
            deadline.reschedule(asyncio.get_running_loop().time())
            await asyncio.Event().wait()

        observed = {"creators": {CREATOR: {"as_of": NOW, "rugs": 1, "dumps": 0}}}
        with patch.object(evidence, "_read_observations", return_value=observed), \
             patch.object(evidence, "_fetch", stalled), \
             patch.object(evidence.asyncio, "to_thread", local), \
             patch.object(evidence.asyncio, "timeout", side_effect=[deadline, asyncio.timeout(1)]):
            c = await self.scan("")
        self.assertEqual(c.dev_rugs, 1)
        self.assertIsNone(c.dev_dumps)
        self.assertIsNone(c.flow_at)
        self.assertIn("GeckoTerminal: timeout", c.notes)

    async def test_stalled_local_read_cannot_discard_a_completed_creator_sale(self):
        deadline = asyncio.timeout(2)

        async def stalled(*args):
            await asyncio.Event().wait()

        async def ready(*args):
            deadline.reschedule(asyncio.get_running_loop().time())
            return [*sample(), event(7, CREATOR, -250)], "ok"

        with patch.object(evidence, "_fetch", ready), \
             patch.object(evidence.asyncio, "to_thread", stalled), \
             patch.object(evidence.asyncio, "timeout", side_effect=[deadline, asyncio.timeout(1)]):
            c = await self.scan("")
        self.assertEqual(c.dev_dumps, 1)
        self.assertIsNone(c.flow_at)
        self.assertIsNone(c.sale_at)
        self.backup.assert_not_awaited()

    async def test_unexpected_tape_failure_cancels_the_local_read_before_return(self):
        started, closed = asyncio.Event(), asyncio.Event()

        async def stalled(*args):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                closed.set()

        async def broken(*args):
            await asyncio.wait_for(started.wait(), 1)
            raise RuntimeError("tape failed")

        with patch.object(evidence, "_fetch", broken), patch.object(evidence.asyncio, "to_thread", stalled):
            with self.assertRaisesRegex(RuntimeError, "tape failed"):
                await self.scan("")
        self.assertTrue(closed.is_set())
