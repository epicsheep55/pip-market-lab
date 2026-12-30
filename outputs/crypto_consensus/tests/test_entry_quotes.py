"""Offline fixtures for Jupiter's public /order endpoint. No account is used."""
from __future__ import annotations

import asyncio
import time
import unittest
from dataclasses import replace
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey

from agents.proof import route_risk
from core.evidence_status import describe
from core.models import Candidate, Plan
from data import entry_quotes as quotes
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL

TOKEN, POOL, BRIDGE_A, BRIDGE_B = (str(Pubkey.from_bytes(bytes([n]) * 32)) for n in range(1, 5))
PLAN = Plan(.42, .1)
TOKENS = 12_345_678
MIN_TOKENS = TOKENS * 9_926 // 10_000
MIN_BACK = (415_000 - 415) * 9_926 // 10_000


def _step(src, dst, raw, out, pool, label, bps=10_000):
    return {"bps": bps, "percent": bps / 100, "swapInfo": {
        "ammKey": pool, "label": label, "inputMint": src, "outputMint": dst,
        "inAmount": str(raw), "outAmount": str(out)}}


def _response(params, bridge):
    src, dst = params["inputMint"], params["outputMint"]
    buy = src == USDC
    raw, out = int(params["amount"]), TOKENS if buy else 415_000
    # Jupiter reports gross pool flow and nets the platform fee at the edge.
    routed = raw - raw // 1000 if buy else raw
    if not bridge:
        steps = [_step(src, dst, routed, out, POOL, "Raydium CP")]
    elif buy:
        steps = [_step(USDC, WSOL, routed // 2, 1_200_000, BRIDGE_A, "Raydium", 5000),
                 _step(USDC, WSOL, routed - routed // 2, 1_300_000, BRIDGE_B, "Raydium CLMM", 5000),
                 _step(WSOL, TOKEN, 2_500_000, out, POOL, "Pump.fun Amm")]
    else:
        steps = [_step(TOKEN, WSOL, raw, 2_400_000, POOL, "Pump.fun Amm"),
                 _step(WSOL, USDC, 1_200_000, 210_000, BRIDGE_B, "Raydium CLMM", 5000),
                 _step(WSOL, USDC, 1_200_000, 205_000, BRIDGE_A, "Raydium", 5000)]
    net = out if buy else out - out // 1000
    return {"inputMint": src, "outputMint": dst, "inAmount": str(raw), "outAmount": str(net),
            "feeBps": 10, "feeMint": USDC, "platformFee": {"feeBps": 10, "feeMint": USDC},
            "router": "metis", "swapMode": "ExactIn",
            "slippageBps": 74, "otherAmountThreshold": str(net * 9926 // 10_000),
            "priceImpact": -.08 if buy else -.17, "transaction": None, "taker": None,
            "routePlan": steps}


def _single_bridge(data, venue):
    """Keep the audited PumpSwap hop and replace only the USDC/WSOL bridge."""
    if data["inputMint"] == USDC:
        raw = int(data["inAmount"])
        data["routePlan"][:-1] = [
            _step(USDC, WSOL, raw - raw // 1000, 2_500_000, BRIDGE_A, venue)]
    else:
        data["routePlan"][1:] = [_step(WSOL, USDC, 2_400_000, 415_000, BRIDGE_A, venue)]


class EntryQuotes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.c = Candidate(TOKEN, "TEST", .01, time.time(), pair=POOL, dex_id="raydium",
                           quote_mint=USDC, token_program=TOKEN_PROGRAM, mint_check="verified")
        self.requests = []
        self.status, self.headers = 200, {}
        self.change = lambda data: None
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.MockTransport(self.respond)))
        self.enterContext(patch.object(quotes, "_GAP", 0))

    def respond(self, request):
        self.requests.append(request)
        self.assertEqual((request.method, request.url.scheme, request.url.host, request.url.path),
                         ("GET", "https", "api.jup.ag", "/swap/v2/order"))
        self.assertFalse(request.content)
        self.assertFalse({"x-api-key", "authorization", "cookie"} & set(request.headers))
        params = request.url.params
        self.assertEqual(set(params), {"inputMint", "outputMint", "amount", "slippageBps",
                                       "excludeRouters", "excludeDexes"})
        self.assertEqual(params["slippageBps"], "74")
        self.assertEqual(params["excludeRouters"], "jupiterz,dflow,okx")
        data = _response(params, self.c.quote_mint == WSOL)
        self.change(data)
        return httpx.Response(self.status, json=data,
                              headers={"date": formatdate(usegmt=True), **self.headers})

    def assert_unusable(self, candidate):
        self.assertFalse(candidate.quote_full)
        self.assertTrue(candidate.quote_status)
        self.assertFalse(candidate.quote_pool or candidate.quote_mint_in_scope)
        self.assertEqual((candidate.quote_at, candidate.exit_quote_at, candidate.entry_quote_raw,
                          candidate.tokens_quote_raw, candidate.return_quote_raw, candidate.impact_pct),
                         (None,) * 6)

    async def test_both_legs_bound_to_plan_mint_and_pool(self):
        before = time.time()
        result = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertTrue(before <= result.quote_at <= result.exit_quote_at <= time.time())
        self.assertEqual((result.quote_pool, result.quote_mint_in_scope), (POOL, TOKEN))
        self.assertEqual((result.entry_quote_raw, result.tokens_quote_raw, result.return_quote_raw),
                         (420000, MIN_TOKENS, MIN_BACK))
        self.assertEqual(result.impact_pct, .17)
        self.assertEqual([(r.url.params["inputMint"], r.url.params["outputMint"],
                           r.url.params["amount"]) for r in self.requests],
                         [(USDC, TOKEN, "420000"), (TOKEN, USDC, str(MIN_TOKENS))])

    async def test_full_pump_pool_and_split_raydium_bridge(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap", token_program=TOKEN_2022)
        result = await quotes.enrich_quotes(self.client, self.c, Plan(.82, .25))
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertEqual(result.entry_quote_raw, 820000)
        self.assertEqual(result.return_quote_raw, MIN_BACK)
        for key, value in (("label", "New Venue"), ("ammKey", POOL), ("outputMint", TOKEN),
                           ("outAmount", "123"), ("inAmount", "12")):
            with self.subTest(key=key):
                self.change = lambda d: d["routePlan"][0]["swapInfo"].update({key: value})
                self.assert_unusable(await quotes.enrich_quotes(self.client, self.c, PLAN))

    async def test_pump_quote_with_fee_mint_usdc_but_fee_netted_from_output(self):
        # Captured raw quantities from a keyless quote on a canonical WSOL pool.
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap", token_program=TOKEN_2022)

        def observed(d):
            if d["inputMint"] == USDC:
                d.update(outAmount="2313098581", otherAmountThreshold="2295981651",
                         priceImpact=-.42066129042570477, routePlan=[
                             _step(USDC, WSOL, 1000000, 16947847, BRIDGE_A, "Raydium CLMM"),
                             _step(WSOL, TOKEN, 16947847, 2315413994, POOL, "Pump.fun Amm")])
            else:
                d.update(outAmount="953893", otherAmountThreshold="946834",
                         priceImpact=-1.9548201164161683, routePlan=[
                             _step(TOKEN, WSOL, 2295981651, 16197793, POOL, "Pump.fun Amm"),
                             _step(WSOL, USDC, 16197793, 954847, BRIDGE_B, "Raydium")])

        self.change = observed
        result = await quotes.enrich_quotes(self.client, self.c, Plan(1, .1))
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertEqual((result.entry_quote_raw, result.tokens_quote_raw, result.return_quote_raw),
                         (1_000_000, 2_295_981_651, 946_834))
        self.assertAlmostEqual(result.impact_pct, 1.9548201164161683)
        entry, exit_ = [r.url.params["excludeDexes"].split(",") for r in self.requests]
        self.assertNotIn("Raydium CLMM", entry)
        self.assertIn("Raydium CP", entry)
        self.assertNotIn("Raydium", entry)
        self.assertIn("Raydium CLMM", exit_)
        self.assertIn("Raydium CP", exit_)
        self.assertNotIn("Raydium", exit_)
        for index, key, amount in ((0, "inAmount", "999999"), (0, "inAmount", "999000"),
                                   (1, "outAmount", "2315413995"), (1, "outAmount", "2313098581")):
            self.change = lambda d: (observed(d), d["routePlan"][index]["swapInfo"].update({key: amount}))
            self.assert_unusable(await quotes.enrich_quotes(self.client, self.c, Plan(1, .1)))

    async def test_pump_token_pool_cannot_approve_an_unsupported_pump_bridge(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap", token_program=TOKEN_2022)
        for leg in ("entry", "exit"):
            def incompatible(data):
                if (data["inputMint"] == USDC) == (leg == "entry"):
                    i = 0 if leg == "entry" else 1
                    data["routePlan"][i]["swapInfo"]["label"] = "Pump.fun Amm"
            self.change = incompatible
            got = await quotes.enrich_quotes(self.client, self.c, PLAN)
            self.assert_unusable(got)
            self.assertEqual(got.quote_status, leg + " unsupported SOL bridge")

    async def test_additional_intermediate_token_is_rejected(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap", token_program=TOKEN_2022)
        self.change = lambda d: d["routePlan"][1]["swapInfo"].update(outputMint=BRIDGE_B) \
            if d["outputMint"] == USDC else None
        result = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assert_unusable(result)
        self.assertEqual(result.quote_status, "exit unsupported intermediate asset")

    async def test_pump_bridge_replaced_by_fresh_cp_quote_on_either_leg(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap", token_program=TOKEN_2022)
        for retry_buy in (True, False):
            self.requests.clear()
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.respond)) as client:
                def change(data):
                    buy = data["inputMint"] == USDC
                    excluded = self.requests[-1].url.params["excludeDexes"].split(",")
                    self.assertNotIn("Pump.fun Amm", excluded)
                    if buy != retry_buy:
                        _single_bridge(data, "Raydium")
                    elif "Raydium CP" in excluded:
                        _single_bridge(data, "Pump.fun Amm")
                    else:
                        self.assertIn("Raydium", excluded)
                        self.assertIn("Raydium CLMM", excluded)
                        _single_bridge(data, "Raydium CP")
                        data["priceImpact"] = -.54

                self.change = change
                result = await quotes.enrich_quotes(client, self.c, Plan(.42, .1, .003))
            self.assertTrue(result.quote_full, result.quote_status)
            self.assertEqual(result.impact_pct, .54)
            amounts = [r.url.params["amount"] for r in self.requests]
            self.assertEqual(amounts, ["420000"] * (1 + retry_buy)
                             + [str(MIN_TOKENS)] * (2 - retry_buy))
            self.assertEqual((result.quote_pool, result.return_quote_raw), (POOL, MIN_BACK))

    async def test_three_hop_entry_never_counts_but_can_prompt_a_two_hop_quote(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        other = str(Pubkey.from_bytes(bytes([5]) * 32))

        def change(data):
            if len(self.requests) == 1:
                data["routePlan"][:-1] = [
                    _step(USDC, other, 419580, 500000, BRIDGE_A, "Raydium CLMM"),
                    _step(other, WSOL, 500000, 2_500_000, BRIDGE_B, "Raydium CLMM")]
            else:
                _single_bridge(data, "Raydium CP" if len(self.requests) == 2 else "Raydium")

        self.change = change
        result = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.requests[0].url.params["inputMint"], USDC)
        self.assertEqual(self.requests[1].url.params["inputMint"], USDC)
        self.assertNotEqual(self.requests[0].url, self.requests[1].url)

    async def test_bridge_mismatch_does_not_hide_bad_pool_amount_impact_or_venue(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        for mutation in (lambda d: d["routePlan"][-1]["swapInfo"].update(ammKey=BRIDGE_A),
                         lambda d: d["routePlan"][-1]["swapInfo"].update(inAmount="2499999"),
                         lambda d: d["routePlan"][0]["swapInfo"].update(label="New Venue"),
                         lambda d: d["routePlan"][0].update(candidateSwaps=[{}]),
                         lambda d: d.update(priceImpact=-1.00001),
                         lambda d: d.update(platformFee={"feeBps": 20}),
                         lambda d: d.update(taker=TOKEN)):
            self.requests.clear()
            self.change = lambda d: (_single_bridge(d, "Pump.fun Amm"), mutation(d))
            result = await quotes.enrich_quotes(self.client, self.c, PLAN)
            self.assert_unusable(result)
            self.assertEqual(len(self.requests), 1)
            self.assertEqual(quotes._PACING[self.client].next_alternate, 0)

    async def test_no_retry_for_failed_return(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        self.change = lambda d: (_single_bridge(d, "Pump.fun Amm") if d["inputMint"] == TOKEN
                                 else d.update(priceImpact=-.1))
        result = await quotes.enrich_quotes(self.client, self.c, Plan(.42, .1, .02))
        self.assert_unusable(result)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(quotes._PACING[self.client].next_alternate, 0)

    async def test_over_cap_entry_skips_exit_and_clears_previous_round_trip(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        plan = Plan(.42, .1, .003)
        previous = await quotes.enrich_quotes(self.client, self.c, plan)
        self.assertTrue(previous.quote_full)
        for impact in (-1.01, 1.00001):
            with self.subTest(impact=impact):
                self.requests.clear()
                self.change = lambda d: d.update(priceImpact=impact)
                result = await quotes.enrich_quotes(self.client, previous, plan)
                self.assert_unusable(result)
                self.assertEqual([r.url.params["inputMint"] for r in self.requests], [USDC])
                self.assertEqual(quotes._PACING[self.client].next_alternate, 0)
                expected = f"Impact {abs(impact)}% exceeds the 1% cap on entry · exit quote skipped"
                self.assertEqual(route_risk(result, plan, time.time()), expected)
                evidence = describe(result, plan, time.time())
                self.assertFalse(evidence["quote_coverage"])
                self.assertEqual(evidence["quote_status"], expected)

    async def test_entry_at_cap_still_checks_full_exit_and_its_impact(self):
        plan = Plan(.42, .1, .003)
        for exit_impact in (-1., -1.01):
            with self.subTest(exit_impact=exit_impact):
                self.requests.clear()
                self.change = lambda d: d.update(priceImpact=-1. if d["inputMint"] == USDC else exit_impact)
                result = await quotes.enrich_quotes(self.client, self.c, plan)
                self.assertEqual([r.url.params["inputMint"] for r in self.requests], [USDC, TOKEN])
                self.assertTrue(result.quote_full, result.quote_status)
                self.assertEqual(result.impact_pct, abs(exit_impact))
                self.assertEqual(route_risk(result, plan, time.time()),
                                 "" if exit_impact == -1. else "Impact 1.01% exceeds the 1% cap")

    async def test_alternate_still_requires_audited_pool_and_valid_return(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        for bad_leg in (2, 3):
            self.requests.clear()
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.respond)) as client:
                def change(data):
                    n = len(self.requests)
                    _single_bridge(data, ("Pump.fun Amm", "Raydium CP", "Raydium")[n - 1])
                    if n == bad_leg:
                        data["routePlan"][-1 if n == 2 else 0]["swapInfo"]["ammKey"] = BRIDGE_B

                self.change = change
                result = await quotes.enrich_quotes(client, self.c, PLAN)
                self.assert_unusable(result)
                self.assertIn("route misses audited pool", result.quote_status)
                self.assertEqual(len(self.requests), bad_leg)

    async def test_alternate_quote_never_bypasses_impact_or_after_fee_limits(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        plan = Plan(.42, .1, .003)
        for excessive_impact in (True, False):
            self.requests.clear()
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.respond)) as client:
                def change(data):
                    n = len(self.requests)
                    _single_bridge(data, ("Raydium", "Pump.fun Amm", "Raydium CP")[n - 1])
                    if n == 3:
                        if excessive_impact:
                            data["priceImpact"] = -1.01
                        else:
                            data["routePlan"][-1]["swapInfo"]["outAmount"] = "406000"
                            data.update(outAmount="405594", otherAmountThreshold=str(405594 * 9926 // 10000))

                self.change = change
                result = await quotes.enrich_quotes(client, self.c, plan)
                self.assertTrue(result.quote_full, result.quote_status)
                self.assertIn("Impact" if excessive_impact else "5%", route_risk(result, plan, time.time()))
                self.assertEqual(len(self.requests), 3)

    async def test_alternate_429_stops_the_shared_queue(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")

        def change(data):
            _single_bridge(data, "Pump.fun Amm")
            if len(self.requests) == 2:
                self.status, self.headers = 429, {"retry-after": "30"}

        self.change = change
        results = await asyncio.gather(*(quotes.enrich_quotes(self.client, self.c, PLAN)
                                         for _ in range(3)))
        self.assertEqual(len(self.requests), 2)
        self.assertIn("rate limited", results[0].quote_status)
        for result in results[1:]:
            self.assert_unusable(result)
            self.assertIn("cooldown", result.quote_status)

    async def test_ambiguous_three_hop_quote_cannot_be_used_or_trigger_retry(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        other = str(Pubkey.from_bytes(bytes([5]) * 32))

        def change(data):
            data["routePlan"][:-1] = [
                _step(USDC, other, 419580, 500000, BRIDGE_A, "Raydium CLMM"),
                _step(other, WSOL, 499999, 2_500_000, BRIDGE_B, "Raydium CLMM")]

        self.change = change
        result = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assert_unusable(result)
        self.assertEqual(len(self.requests), 1)

    async def test_concurrent_pump_quotes_share_one_paced_alternate(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        clock = [100.]
        starts = []

        async def wait(delay):
            clock[0] += delay
            await asyncio.sleep(0)

        def change(data):
            starts.append(clock[0])
            _single_bridge(data, "Pump.fun Amm" if data["inputMint"] == TOKEN else "Raydium")

        self.change = change
        self.enterContext(patch.object(quotes, "_GAP", 2.1))
        self.enterContext(patch.object(quotes, "time", SimpleNamespace(
            time=lambda: clock[0], monotonic=lambda: clock[0])))
        self.enterContext(patch.object(quotes, "asyncio", SimpleNamespace(
            sleep=wait, Lock=asyncio.Lock, timeout=asyncio.timeout)))
        results = await asyncio.gather(*(quotes.enrich_quotes(self.client, self.c, Plan(n, .1, .003))
                                         for n in (.42, .42, .42)))
        for result in results:
            self.assert_unusable(result)
            self.assertEqual(result.quote_status, "exit unsupported SOL bridge")
        self.assertEqual(len(starts), 7)
        self.assertTrue(all(b - a >= 2 for a, b in zip(starts, starts[1:])))
        self.assertLess(starts[-1] - starts[0], 20)

    async def test_alternate_skipped_when_remaining_time_cannot_fit_both_legs(self):
        self.c = replace(self.c, quote_mint=WSOL, dex_id="pumpswap")
        clock = [100.]
        self.enterContext(patch.object(quotes, "time", SimpleNamespace(
            time=lambda: clock[0], monotonic=lambda: clock[0])))

        def change(data):
            clock[0] += 12
            _single_bridge(data, "Pump.fun Amm")

        self.change = change
        result = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assert_unusable(result)
        self.assertEqual(len(self.requests), 1)

    async def test_raydium_hint_excludes_pump_for_all_legs(self):
        result = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assertTrue(result.quote_full)
        for request in self.requests:
            excluded = request.url.params["excludeDexes"].split(",")
            self.assertIn("Pump.fun Amm", excluded)
            self.assertFalse(set(excluded).intersection(quotes._RAYDIUM))

    async def test_malformed_or_wrong_entry_never_asks_for_exit(self):
        for key, value in (("transaction", "unexpected"), ("taker", TOKEN), ("error", "untrusted"),
                           ("swapInstruction", {}), ("platformFee", {"feeBps": 2, "feeMint": TOKEN}),
                           ("errorCode", 2), ("router", "jupiterz"), ("swapMode", "ExactOut"),
                           ("inputMint", WSOL), ("outputMint", POOL), ("inAmount", "410000"),
                           ("outAmount", "0001"), ("outAmount", "０１"), ("outAmount", True),
                           ("outAmount", str(2**64)), ("outAmount", "0"), ("outAmount", "1e7"),
                           ("otherAmountThreshold", "1"), ("otherAmountThreshold", str(TOKENS + 1)),
                           ("slippageBps", True), ("slippageBps", 76), ("feeBps", 15),
                           ("feeMint", WSOL), ("routePlan", []), ("routePlan", [{}]),
                           ("priceImpact", None), ("priceImpact", True), ("priceImpact", 101)):
            with self.subTest(key=key, value=value):
                self.requests.clear()
                self.change = lambda d: d.update({key: value})
                result = await quotes.enrich_quotes(self.client, self.c, PLAN)
                self.assert_unusable(result)
                self.assertNotIn("untrusted", result.quote_status)
                self.assertEqual(len(self.requests), 1)

    async def test_failed_exit_erases_previous_evidence(self):
        ready = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assertTrue(ready.quote_full, ready.quote_status)
        for mutate in (lambda d: d.update(inAmount=str(MIN_TOKENS - 1)),
                       lambda d: d["routePlan"][0]["swapInfo"].update(ammKey=BRIDGE_A),
                       lambda d: d["routePlan"][0]["swapInfo"].update(label="Pump.fun Amm"),
                       lambda d: d["routePlan"][0].update(bps=9999),
                       lambda d: d["routePlan"][0].update(candidateSwaps=[{}]),
                       lambda d: d["routePlan"].append(d["routePlan"][0]),
                       lambda d: d.update(transaction="unexpected"),
                       lambda d: d.update(otherAmountThreshold=str(MIN_BACK - 1))):
            self.change = lambda d: mutate(d) if d["outputMint"] == USDC else None
            result = await quotes.enrich_quotes(self.client, ready, PLAN)
            self.assert_unusable(result)
            self.assertIn("exit", result.quote_status)

    async def test_fallback_ratio_uses_percentage_points(self):
        def legacy(d):
            d.pop("priceImpact")
            d["priceImpactPct"] = "-0.002"
        self.change = legacy
        result = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assertTrue(result.quote_full, result.quote_status)
        self.assertAlmostEqual(result.impact_pct, .2)
        for bad in ("nan", "Infinity", "0_1", "0.4 ", True, None):
            self.change = lambda d: (d.pop("priceImpact"), d.update(priceImpactPct=bad))
            self.assert_unusable(await quotes.enrich_quotes(self.client, self.c, PLAN))

    async def test_effective_slippage_including_rounding_cannot_exceed_75_bps(self):
        self.change = lambda d: d.update(slippageBps=75,
                                         otherAmountThreshold=str(int(d["outAmount"]) * 9925 // 10000))
        self.assert_unusable(await quotes.enrich_quotes(self.client, self.c, PLAN))

    async def test_skips_bad_amounts_mocks_invalid_venues_and_default_parameters(self):
        for amount in (0, -1, True, 1.01, .0000001, float("nan"), float("inf")):
            self.assert_unusable(await quotes.enrich_quotes(self.client, self.c, Plan(amount, .1)))
        for change in (dict(source="mock"), dict(mint="bad"), dict(mint=WSOL), dict(pair=TOKEN),
                       dict(quote_mint=POOL), dict(dex_id="other"), dict(token_program=TOKEN_2022)):
            self.assert_unusable(await quotes.enrich_quotes(self.client, replace(self.c, **change), PLAN))
        self.client.params = {"taker": "must-never-be-sent"}
        self.assert_unusable(await quotes.enrich_quotes(self.client, self.c, PLAN))
        self.assertFalse(self.requests)

    async def test_old_data_and_redirects_cannot_be_counted(self):
        for status, headers in ((200, {"age": "90"}), (200, {"date": formatdate(0, usegmt=True)}),
                                (302, {"location": "https://example.org"}), (500, {})):
            self.status, self.headers = status, headers
            self.assert_unusable(await quotes.enrich_quotes(self.client, self.c, PLAN))
        self.assertEqual(len(self.requests), 4)

    async def test_unsupported_public_order_explains_reason_without_remote_body(self):
        self.status = 400
        result = await quotes.enrich_quotes(self.client, self.c, PLAN)
        self.assert_unusable(result)
        self.assertEqual(result.quote_status, "entry no public Jupiter quote (HTTP 400)")

    async def test_clock_reversal_or_expired_pair_invalidates_entire_quote(self):
        for times in ((100, 103, 113), (100, 99, 101)):
            stamps = iter(times)
            with patch.object(quotes, "time", SimpleNamespace(
                    time=lambda: next(stamps), monotonic=time.monotonic)):
                result = await quotes.enrich_quotes(self.client, self.c, PLAN)
                self.assert_unusable(result)
                self.assertIn("expired", result.quote_status)

    async def test_429_does_not_burst_or_retry_queued_candidates(self):
        self.status, self.headers = 429, {"retry-after": "90"}
        results = await asyncio.gather(*(quotes.enrich_quotes(self.client, self.c, PLAN)
                                         for _ in range(3)))
        self.assertEqual(len(self.requests), 1)
        self.assertIn("rate limited", results[0].quote_status)
        for result in results[1:]:
            self.assert_unusable(result)
            self.assertIn("cooldown", result.quote_status)

    async def test_three_concurrent_candidates_are_paced_and_legs_paired(self):
        clock = [100.]
        waits = []

        async def wait(delay):
            waits.append(delay)
            clock[0] += delay
            await asyncio.sleep(0)

        self.enterContext(patch.object(quotes, "_GAP", 2.1))
        self.enterContext(patch.object(quotes, "time", SimpleNamespace(
            time=time.time, monotonic=lambda: clock[0])))
        self.enterContext(patch.object(quotes, "asyncio", SimpleNamespace(
            sleep=wait, Lock=asyncio.Lock, timeout=asyncio.timeout)))
        results = await asyncio.gather(*(quotes.enrich_quotes(self.client, self.c, Plan(n, .1))
                                         for n in (.42, .60, .82)))
        self.assertTrue(all(r.quote_full for r in results))
        self.assertEqual([r.url.params["amount"] for r in self.requests],
                         ["420000", str(MIN_TOKENS), "600000", str(MIN_TOKENS), "820000", str(MIN_TOKENS)])
        self.assertEqual(len(waits), 5)
        self.assertTrue(all(w >= 2 for w in waits))
