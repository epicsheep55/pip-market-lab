"""Only linked, freshly re-read primary pages extend the wallet flow sample."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from solders.signature import Signature

from agents.market import accumulation_signal
from data import evidence, flow_continuity as history, shrine
from live.tokens import USDC, WSOL
from tests.test_flow_evidence import A, B, C, CREATOR, D, E, F, MINT, NOW, POOL, TOKEN, event
from tests.test_shrine import (MARK, SOL, TOKEN as BACKUP, address, packet, sample, trade)


MARKET = replace(TOKEN, dex_id="pumpswap", quote_mint=WSOL)
BUYS = {6: (A, 300), 12: (B, 300), 350: (C, 300)}


def signature(n):
    return str(Signature.from_bytes(n.to_bytes(64, "big")))


def page(first=1, orders=None, token=MARKET, *, per_second=2):
    """The same signed fills keep their ID and time across public pages."""
    if orders is None:
        orders = BUYS
    rows = []
    for n in range(first, first + history.PAGE):
        wallet, usd = orders.get(n, (address(20 + n % 14), -2 if n % 3 == 0 else 3))
        stamp = NOW + (n - 300) // per_second
        item = event(n % 250 + 1, wallet, usd, NOW - stamp,
                     from_token_address=token.quote_mint if usd > 0 else token.mint,
                     to_token_address=token.mint if usd > 0 else token.quote_mint,
                     block_number=10000 + n, tx_hash=signature(n))
        item["id"] = f"fill-{n}"
        rows.append(item)
    return rows


class Market(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: self.fail("Unexpected network call"))))
        self.enterContext(patch.object(evidence, "time", SimpleNamespace(
            time=lambda: self.now, monotonic=lambda: self.now)))
        self.fetch = self.enterContext(patch.object(evidence, "_fetch", AsyncMock()))
        self.backup = self.enterContext(patch.object(evidence, "shrine_fallback", AsyncMock(return_value=[])))
        self.alias = self.enterContext(patch.object(evidence, "resolved_creator", return_value=""))
        self.obs = self.enterContext(patch.object(evidence, "_read_observations", return_value={}))

        async def checked(client, token, report, **kwargs):
            self.flags = kwargs
            return token
        self.enterContext(patch.object(evidence, "observe_launch", checked))

    async def scan(self, rows, at, *, token=MARKET, status="ok", observed=None):
        self.now = at
        self.fetch.return_value = rows, status
        return await evidence.enrich(self.client, replace(token, observed_at=at if observed is None else observed),
                                     {"mint": token.mint, "creator": token.creator})

    def history(self):
        return evidence._states[self.client].flows._pages

    def extended(self, c):
        return any("earlier fills from overlapping samples" in note for note in c.notes)

    async def test_exact_overlap_counts_trades_once_and_only_one_wallet_per_signer(self):
        a = await self.scan(page(), NOW)
        rows = page(61)
        rows[30]["attributes"].update(status="finalized", volume_in_usd="3.00")
        b = await self.scan(list(reversed(rows)), NOW + 30)
        self.assertFalse(accumulation_signal(a))
        self.assertEqual(a.whale_wallets, 2)
        self.assertEqual((b.whale_wallets, b.whale_net_usd, b.flow_wallets), (3, 900, 17))
        self.assertTrue(accumulation_signal(b))
        self.assertAlmostEqual(b.whale_dominance_pct, 100/3)
        self.assertTrue(any("360 swaps" in s and "60 earlier" in s for s in b.notes))
        self.assertEqual(b.flow_at, NOW + 30)
        self.assertEqual(self.fetch.await_count, 2)
        self.backup.assert_not_awaited()
        # Raw identifiers remain inside this client's bounded RAM.
        serialized = json.dumps(b.notes)
        for secret in (signature(6), signature(350), A, B):
            self.assertNotIn(secret, serialized)

    async def test_both_sides_and_exact_precision_survive_split_across_pages(self):
        orders = {7: (A, -150), 309: (A, 300), 315: (B, 300), 317: (C, 300)}
        for text, permitted in (("150.0000", True), ("150.00000000000000000001", False)):
            older = page(orders=orders)
            older[6]["attributes"]["volume_in_usd"] = text
            await self.scan(older, NOW)
            joined = await self.scan(page(61, orders), NOW + 30)
            self.assertTrue(self.extended(joined))
            self.assertEqual(accumulation_signal(joined), permitted)
            self.assertEqual(joined.whale_net_usd >= 750, permitted)
            self.assertEqual(joined.whale_wallets, 3)

    async def test_echoed_full_page_never_renews_or_erases_previous_sale(self):
        orders = {7: (A, -250), 309: (A, 300), 315: (B, 300), 317: (C, 300)}
        await self.scan(page(orders=orders), NOW)
        for elapsed in (30, 60):
            c = await self.scan(page(61, orders), NOW + elapsed)
            self.assertEqual(c.whale_net_usd, 650)
            self.assertEqual(c.flow_at, NOW+30)
            self.assertFalse(accumulation_signal(c))
            self.assertEqual(self.history()[POOL].read_at, NOW+30)

    async def test_contradictory_sale_keeps_adverse_warning_without_positive_flow(self):
        previous = page(orders={105: (A, -250)})
        orders = {105: (A, 300), 315: (B, 300), 317: (C, 300), 344: (CREATOR, -250)}
        await self.scan(previous, NOW)
        c = await self.scan(page(61, orders), NOW+30)
        self.assertIsNone(c.whale_net_usd)
        self.assertIsNone(c.flow_at)
        self.assertEqual(c.dev_dumps, 1)
        self.assertFalse(self.history())
        self.assertTrue(any("conflicting trade identity" in note for note in c.notes))

    async def test_prior_rows_cannot_supply_sale_freshness_or_completed_bars(self):
        orders = {n: (A, 3) for n in range(1, 361)}
        orders[52] = B, -500
        past = page(orders=orders, per_second=5)
        for item in past:
            item["attributes"]["price_to_in_usd"] = "0.01"
        new = page(61, orders, per_second=5)
        for item in new:
            item["attributes"]["price_to_in_usd"] = "0.01"
        await self.scan(past, NOW)
        c = await self.scan(new, NOW + 12)
        self.assertTrue(self.extended(c))
        self.assertEqual((c.seller_wallets, c.sale_at, c.flow_at), (0, None, NOW + 12))
        self.assertEqual(c.whale_net_usd, -500)
        self.assertEqual(c.closes, MARKET.closes)

    async def test_sparse_invalid_or_failed_samples_break_continuity(self):
        for status, gap in (("ok", []), ("ok", page(31)[:-1]), ("HTTP 503", []),
                            ("HTTP 429 cooldown", []), ("unavailable", []), ("malformed tape", [])):
            with self.subTest(status=status, length=len(gap)):
                await self.scan(page(), NOW)
                await self.scan(gap, NOW + 15, status=status)
                self.assertFalse(self.history())
                fresh = await self.scan(page(61), NOW + 30)
                self.assertFalse(self.extended(fresh))
                self.assertEqual(fresh.whale_wallets, 1)

    async def test_age_bound_and_fresh_reobservation(self):
        for at, observed in ((NOW+30, NOW), (NOW+76, NOW+76), (NOW+30, NOW+31),
                             (NOW+30, NOW-95)):
            await self.scan(page(), NOW)
            fresh = await self.scan(page(61), at, observed=observed)
            self.assertFalse(self.extended(fresh))
        # Fills at age 301 expire even when the most recent prior page is
        # still fresh. The overlap remains valid within the new window.
        prior = page(per_second=1)
        newer = page(31, per_second=1)
        await self.scan(prior, NOW)
        joined = await self.scan(newer, NOW + 30)
        self.assertTrue(self.extended(joined))
        self.assertEqual(joined.whale_wallets, 0)
        self.assertTrue(any("301 swaps" in n for n in joined.notes))

    async def test_fallback_never_joins_primary_or_crosses_market_identity(self):
        for change in (dict(creator=F), dict(dex_id="raydium"), dict(quote_mint=USDC),
                       dict(pair=F), dict(mint=F)):
            await self.scan(page(), NOW)
            c = replace(MARKET, **change)
            node = await self.scan(page(61, token=c), NOW + 30, token=c)
            self.assertFalse(self.extended(node))
            self.assertEqual(node.whale_wallets, 1)
        await self.scan(page(), NOW)
        self.backup.return_value = page(61)
        fallback = await self.scan([], NOW + 30, status="HTTP 429")
        self.assertFalse(self.extended(fallback))
        self.assertFalse(self.history())
        self.assertEqual(fallback.whale_wallets, 1)

    async def test_conflicting_overlap_never_contributes_a_prior_buy(self):
        for conflict in (dict(tx_from_address=E), dict(tx_hash=signature(2)),
                         dict(volume_in_usd="3.000000001"), dict(block_number=10800),
                         dict(from_token_amount="999.95"), dict(to_token_amount="999.95"),
                         dict(price_to_in_usd="0.076"), dict(failed=True), dict(kind="sell"),
                         dict(block_number=None), dict(block_number=True), dict(pool_address=D)):
            with self.subTest(conflict=conflict):
                await self.scan(page(), NOW)
                new = page(61)
                new[30]["attributes"].update(conflict)
                c = await self.scan(new, NOW+30)
                self.assertFalse(self.extended(c))
                self.assertFalse(accumulation_signal(c))
        for field in ("movedsig", "movedid", "dupeid"):
            await self.scan(page(), NOW)
            new = page(61)
            if field=="movedsig":
                new[-1]["attributes"]["tx_hash"] = signature(2)
            else:
                new[-1]["id"] = "fill-2" if field=="movedid" else new[-2]["id"]
            self.assertFalse(self.extended(await self.scan(new, NOW+30)))

    async def test_too_little_overlap_or_gap_restarts_collection(self):
        for start in (297, 300, 301, 355):
            await self.scan(page(per_second=10), NOW)
            c = await self.scan(page(start, per_second=10), NOW + 37)
            self.assertFalse(self.extended(c))

    async def test_store_is_bounded_and_overflow_does_not_cut_a_page_in_half(self):
        for i in range(history._POOLS + 1):
            c = replace(MARKET, pair=address(100+i))
            await self.scan(page(token=c), NOW, token=c)
        self.assertEqual(len(self.history()), history._POOLS)
        self.assertNotIn(address(100), self.history())
        for i in range(5):
            c = await self.scan(page(1 + 200*i, per_second=10), NOW+20*i)
            self.assertEqual(self.extended(c), 0 < i <= 3)
            self.assertLessEqual(len(self.history()[POOL].rows), history._MAX_FILLS)
        await self.scan([], NOW + 200)
        self.assertFalse(self.history())

    async def test_effective_and_fee_addresses_cannot_claim_an_independent_sale(self):
        self.alias.return_value = E
        def flagged(n, signer, direction):
            return event(n, signer, direction,
                         from_token_address=MINT if direction < 0 else WSOL,
                         to_token_address=WSOL if direction < 0 else MINT)
        buys = [flagged(n, A, 25) for n in range(1, 6)]
        c = await self.scan(buys + [flagged(8, E, -160), flagged(9, CREATOR, -160)], NOW)
        self.assertEqual((c.creator, c.seller_wallets, c.sale_at), (E, 0, None))
        self.assertIsNone(c.dev_dumps)
        for i, signer in enumerate((E, CREATOR), 10):
            c = await self.scan(buys + [flagged(i, signer, -90)], NOW)
            self.assertEqual(c.dev_dumps, 1)
            self.assertTrue(self.flags["current_sale"])
            self.assertEqual(self.flags["sale_until"], NOW - 5 + 300)
        c = await self.scan(buys + [flagged(20, F, -15)], NOW+1)
        self.assertEqual((c.seller_wallets, c.dev_dumps), (1, 1))

    async def test_tracked_creator_and_recipient_cannot_add_positive_smart_money(self):
        self.alias.return_value = E
        self.obs.return_value = {"smart_wallets": [E, CREATOR]}
        for signer in (CREATOR, E):
            orders = {40: (A, 300), 42: (B, 300), 45: (signer, 300), 50: (signer, -10)}
            rows = page(orders=orders)
            current = await self.scan(rows, NOW)
            comparison = evidence._tape(rows, MINT, D, set(), NOW, pool=POOL, quote=WSOL)[0]
            self.assertEqual(comparison["whale_wallets"], 3)
            self.assertEqual((current.whale_wallets, current.whale_net_usd), (2, 600))
            self.assertFalse(accumulation_signal(current))
            for metric in ("wash_pct", "buy_share_pct", "flow_wallets"):
                self.assertEqual(getattr(current, metric), comparison[metric])
            orders[51] = signer, -500
            adverse = await self.scan(page(orders=orders), NOW)
            self.assertEqual((adverse.whale_wallets, adverse.whale_net_usd), (2, 390))
            self.assertEqual(adverse.dev_dumps, 1)

    async def test_older_signer_fill_exclusion_includes_both_addresses(self):
        self.alias.return_value = E
        orders = {6: (A, 300), 12: (E, 300), 30: (CREATOR, 500), 350: (C, 300)}
        await self.scan(page(orders=orders), NOW)
        c = await self.scan(page(61, orders), NOW + 30)
        self.assertTrue(self.extended(c))
        self.assertEqual((c.whale_wallets, c.whale_net_usd), (2, 600))
        self.assertFalse(accumulation_signal(c))

    async def test_retry_with_resolved_creator_keeps_original_recipient_exclusion(self):
        self.alias.return_value = E
        original = {"mint": MINT, "creator": CREATOR}
        self.fetch.return_value = page(orders={42: (CREATOR, 700), 43: (E, 700)}), "ok"
        c = await evidence.enrich(self.client, replace(MARKET, creator=E), original)
        self.assertEqual((c.creator, c.whale_wallets, c.whale_net_usd), (E, 0, 0))
        self.fetch.return_value = page(orders={83: (CREATOR, -500)}), "ok"
        self.assertEqual((await evidence.enrich(self.client, c, original)).dev_dumps, 1)

    async def test_cached_or_current_warnings_survive_origin_resolution(self):
        self.obs.return_value={"creators": {CREATOR: {"as_of": NOW,"rugs": 2,"dumps":0}}}
        await self.scan([], NOW)
        self.alias.return_value = E
        self.obs.return_value={"creators": {E: {"as_of": NOW,"rugs": 0,"dumps":3}}}
        resolved = await self.scan([], NOW+30)
        self.assertEqual((resolved.creator, resolved.dev_rugs, resolved.dev_dumps), (E, 2, 3))
        self.obs.return_value={"creators": {CREATOR: {"as_of": NOW,"rugs":0,"dumps":0}}}
        # No clean evidence transfers from a fee recipient to a signer.
        later = await self.scan([], NOW+400, observed=NOW+400)
        self.assertEqual((later.dev_rugs, later.dev_dumps), (None, None))


class BackupUnits(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(shrine, "time", SimpleNamespace(time=lambda: NOW)))
        self.feed = sample()
        self.feed.accept(packet("sol_price", SOL))
        self.feed.accept(packet("token_update", MARK))

    def tape(self):
        rows = self.feed.rows(BACKUP)
        json.dumps(rows, allow_nan=False)
        return evidence._tape(rows, BACKUP.mint, BACKUP.creator, set(), NOW,
                              pool=BACKUP.pair, quote=WSOL, source="Shrine")[0]

    def test_subthreshold_wire_amount_cannot_round_into_large_buyer(self):
        for n in range(1, 7):
            price = ("2.49999999999999999999" if n == 3 else "2.5000" if n < 3 else "2.25")
            payload = packet("trade", trade(n, quote_amount="decimal"))
            self.feed.accept(payload.replace('"decimal"', price))
        tape = self.tape()
        self.assertEqual((tape["whale_wallets"], tape["whale_net_usd"]), (2, 500))

    def test_sub_cent_sale_does_not_disappear_at_net_buy_boundary(self):
        for n in range(1, 6):
            self.feed.accept(packet("trade", trade(n, quote_amount=2.5 if n <= 3 else 2.25)))
        self.feed.accept(packet("trade", trade(11, wallet=address(1), is_buy=False,
                                                quote_amount=1e-20, token_amount=4e-18)))
        tape = self.tape()
        self.assertLess(tape["whale_net_usd"], 750)
        self.assertGreater(tape["wash_pct"], 0)

    def test_nonmatching_quote_and_outside_mark_never_supply_fills(self):
        self.feed.accept(packet("trade", trade(1, quote=USDC)))
        self.feed.accept(packet("trade", trade(2, quote_amount="decimal"))
                         .replace('"decimal"', "3.00000000000000000001"))
        self.assertFalse(self.feed.rows(BACKUP))
        self.feed.accept(packet("trade", trade(3, quote_amount=3.0)))
        self.assertEqual(len(self.feed.rows(BACKUP)), 1)
        with self.assertRaises(ValueError):
            self.feed.accept(packet("token_update", dict(MARK, mint=A)))


class ReserveHint(unittest.IsolatedAsyncioTestCase):
    async def test_has_recent_sample_requires_healthy_matching_priced_and_broad_history(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda _: self.fail("Unexpected network call"))) as client:
            now = [NOW]
            with patch.object(shrine, "time", SimpleNamespace(time=lambda: now[0], monotonic=lambda: 2.)), \
                 patch.object(shrine, "_enabled", return_value=True):
                self.assertFalse(shrine.has_recent_sample(client, BACKUP))
                self.assertNotIn(client, shrine._feeds)
                feed = sample()
                shrine._feeds[client] = feed
                self.addAsyncCleanup(shrine.close_shrine, client)
                feed.epochs[BACKUP.pair] = object()
                feed.status = "streaming"
                feed.task = asyncio.create_task(asyncio.Event().wait())
                feed.until = 77
                feed.event("sol_price", SOL)
                feed.event("token_update", MARK)
                for n in range(1, 11):
                    feed.event("trade", trade(n, is_buy=True))
                def ready(token=BACKUP):
                    return shrine.has_recent_sample(client, token)
                self.assertFalse(ready())
                feed.event("trade", trade(11, wallet=BACKUP.creator, is_buy=False))
                self.assertFalse(ready())
                feed.event("trade", trade(12, is_buy=False))
                self.assertTrue(ready())
                self.assertEqual(feed.until, 77)
                self.assertFalse(feed.wake.is_set())
                for change in (dict(pair=E), dict(mint=F), dict(quote_mint=USDC),
                               dict(observed_at=NOW-121), dict(dex_id="raydium")):
                    self.assertFalse(ready(replace(BACKUP, **change)))
                feed.resume=3
                self.assertFalse(ready())
                feed.resume=0
                feed.approved.remove((shrine.PRICE,BACKUP.pair))
                self.assertFalse(ready())
                feed.approved.add((shrine.PRICE,BACKUP.pair))
                now[0] += 121
                self.assertFalse(ready(replace(BACKUP, observed_at=now[0])))
