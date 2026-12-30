"""Offline parity and rejection checks for the two-leg public route preview."""
from __future__ import annotations

import asyncio
import itertools
import json
import time
import unittest
from dataclasses import replace
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from solders.pubkey import Pubkey

from agents.proof import route_risk
from agents.trade import make_plan
from core.evidence_status import describe
from core.outcomes import _quote
from core.pipeline import Pipeline
from core.voting_engine import VotingEngine
from data import entry_quotes as quotes, route_preview as preview
from data.mock import strong
from live import exchange
from live.rpc import ata
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL
from tests import test_token2022 as pump
from tests.test_balance_votes import _funded
from tests.test_migration import MINT, POOL, USDC_POOL
from tests.test_routes import OWNER, address, fixture


def preview_build(sell, raw, out, tag=105, *, pool=POOL, user=OWNER):
    """Use a real V2 wire layout with inert, on-curve test accounts."""
    def bridge(shared, tags, **kw):
        return fixture(shared, tuple(tag if k == 26 else k for k in tags), **kw)

    with patch.object(pump, "fixture", bridge):
        payload = pump.build(sell=sell, bridge=True, qty=raw, out=out)
    old, _ = pump.pool_info(WSOL)
    remap = {pump.MINT: MINT, old: pool, OWNER: user, ata(old, WSOL): ata(pool, WSOL),
             ata(old, pump.MINT, TOKEN_2022): ata(pool, MINT, TOKEN_2022),
             ata(OWNER, pump.MINT, TOKEN_2022): ata(user, MINT, TOKEN_2022),
             ata(OWNER, USDC): ata(user, USDC), ata(OWNER, WSOL): ata(user, WSOL)}
    body = json.dumps(payload)
    for key, val in remap.items():
        body = body.replace(f'"{key}"', f'"{val}"')
    return json.loads(body)


