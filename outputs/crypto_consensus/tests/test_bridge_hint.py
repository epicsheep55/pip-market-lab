"""A rejected detour can redirect one quote request, never supply vote evidence."""
from dataclasses import replace
from email.utils import formatdate
import time
import unittest
from unittest.mock import patch, AsyncMock

import httpx
from solders.pubkey import Pubkey

from agents.proof import route_risk
from agents.trade import make_plan
from core.models import Candidate, Plan
from core.voting_engine import VotingEngine
from data import entry_quotes as quotes
from data.mock import strong
from live.routes import DEX_PROGRAM
from live.tokens import TOKEN_2022, USDC, WSOL
from tests.test_balance_votes import _funded
from tests.test_entry_quotes import (
    BRIDGE_A, BRIDGE_B, MIN_TOKENS, POOL, TOKEN, _response, _single_bridge, _step,
)


class BridgeHint(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.c = Candidate(TOKEN, "TEST", .01, time.time(), pair=POOL, dex_id="pumpswap",
                           quote_mint=WSOL, token_program=TOKEN_2022)
        self.plan = Plan(.42, .1, .003)
        self.enterContext(patch.object(quotes, "_GAP", 0))
        self.other = str(Pubkey.from_bytes(bytes([5]) * 32))

    async def quote(self, change=lambda n, d: None, *, plan=None, credentials=None, narrow=False):
        self.sent = []

        def respond(request):
            self.assertEqual(request.url.path, "/swap/v2/order")
            self.assertFalse({"cookie", "authorization", "x-api-key"} & set(request.headers))
            params = request.url.params
            self.assertFalse({"taker", "receiver", "payer", "dexes"} & set(params))
            self.assertEqual(params["excludeRouters"], "jupiterz,dflow,okx")
            self.sent.append(params)
            n = len(self.sent)
            data = _response(params, True)
            if n == 1:
                raw = int(params["amount"])
                data["routePlan"][:-1] = [
                    _step(USDC, self.other, raw - raw // 1000, 500000, BRIDGE_A, "Raydium CLMM"),
                    _step(self.other, WSOL, 500000, 2500000, BRIDGE_B, "Raydium CLMM"),
                ]
            else:
                _single_bridge(data, "Raydium")
            change(n, data)
            return httpx.Response(200, json=data, headers={"date": formatdate(usegmt=True)})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False,
                                     **(credentials or {})) as client:
            result = await quotes.enrich_quotes(client, self.c, plan or self.plan, narrow_bridge=narrow)
        self.allowed = [set(DEX_PROGRAM) - set(p["excludeDexes"].split(",")) for p in self.sent]
        return result

    async def test_narrow_filters_are_confined_to_an_idle_authorized_upper_ticket(self):
        from core.pipeline import Pipeline
        from tests.test_migration import MINT as BASE, POOL as AUDITED
        view = _funded("8.27",armed=True,authorized=True,pending=False,cash=7.68)
        sample = strong(time.time(),source="live",ticket=.82,mint=BASE,pair=AUDITED,price=.002,
                        quote_mint=WSOL,dex_id="pumpswap",token_program=TOKEN_2022)
        async def selected(c, book):
            with patch("core.pipeline.enrich_quotes",new_callable=AsyncMock,return_value=c) as get:
                await Pipeline._routes(None, object(), c, book)
                get.assert_awaited_once()
                return get.await_args.kwargs
        self.assertEqual(await selected(sample, view), {"narrow_bridge":True})
        for change in (dict(armed=False),dict(authorized=False),dict(pending=True),
                       dict(reference_only=True),dict(positions=[{}]),dict(sol_price=90)):
            self.assertFalse(await selected(sample,view|change))
        for change in (dict(pair=BRIDGE_A),dict(price=.0001),dict(liquidity_usd=80000),
                       dict(quote_mint=USDC),dict(whale_wallets=1),dict(migration_verified=None)):
            self.assertFalse(await selected(replace(sample, **change),view))

    async def test_narrow_buy_and_separate_return_filters_bind_real_minimum(self):
        def narrow(n,d):
            _single_bridge(d,"Raydium" if n==1 else "Raydium CLMM")
        result = await self.quote(narrow, narrow=True)
        self.assertTrue(result.quote_full,result.quote_status)
        self.assertEqual(self.allowed,[{"Raydium","Pump.fun Amm"},{"Raydium CLMM","Pump.fun Amm"}])
        self.assertEqual(self.sent[1]["amount"],str(MIN_TOKENS))
        self.assertEqual(route_risk(result,self.plan,time.time()),"")

    async def test_narrow_return_detour_can_use_spare_attempt_only_for_a_new_full_sale(self):
        def handle(n,d):
            if n == 1:
                _single_bridge(d,"Raydium")
            if n == 2:
                d["routePlan"][1:] = [
                    _step(WSOL,self.other,2_400_000,77_000,BRIDGE_A,"Raydium CLMM"),
                    _step(self.other,USDC,77_000,415_000,BRIDGE_B,"Raydium CLMM")]
        result = await self.quote(handle,narrow=True)
        self.assertTrue(result.quote_full,result.quote_status)
        self.assertEqual(self.allowed,[{"Raydium","Pump.fun Amm"},{"Raydium CLMM","Pump.fun Amm"},
                                       {"Raydium","Pump.fun Amm"}])
        self.assertEqual([r["amount"] for r in self.sent[1:]],[str(MIN_TOKENS)]*2)
        for key,value in (("priceImpact",1.005),("taker",TOKEN),("inAmount","1")):
            def bad(n,d):
                handle(n,d)
                if n == 2:
                    d[key] = value
            refused=await self.quote(bad,narrow=True)
            self.assertFalse(refused.quote_full)
            self.assertEqual(len(self.sent),2)

    async def test_narrow_rejected_first_request_never_reuses_the_same_filter(self):
        def cp_mismatch(n,d):
            if n==1:
                _single_bridge(d,"Pump.fun Amm")
            elif n==2:
                _single_bridge(d,"Raydium CLMM")
            else:
                _single_bridge(d,"Pump.fun Amm")
        result=await self.quote(cp_mismatch,narrow=True)
        self.assertFalse(result.quote_full)
        self.assertEqual(self.allowed,[{"Raydium","Pump.fun Amm"},{"Raydium CLMM","Pump.fun Amm"},
                                       {"Raydium CLMM","Pump.fun Amm"}])
        self.assertIsNone(result.return_quote_raw)

    async def test_clmm_detour_replaced_by_a_fresh_v4_buy_and_a_complete_sell(self):
        result = await self.quote()
        self.assertEqual(self.allowed, [
            {"Raydium", "Raydium CLMM", "Pump.fun Amm"},
            {"Raydium", "Pump.fun Amm"}, {"Raydium", "Pump.fun Amm"}])
        self.assertEqual([p["amount"] for p in self.sent], ["420000", "420000", str(MIN_TOKENS)])
        self.assertEqual([p["inputMint"] for p in self.sent], [USDC, USDC, TOKEN])
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertEqual(route_risk(result, self.plan, time.time()), "")
        self.assertEqual((result.quote_pool, result.quote_mint_in_scope), (POOL, TOKEN))

    def split(self, n, data):
        if n != 1:
            return
        third = str(Pubkey.from_bytes(bytes([6]) * 32))
        data["routePlan"] = [
            _step(USDC, WSOL, 202740, 3349366, BRIDGE_A, "Raydium CLMM", 3270),
            _step(USDC, self.other, 417260, 417571, BRIDGE_B, "Raydium CLMM", 6730),
            _step(self.other, WSOL, 417571, 6893161, third, "Raydium CLMM"),
            _step(WSOL, TOKEN, 10242527, 223127056, POOL, "Pump.fun Amm")]
        data.update(priceImpact=-.622, outAmount="222903929",
                    otherAmountThreshold=str(222903929 * 9926 // 10000))

    async def test_observed_split_only_permits_a_new_route_with_a_new_return(self):
        result = await self.quote(self.split, plan=replace(self.plan, amount=.62))
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertEqual([p["amount"] for p in self.sent], ["620000","620000",str(MIN_TOKENS)])
        self.assertEqual(self.allowed[1], {"Raydium","Pump.fun Amm"})
        self.assertEqual(result.tokens_quote_raw, MIN_TOKENS)
        self.assertNotEqual(result.impact_pct, .622)

    async def test_split_cannot_hide_different_pool_malformed_amounts_or_excess_impact(self):
        for change in (lambda d: d.update(priceImpact=-1.997),
                       lambda d: d.update(feeBps=0),
                       lambda d: d["routePlan"][0]["swapInfo"].update(inAmount="202741"),
                       lambda d: d["routePlan"][2]["swapInfo"].update(inAmount="417570"),
                       lambda d: d["routePlan"][1]["swapInfo"].update(ammKey=BRIDGE_A),
                       lambda d: d["routePlan"][2]["swapInfo"].update(ammKey=POOL),
                       lambda d: d["routePlan"][3]["swapInfo"].update(inAmount="10242528"),
                       lambda d: d["routePlan"][3]["swapInfo"].update(ammKey=BRIDGE_B),
                       lambda d: d["routePlan"][3]["swapInfo"].update(outAmount="223127055"),
                       lambda d: d["routePlan"][0].update(bps=3269),
                       lambda d: d["routePlan"][1].update(candidateSwaps=[{}]),
                       lambda d: d["routePlan"][2]["swapInfo"].update(label="unknown")):
            def mutate(n, data):
                self.split(n, data)
                change(data)
            result = await self.quote(mutate, plan=replace(self.plan, amount=.62))
            self.assertFalse(result.quote_full)
            self.assertEqual(len(self.sent), 1)
            self.assertIsNone(result.tokens_quote_raw)

    async def test_retry_uses_its_own_minimum_both_sizes_and_both_impact_limits(self):
        for amount in (.62, .82):
            def adjust(n, data):
                if n == 2:
                    out = 20_000_000
                    data.update(outAmount=str(out), otherAmountThreshold=str(out * 9926 // 10000))
                    data["routePlan"][-1]["swapInfo"].update(outAmount=str(out))
                if n == 3:
                    data["priceImpact"] = -1.0001
            plan = replace(self.plan, amount=amount)
            result = await self.quote(adjust, plan=plan)
            self.assertEqual([p["amount"] for p in self.sent],
                             [str(int(amount * 1_000_000))] * 2 + ["19852000"])
            self.assertEqual(result.impact_pct, 1.0001)
            self.assertIn("Impact", route_risk(result, plan, time.time()))

    async def test_v4_mixed_detour_keeps_cp_hint(self):
        def adjust(n, data):
            if n == 1:
                data["routePlan"][0]["swapInfo"]["label"] = "Raydium"
            elif n == 2:
                _single_bridge(data, "Raydium CP")
        result = await self.quote(adjust)
        self.assertTrue(result.quote_full)
        self.assertEqual(self.allowed[1], {"Raydium CP", "Pump.fun Amm"})

    async def test_wallet_sized_fixture_needs_an_affordable_return_for_four_voters(self):
        # Simulated data in memory only. This stops at the ballot.
        view = _funded("8.27", cash=7.68)
        self.c = strong(time.time(), ticket=.82, source="live", mint=TOKEN, pair=POOL,
                        quote_mint=WSOL, token_program=TOKEN_2022, x_at=None, tg_at=None)
        plan = make_plan(self.c, view)
        self.assertEqual(plan.amount, .82)
        engine = VotingEngine()
        for impact, expected in ((-.25, 10), (-1.01, 6)):
            def change(n, data):
                if n == 3:
                    data["routePlan"][1]["swapInfo"]["outAmount"] = "808000"
                    data.update(outAmount="807192", otherAmountThreshold=str(807192 * 9926 // 10000),
                                priceImpact=impact)
            token = await self.quote(change, plan=plan)
            ballot, _ = await engine.evaluate(token, view)
            self.assertEqual((ballot.yes, ballot.approved), (expected, expected == 10))
            self.assertEqual(ballot.faults, ())
            self.assertEqual(ballot.vetoes, () if expected == 10 else ("MACRO_CHIEF",))
            if expected == 10:
                self.assertEqual({v["agent"] for v in ballot.votes if v["vote"] == "NO"},
                                 {"TG_SCANNER", "X_SENTIMENT"})

    async def test_bad_or_over_limit_detour_never_earns_a_retry(self):
        for mutate in (lambda d: d.update(priceImpact=-1.0001),
                       lambda d: d["routePlan"][0]["swapInfo"].update(outAmount="500001"),
                       lambda d: d["routePlan"][2]["swapInfo"].update(ammKey=BRIDGE_A),
                       lambda d: d["routePlan"][0].update(bps=9999),
                       lambda d: d.update(taker=self.other)):
            result = await self.quote(lambda n, d: mutate(d) if n == 1 else None)
            self.assertFalse(result.quote_full)
            self.assertEqual(len(self.sent), 1)

    async def test_rejected_retry_never_promotes_stale_quote_or_issues_another_retry(self):
        self.c = await self.quote()
        self.assertTrue(self.c.quote_full)
        for leg, mutate in ((2, lambda d: d.update(priceImpact=1.00001)),
                            (2, lambda d: d["routePlan"][-1]["swapInfo"].update(ammKey=BRIDGE_B)),
                            (2, lambda d: _single_bridge(d, "Pump.fun Amm")),
                            (3, lambda d: _single_bridge(d, "Pump.fun Amm")),
                            (3, lambda d: d["routePlan"][0]["swapInfo"].update(ammKey=BRIDGE_B))):
            result = await self.quote(lambda n, d: mutate(d) if n == leg else None)
            self.assertFalse(result.quote_full)
            self.assertEqual(len(self.sent), leg)
            self.assertIsNone(result.entry_quote_raw)
            self.assertIsNone(result.return_quote_raw)

    async def test_credential_bearing_clients_are_refused_before_sending(self):
        for credentials in ({"cookies": {"unwanted": "value"}}, {"auth": ("test", "unused")}):
            result = await self.quote(credentials=credentials)
            self.assertFalse(self.sent)
            self.assertFalse(result.quote_full)
            self.assertIn("requires public market client", result.quote_status)
