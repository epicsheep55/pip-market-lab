"""Direct PumpSwap screening with synthetic accounts and an in-memory Jupiter transport."""
import json
import time
import unittest
from dataclasses import asdict, replace
from email.utils import formatdate
from unittest.mock import AsyncMock, patch

import httpx

from agents.proof import route_risk
from agents.strength import MARKET, ORIGINAL
from agents.trade import make_plan
from core.market_history import evidence
from core.pipeline import Pipeline
from core.storage import fingerprint
from core.voting_engine import VotingEngine
from data import entry_quotes as quotes, route_preview as preview
from data.mock import strong
from live import exchange
from live.rpc import ata
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL
from tests import test_token2022 as pump
from tests.test_balance_votes import _funded
from tests.test_migration import MINT, POOL, USDC_POOL
from tests.test_preview_market_band import sale_amount
from tests.test_route_preview import preview_build
from tests.test_routes import OWNER, address


def direct_build(sell, amount, out, point, program=TOKEN_2022, pool=USDC_POOL):
    """Bind the one-hop PumpSwap fixture to the approved USDC pool on both legs."""
    build = pump.build(sell=sell, bridge=False, qty=amount, out=out)
    remap = {
        pump.MINT: MINT, pump.POOL: pool, OWNER: point, TOKEN_2022: program,
        ata(pump.POOL, USDC): ata(pool, USDC),
        ata(pump.POOL, pump.MINT, TOKEN_2022): ata(pool, MINT, program),
        ata(OWNER, pump.MINT, TOKEN_2022): ata(point, MINT, program),
        ata(OWNER, USDC): ata(point, USDC),
    }
    body = json.dumps(build)
    for old, new in remap.items():
        body = body.replace(f'"{old}"', f'"{new}"')
    return json.loads(body)