class Preview(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().slow_callback_duration = 1.
        self.now = time.time()
        self.market = strong(self.now, source="live", mint=MINT, pair=POOL, price=.005,
                             closes=(.00465, .00475, .00485, .00495),
                             dex_id="pumpswap", quote_mint=WSOL, token_program=TOKEN_2022,
                             mint_check="verified · restricted routes", mint_decimals=6, ticket=.82)
        self.book = _funded("8.27", armed=True, authorized=True, pending=False, cash=7.68,
                             usdc_price=1.)
        self.plan = make_plan(self.market, self.book)
        self.assertEqual(self.plan.amount, .82)
        self.assertTrue(preview.eligible(self.market, self.now))
        self.enterContext(patch.object(quotes, "_GAP", 0))
        self.requests = []
        self.change = lambda d, sell: None
        self.tags = (105, 26)
        self.out = 806_000
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.MockTransport(self.reply), trust_env=False))

    def reply(self, req):
        self.requests.append(req)
        self.assertEqual((req.method, req.url.host, req.url.path), ("GET", "api.jup.ag", "/swap/v2/build"))
        self.assertFalse({"authorization", "cookie", "x-api-key"} & set(req.headers))
        p = req.url.params
        sell = p["inputMint"] == MINT
        point = p["taker"]
        raw = int(p["amount"])
        response = preview_build(sell, raw, self.out if sell else raw * 200,
                                 self.tags[int(sell)], user=point)
        self.change(response, sell)
        return httpx.Response(200, json=response, headers={"date": formatdate(usegmt=True)})

    async def quote(self, c=None):
        return await quotes.enrich_quotes(self.client, c or self.market, self.plan, preview=True,
                                          usdc=self.book["usdc_price"])

    def refused(self, c):
        self.assertFalse(c.quote_full)
        self.assertTrue(route_risk(c, self.plan, time.time()))
        self.assertFalse(c.quote_pool or c.quote_mint_in_scope)
        for name in ("entry_quote_raw", "tokens_quote_raw", "return_quote_raw",
                     "impact_pct", "quote_at", "exit_quote_at"):
            self.assertIsNone(getattr(c, name))

    async def test_parity_with_wallet_and_exact_reverse_minimum_for_nine_bridge_combinations(self):
        seen = set()
        for self.tags in itertools.product((105, 26, 46), repeat=2):
            with self.subTest(tags=self.tags):
                self.requests.clear()
                c = await self.quote()
                self.assertTrue(c.quote_full, c.quote_status)
                self.assertFalse(route_risk(c, self.plan, time.time()))
                self.assertEqual(c.entry_quote_raw, 820_000)
                self.assertEqual(c.tokens_quote_raw, 162_770_000)
                self.assertEqual(c.return_quote_raw, 799_955)
                buy, sell = self.requests
                point = buy.url.params["taker"]
                self.assertTrue(Pubkey.from_string(point).is_on_curve())
                self.assertNotIn(point, {MINT, OWNER, POOL, *seen})
                self.assertEqual(sell.url.params["taker"], point)
                self.assertNotIn(point, repr(c))
                seen.add(point)
                for i, (src, dst, raw) in enumerate(((USDC, MINT, 820_000), (MINT, USDC, 162_770_000))):
                    await exchange.route_for(self.client, OWNER, src, dst, raw, token_program=TOKEN_2022)
                    expected = dict(self.requests[-1].url.params)
                    self.assertEqual(expected["taker"], OWNER)
                    self.assertEqual(dict((buy, sell)[i].url.params), expected | {"taker": point})

    async def test_integration_with_armed_pipeline_and_missing_votes(self):
        c = await Pipeline._routes(None, self.client, self.market, self.book)
        self.assertTrue(c.quote_full, c.quote_status)
        self.assertEqual(len(self.requests), 2)
        for tiny, expected in ((False, 10), (True, 9)):
            x = dict(x_at=None) if tiny else {}
            t = replace(c, dev_at=None, tg_at=None, **x)
            result, _ = await VotingEngine().evaluate(t, self.book, time.time())
            self.assertEqual((result.yes, result.approved), (expected, expected == 10), result.votes)

    async def test_restricted_to_verified_funded_idle_pump_sol(self):
        async def selection(c, view):
            with patch("core.pipeline.enrich_quotes", new_callable=AsyncMock, return_value=c) as get:
                await Pipeline._routes(None, self.client, c, view)
                return bool(get.await_count and get.await_args.kwargs.get("preview"))

        self.assertTrue(await selection(self.market, self.book))
        for change in (dict(positions=[{}]), dict(pending=True), dict(armed=False),
                       dict(authorized=False), dict(funded=False), dict(reference_only=True),
                       dict(halt_until=self.now + 100), dict(stale=True)):
            self.assertFalse(await selection(self.market, self.book | change))
        for change in (dict(quote_mint=USDC, pair=USDC_POOL), dict(pair=address(4)),
                       dict(migration_verified=False), dict(migration_verified=None),
                       dict(mint_check=""), dict(dex_id="raydium"), dict(token_program=TOKEN_PROGRAM),
                       dict(mint_check="verified"), dict(token_program="")):
            bad = replace(self.market, **change)
            self.assertFalse(await selection(bad, self.book))
            self.refused(await self.quote(bad))
        self.assertFalse(self.requests)
        self.assertTrue(preview.eligible(replace(self.market, token_program=TOKEN_PROGRAM,
                                                 mint_check="verified"), self.now))

    async def test_an_over_cap_leg_never_retries_or_leaves_a_valid_quote(self):
        previous = await self.quote()
        self.assertTrue(previous.quote_full)
        for target in (False, True):
            for value in ("0.010000000000000000000000000000001", "-0.010001", "0.023"):
                self.requests.clear()
                self.change = lambda d, sell: d.update(priceImpactPct=value) if sell == target else None
                failed = await self.quote(previous)
                self.refused(failed)
                self.assertEqual(len(self.requests), 1 + int(target))
                self.assertIn("exceeds the 1% cap on " + ("exit" if target else "entry"), failed.quote_status)
                self.assertNotIn("Impact 1.00%", failed.quote_status)
        self.change = lambda d, sell: d.update(priceImpactPct="-0.01" if sell else "0.01")
        quoted = await self.quote()
        self.assertTrue(quoted.quote_full)
        self.assertEqual(quoted.impact_pct, 1)
        self.assertFalse(route_risk(quoted, self.plan, time.time()))
        self.assertIn("1.0001%", route_risk(replace(quoted, impact_pct=1.0001), self.plan, time.time()))
        with self.assertRaises(quotes.Unavailable):
            quotes._impact({"priceImpactPct": "0.010000000000000000000000000000001"})

    async def test_quote_minimum_after_both_network_fees_is_still_binding(self):
        self.out = 780_000
        # Both legs fit the price band at this mark. The two network fees
        # still take the minimum proceeds below the separate 95% threshold.
        c = await self.quote(replace(self.market, price=.0049))
        self.assertTrue(c.quote_full, c.quote_status)
        self.assertIn("over 5%", route_risk(c, self.plan, time.time()))
        outcome, _ = await VotingEngine().evaluate(c, self.book, time.time())
        self.assertFalse(outcome.approved)
        self.assertIn("MACRO_CHIEF", outcome.vetoes)

    async def test_unsafe_replies_cannot_reuse_a_fresh_pair_or_request_an_alternative(self):
        previous = await self.quote()
        for target in (False, True):
            for mutate in (
                    lambda d: d.update(taker=address(99)),
                    lambda d: d.update(transaction="secret"),
                    lambda d: d.update(error="secret"),
                    lambda d: d.update(wrapAndUnwrapSol=True),
                    lambda d: d.update(inAmount="1"),
                    lambda d: d.update(outputMint=WSOL),
                    lambda d: d.update(swapMode="ExactOut"),
                    lambda d: d.update(priceImpactPct="nan"),
                    lambda d: d.update(priceImpactPct="0.0002e0"),
                    lambda d: d.update(priceImpactPct=True),
                    lambda d: d.update(otherAmountThreshold="1"),
                    lambda d: d.update(slippageBps=76),
                    lambda d: d["routePlan"][0].update(bps=9999),
                    lambda d: d["routePlan"][-1]["swapInfo"].update(ammKey=address(121)),
                    lambda d: d["routePlan"][0]["swapInfo"].update(outputMint=address(99)),
                    lambda d: d["routePlan"][0]["swapInfo"].update(outAmount="1"),
                    lambda d: d["swapInstruction"]["accounts"][0].update(pubkey=address(100)),
                    lambda d: d["swapInstruction"].update(data="invalid"),
                    lambda d: d["setupInstructions"].clear() or d.update(cleanupInstruction={})):
                self.requests.clear()
                self.change = lambda d, sell: mutate(d) if sell == target else None
                failed = await self.quote(previous)
                self.refused(failed)
                self.assertNotIn("secret", failed.quote_status)
                self.assertEqual(len(self.requests), 1 + int(target))

    async def test_429_cools_both_protocols_and_no_credentials_are_sent(self):
        async def limited(req):
            self.requests.append(req)
            return httpx.Response(429, headers={"Retry-After": "60"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(limited)) as client:
            t = await quotes.enrich_quotes(client, self.market, self.plan, preview=True, usdc=1.)
            self.assertIn("rate limited", t.quote_status)
            t = await quotes.enrich_quotes(client, self.market, self.plan)
            self.assertIn("on cooldown", t.quote_status)
        self.assertEqual(len(self.requests), 1)
        for kwargs in (dict(headers={"x-api-key": "blocked"}), dict(headers={"authorization": "blocked"}),
                       dict(cookies={"private": "blocked"}), dict(params={"taker": OWNER}),
                       dict(auth=("test", "unused"))):
            async with httpx.AsyncClient(transport=httpx.MockTransport(limited), **kwargs) as client:
                t = await quotes.enrich_quotes(client, self.market, self.plan, preview=True, usdc=1.)
                self.assertIn("requires public market client", t.quote_status)
                self.refused(t)
        self.assertEqual(len(self.requests), 1)

    async def test_concurrent_pairs_do_not_interleave(self):
        values = await asyncio.gather(*(self.quote() for _ in range(3)))
        self.assertTrue(all(c.quote_full for c in values))
        points = [r.url.params["taker"] for r in self.requests]
        self.assertEqual(len(set(points)), 3)
        self.assertEqual(points[::2], points[1::2])

    async def test_expired_or_unbound_migration_proof_cannot_support_a_pair(self):
        for item in (dict(migration_at=self.now-91), dict(migration_mint=address(7)),
                     dict(migration_pool=address(9)), dict(migration_source="")):
            self.refused(await self.quote(replace(self.market, **item)))
        self.assertFalse(self.requests)
        weak = replace(self.market, migration_at=self.now - 89)
        for ticks, expected in (([0, 2], 0), ([0, 0, 2], 1), ([0, 0, 0, 2], 2)):
            self.requests.clear()
            clock = SimpleNamespace(monotonic=time.monotonic,
                                    time=unittest.mock.Mock(side_effect=[self.now + n for n in ticks]))
            with patch.object(quotes, "time", clock):
                self.refused(await self.quote(weak))
            self.assertEqual(len(self.requests), expected)

    async def test_unquoted_percentage_just_above_one_is_not_rounded_onto_boundary(self):
        from tests.test_entry_quotes import _response
        calls = []

        def legacy(req):
            calls.append(req)
            d = _response(req.url.params, bridge=True)
            d["priceImpact"] = "edge"
            body = json.dumps(d).replace('"edge"', "-1.00000000000000000000000000000001")
            return httpx.Response(200, content=body, headers={"date": formatdate(usegmt=True)})

        async with httpx.AsyncClient(transport=httpx.MockTransport(legacy)) as cl:
            result = await quotes.enrich_quotes(cl, self.market, self.plan)
        self.refused(result)
        self.assertEqual(len(calls), 1)
        self.assertIn("exceeds the 1% cap", result.quote_status)

    async def test_build_valid_for_another_pool_cannot_be_used_even_when_wire_matches(self):
        def substitute(d, sell):
            d.update(preview_build(False, 820000, 164_000_000, pool=address(129),
                                   user=self.requests[-1].url.params["taker"]))
        self.change = substitute
        failed = await self.quote()
        self.refused(failed)
        self.assertIn("audited pool", failed.quote_status)
        self.assertEqual(len(self.requests), 1)

    async def test_a_broken_route_does_not_implicate_price_impact(self):
        def broken(d, sell):
            d.update(priceImpactPct="0.025")
            d["routePlan"][-1]["swapInfo"]["ammKey"] = address(7)
        self.change = broken
        failed = await self.quote()
        self.refused(failed)
        self.assertNotIn("impact", failed.quote_status.lower())
        self.assertEqual(len(self.requests), 1)

    async def test_user_can_distinguish_side_and_calculated_impact_in_the_report(self):
        c = await self.quote()
        data = describe(c, self.plan, time.time())
        self.assertIn("Highest impact 0.084%", data["quote_check"])
        self.assertTrue(data["quote_coverage"])
        for target in (True, False):
            self.change = lambda d, sell: d.update(priceImpactPct="0.0127") if sell == target else None
            c = await self.quote()
            summary = describe(c, self.plan, time.time())
            self.assertFalse(summary["quote_coverage"])
            outcome = _quote(summary, {"quote_status": c.quote_status})
            self.assertEqual(outcome, "preview_exit_over_cap" if target else "preview_entry_over_cap")
            self.assertEqual(_quote(summary, {"quote_status": c.quote_status + " trailing"}),
                             "other_unverified")

    async def test_aborted_refresh_on_delay_or_entropy_failure(self):
        with patch.object(preview.os, "urandom", return_value=bytes(32)):
            self.refused(await self.quote())
        self.assertFalse(self.requests)
        clock = SimpleNamespace(monotonic=time.monotonic,
                                time=unittest.mock.Mock(side_effect=[self.now, self.now, self.now+2, self.now+13]))
        with patch.object(quotes, "time", clock):
            expired = await self.quote()
        self.refused(expired)
        self.assertIn("expired", expired.quote_status)