class DirectPreview(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = time.time()
        self.market = strong(self.now, source="live", mint=MINT, pair=USDC_POOL,
                             quote_mint=USDC, token_program=TOKEN_2022, mint_decimals=6,
                             mint_check="verified · restricted routes", price=.005,
                             closes=(.0046, .0047, .0048, .0049), liquidity_usd=40000, ticket=.42)
        self.book = _funded("8.27", armed=True, authorized=True, pending=False, entry_strategy=MARKET,
                            cash=7.68, sol_price=61.29, usdc_price=1.)
        self.plan = make_plan(self.market, self.book)
        self.assertEqual(self.plan.amount, .42)
        self.requests = []
        self.change = lambda payload, sell: None
        self.sale = 413_000
        self.enterContext(patch.object(quotes, "_GAP", 0))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.MockTransport(self.reply), trust_env=False))

    def reply(self, req):
        self.requests.append(req)
        self.assertEqual((req.method, req.url.host, req.url.path), ("GET", "api.jup.ag", "/swap/v2/build"))
        self.assertFalse(set(req.headers) & {"authorization", "cookie", "x-api-key"})
        params = req.url.params
        sell = params["inputMint"] == MINT
        amount = int(params["amount"])
        payload = direct_build(sell, amount, self.sale if sell else amount * 200,
                               params["taker"], self.market.token_program)
        self.change(payload, sell)
        return httpx.Response(200, json=payload, headers={"date": formatdate(usegmt=True)})

    async def quote(self, token=None, *, rate=1., narrow=False):
        return await quotes.enrich_quotes(self.client, token or self.market, self.plan,
                                          preview=True, narrow_bridge=narrow, usdc=rate)

    def refused(self, c):
        self.assertFalse(c.quote_full)
        self.assertTrue(route_risk(c, self.plan, time.time()))
        self.assertEqual(c, quotes.clear_quote(c, c.quote_status))

    async def test_armed_pipeline_binds_both_directions_to_exact_minimum_and_rate(self):
        result = await Pipeline._routes(None, self.client, self.market,
                                        self.book | {"usdc_price": .9998, "wallet": "ignored-fixture"})
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertEqual((result.quote_pool, result.quote_mint_in_scope, result.quote_usdc_price),
                         (USDC_POOL, MINT, .9998))
        self.assertEqual((result.entry_quote_raw, result.tokens_quote_raw, result.return_quote_raw),
                         (420_000, 83_370_000, 409_903))
        self.assertFalse(route_risk(result, self.plan, time.time()))
        buy, sell = self.requests
        point = buy.url.params["taker"]
        self.assertNotEqual(point, OWNER)
        self.assertNotIn(point, repr(result))
        for req, src, dst, raw in ((buy, USDC, MINT, 420_000), (sell, MINT, USDC, 83_370_000)):
            self.assertEqual(dict(req.url.params), preview.params(point, src, dst, raw))
            self.assertNotIn("ignored-fixture", str(req.url) + repr(req.headers))
            self.assertNotIn("0.9998", str(req.url) + repr(req.headers))
            checked = await exchange.route_for(self.client, OWNER, src, dst, raw, token_program=TOKEN_2022)
            self.assertEqual(dict(self.requests[-1].url.params), dict(req.url.params) | {"taker": OWNER})
            self.assertEqual(checked.candidate_pools, {USDC_POOL})
            self.assertEqual(len(checked.plan), 1)
            self.assertFalse(any(str(a.pubkey) == ata(OWNER, WSOL) for a in checked.swap.accounts))

    async def test_public_evidence_round_trip_preserves_identity_and_detects_changes(self):
        c = await self.quote()
        self.assertTrue(c.quote_full, c.quote_status)
        payload = asdict(c)
        row = dict(evidence=payload, evidence_hash=fingerprint(payload), price=c.price,
                   mint=MINT, symbol=c.symbol, cycle=1)
        self.assertEqual(evidence(row), c)
        self.assertEqual(quotes.clear_quote(c, ""), quotes.clear_quote(self.market, ""))
        for key, value in (("quote_pool", POOL), ("quote_usdc_price", .9998), ("entry_quote_raw", 420001)):
            with self.assertRaises(ValueError):
                evidence(row | {"evidence": payload | {key: value}})

    async def test_only_the_market_session_uses_direct_previews(self):
        for change in ({"entry_strategy": ORIGINAL}, {"entry_strategy": None},
                       {"pending": True}, {"positions": [{}]}, {"reference_only": True},
                       {"funded": False}, {"armed": False}, {"authorized": False}):
            with self.subTest(change):
                with patch("core.pipeline.enrich_quotes", new_callable=AsyncMock) as quote:
                    await Pipeline._routes(None, self.client, self.market, self.book | change)
                    for call in quote.await_args_list:
                        self.assertFalse(call.kwargs.get("preview"))
        self.assertFalse(self.requests)

    async def test_missing_market_conversion_cannot_fall_back_to_unchecked_endpoint(self):
        token = await Pipeline._routes(None, self.client, self.market, self.book | {"usdc_price": None})
        self.refused(token)
        self.assertFalse(self.requests)

    async def test_direct_spl_with_and_without_narrow_bridge_hint(self):
        self.market = replace(self.market, token_program=TOKEN_PROGRAM, mint_check="verified")
        for narrow in (False, True):
            result = await self.quote(narrow=narrow)
            self.assertTrue(result.quote_full, result.quote_status)
            self.assertFalse(route_risk(result, self.plan, time.time()))
        self.assertEqual(len(self.requests), 4)

    async def test_only_funded_idle_current_migrations_select_the_preview(self):
        for flags in ({"armed": False}, {"authorized": False}, {"funded": False},
                      {"reference_only": True}, {"positions": [{}]}, {"pending": True},
                      {"halt_until": self.now + 60}, {"stale": True}):
            with patch("core.pipeline.enrich_quotes", new_callable=AsyncMock, return_value=self.market) as quote:
                await Pipeline._routes(None, self.client, self.market, self.book | flags)
                self.assertFalse(quote.await_count and quote.await_args.kwargs.get("preview"))
        for change in (dict(migration_verified=False), dict(migration_verified=None),
                       dict(migration_pool=POOL), dict(migration_mint=address(99)),
                       dict(pair=POOL, migration_pool=POOL), dict(migration_at=self.now-86400),
                       dict(dex_id="raydium"), dict(quote_mint=WSOL), dict(mint_check="verified"),
                       dict(token_program=TOKEN_PROGRAM), dict(mint_decimals=None)):
            with self.subTest(change):
                self.refused(await self.quote(replace(self.market, **change)))
        self.assertEqual(self.requests, [])

    async def test_no_bridge_or_other_pool_even_when_instruction_decodes(self):
        for side in (False, True):
            for bridge in (False, True):
                def swap(data, sell):
                    if sell != side:
                        return
                    point = self.requests[-1].url.params["taker"]
                    raw, out = int(data["inAmount"]), int(data["outAmount"])
                    data.update(preview_build(sell, raw, out, pool=USDC_POOL, user=point) if bridge else
                                direct_build(sell, raw, out, point, pool=address(129)))
                self.requests.clear()
                self.change = swap
                self.refused(await self.quote())
                self.assertEqual(len(self.requests), 1 + int(side))
                with self.assertRaises(quotes.Unavailable):
                    src, dst, amount, out = ((MINT, USDC, 83_370_000, self.sale) if side else
                                             (USDC, MINT, 420_000, 84_000_000))
                    data = (preview_build(side, amount, out, pool=USDC_POOL) if bridge else
                            direct_build(side, amount, out, OWNER, pool=address(129)))
                    preview.measure(data, OWNER, self.market, src, dst, amount, usdc=1.)

    async def test_invalid_leg_clears_previous_public_evidence_without_retry(self):
        prior = await self.quote()
        self.assertTrue(prior.quote_full)
        for side in (False, True):
            for change in (lambda d: d.update(priceImpactPct="-0.01000000001"),
                           lambda d: d.update(otherAmountThreshold="1"),
                           lambda d: d.update(slippageBps=76),
                           lambda d: d.update(transaction="untrusted"),
                           lambda d: d.update(cleanupInstruction={}),
                           lambda d: d["routePlan"].append(d["routePlan"][0]),
                           lambda d: d["routePlan"][0].update(bps=9999),
                           lambda d: d["swapInstruction"]["accounts"][0].update(pubkey=address(7))):
                self.requests.clear()
                self.change = lambda d, sell: change(d) if sell == side else None
                failed = await self.quote(prior)
                self.refused(failed)
                self.assertEqual(len(self.requests), 1 + int(side))

    async def test_price_band_and_network_fee_check_are_independent(self):
        self.refused(await self.quote(replace(self.market, price=.0048)))
        self.assertEqual(len(self.requests), 1)
        self.sale = sale_amount(404_344)
        self.refused(await self.quote())
        self.sale = sale_amount(405_199)
        c = await self.quote()
        self.assertTrue(c.quote_full, c.quote_status)
        self.assertIn("over 5%", route_risk(c, self.plan, time.time()))
        decision, _ = await VotingEngine().evaluate(c, self.book, time.time())
        self.assertFalse(decision.approved)
        self.assertIn("MACRO_CHIEF", decision.vetoes)
        self.sale = sale_amount(405_200)
        c = await self.quote()
        self.assertFalse(route_risk(c, self.plan, time.time()))
        self.assertTrue(route_risk(c, replace(self.plan, amount=.43), time.time()))

    async def test_changed_or_invalid_usdc_rate_cannot_reuse_a_preview(self):
        for rate in (None, True, .9949, 1.0051, float("nan")):
            self.refused(await self.quote(rate=rate))
        self.assertFalse(self.requests)
        c = await self.quote(rate=.9998)
        self.assertTrue(c.quote_full)
        self.assertIs(quotes.check_preview_rate(c, .9998), c)
        self.refused(quotes.check_preview_rate(c, 1.))

    async def test_cooldown_covers_the_generic_route_too(self):
        calls = []
        def limited(req):
            calls.append(req.url.path)
            return httpx.Response(429, headers={"Retry-After": "60"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(limited), trust_env=False) as client:
            self.refused(await quotes.enrich_quotes(client, self.market, self.plan, preview=True, usdc=1.))
            self.refused(await quotes.enrich_quotes(client, self.market, self.plan))
        self.assertEqual(calls, ["/swap/v2/build"])
