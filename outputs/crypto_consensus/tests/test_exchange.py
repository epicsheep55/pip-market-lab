"""Offline checks of USD prices, Jupiter route fidelity, and execution gates.

All HTTP requests go to a local MockTransport. The build decoder receives
synthetic, internally consistent instructions. Preflight and RPC are stubs.
"""
from __future__ import annotations

import asyncio
import base64
import struct
import unittest
from dataclasses import replace
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx

from core.models import Batch
from live import exchange as ex
from live.admission import Blocked, Intent
from live.rpc import USDC, ata
from live.tokens import TOKEN_PROGRAM, MintInfo
from tests.test_preflight import CASH, RENT, SOL, SOL_USD
from tests.test_routes import COST, END, JUP, OWNER, START, address, fixture

NOW = 1_800_000_000
PRICE = START / END
POOL = address(10)
BUY = Intent(JUP, "TST", "BUY", START, PRICE, None, 5, "mock", NOW, audited_pool=POOL)
MIN_OUT = (END * (10_000 - COST) + 9999) // 10_000


def ticker(sol="61.25", usdc="1.0001"):
    return {"error": [], "result": {
        "SOLUSD": {"c": [sol, "1"]}, "USDCUSD": {"c": [usdc, "7"]}}}


def build(qty=START, out=END, sell=False, *, pool=10, bridge=False, shared=True):
    """Set amounts in both the response and the shared route instruction."""
    ids = ((pool, 12) if sell else (12, pool)) if bridge else (pool,)
    payload = fixture(shared=shared, sell=sell, tags=(105,) * len(ids), pool_ids=ids)
    payload.update(inAmount=str(qty), outAmount=str(out),
                   otherAmountThreshold=str((out * (10_000 - COST) + 9999) // 10_000))
    payload["routePlan"][0]["swapInfo"]["inAmount"] = str(qty)
    payload["routePlan"][-1]["swapInfo"]["outAmount"] = str(out)
    ix = payload["swapInstruction"]
    data = bytearray(base64.b64decode(ix["data"]))
    struct.pack_into("<QQ", data, 9 if shared else 8, qty, out)
    ix["data"] = base64.b64encode(data).decode("ascii")
    return payload


def reply(payload, status=200, ago=0, **headers):
    return httpx.Response(status, json=payload,
                          headers={"date": formatdate(NOW - ago, usegmt=True), **headers})


class ExchangeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = NOW
        self.clock = patch.object(ex, "time", SimpleNamespace(time=lambda: self.now))
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.requests = []
        self.responses = []

        def respond(request):
            self.requests.append(request)
            response = self.responses.pop(0)
            if isinstance(response, BaseException):
                raise response
            return response

        self.client = httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False)
        self.addAsyncCleanup(self.client.aclose)
        self.rpc = SimpleNamespace(mint_info=AsyncMock(return_value=MintInfo(TOKEN_PROGRAM, 6, 10**15)))
        self.view = dict(equity=10, sol_price=SOL_USD, lamports=SOL)
        self.book = SimpleNamespace(owner=OWNER, snapshot=Mock(return_value=self.view))
        self.balances = dict(usdc=CASH, tokens={}, lamports=SOL, slot=42)
        self.quotes = Batch(source="live", quote_times={JUP: NOW}, marks={JUP: PRICE},
                            depths={JUP: 25_000}, pairs={JUP: POOL})
        self.feeds = SimpleNamespace(reprice=AsyncMock(return_value=self.quotes))
        self.prepared = SimpleNamespace(fee=19_000, rent=RENT, output=END)
        preflight = patch.object(ex, "preflight", AsyncMock(return_value=self.prepared))
        self.preflight = preflight.start()
        self.addCleanup(preflight.stop)

    def orders(self, forward=None, reverse=None):
        self.responses = [forward if forward is not None else reply(build()),
                          reverse if reverse is not None else reply(build(MIN_OUT, START * 988 // 1000, True))]

    async def checked(self, order=BUY, rate=1.0):
        return await ex.check_order(self.client, self.rpc, self.feeds, self.book,
                                    order, self.balances, rate)

    async def test_usd_reference_and_boundaries(self):
        for rate in ("0.995", "1.0001", "1.005"):
            self.responses = [reply(ticker(usdc=rate), ago=30)]
            self.assertEqual(await ex.reference_prices(self.client), (61.25, float(rate)))
            req = self.requests[-1]
            self.assertEqual(req.method, "GET")
            self.assertEqual(str(req.url).split("?")[0], ex.KRAKEN)
            self.assertEqual(req.url.params["pair"], "SOLUSD,USDCUSD")
            self.assertNotIn("authorization", req.headers)

    async def test_disallow_invalid_or_depegged_rates(self):
        for row in (ticker("nan"), ticker("inf"), ticker("0"), ticker("-1"),
                    ticker(usdc="0.99499"), ticker(usdc="1.00501"), ticker(usdc="NaN"),
                    {**ticker(), "error": ["request refused"]}):
            self.responses = [reply(row)]
            with self.subTest(row=row), self.assertRaises(Blocked):
                await ex.reference_prices(self.client)

    async def test_malformed_ticker_rejected_without_echoing_provider_data(self):
        for malformed in (None, [], {}, {"error": []}, ticker(True), ticker(usdc=True),
                          ticker("provider message"), ticker(usdc="not numeric")):
            self.responses = [reply(malformed)]
            with self.subTest(malformed=malformed), self.assertRaises(Blocked) as exc:
                await ex.reference_prices(self.client)
            self.assertNotIn("provider message", str(exc.exception))
        for closing in ("1.2", [], None, {}, {"0": "1"}):
            row = ticker()
            row["result"]["USDCUSD"]["c"] = closing
            self.responses = [reply(row)]
            with self.subTest(closing=closing), self.assertRaises(Blocked):
                await ex.reference_prices(self.client)

    async def test_stale_future_redirect_oversize_duplicate_and_failed_http(self):
        stamp = {"date": formatdate(NOW, usegmt=True)}
        for response in (
                reply(ticker(), ago=31), reply(ticker(), ago=-6), reply(ticker(), age="31"),
                reply(ticker(), age="-1"), reply(ticker(), age="bad"),
                reply(ticker(), 302, location="https://example.invalid/"),
                reply(ticker(), 429), httpx.Response(200, json=ticker()),
                httpx.Response(200, content=b'{"a":1,"a":2}', headers=stamp),
                httpx.Response(200, content=b"invalid", headers=stamp),
                httpx.Response(200, json=ticker(), headers={**stamp, "content-length": "250001"}),
                httpx.Response(200, content=b"x" * (ex.MAX_BODY + 1),
                               headers={**stamp, "content-length": "1"}),
                httpx.ConnectError("provider message"), httpx.ReadTimeout("provider message")):
            previous = len(self.requests)
            self.responses = [response]
            with self.subTest(response=repr(response)), self.assertRaises(Blocked) as exc:
                await ex.reference_prices(self.client)
            self.assertEqual(len(self.requests), previous + 1)
            self.assertNotIn("provider message", str(exc.exception))

    async def test_buy_uses_reverse_of_minimum_and_real_decoder(self):
        self.orders()
        checked = await self.checked()
        self.assertEqual(checked.order, BUY)
        self.assertEqual(checked.reverse_minimum, 490_295)
        self.assertIs(checked.prepared, self.prepared)
        self.assertEqual((checked.minimum, checked.decimals), (MIN_OUT, 6))
        self.assertAlmostEqual(checked.reference, PRICE)
        self.assertEqual(len(self.requests), 2)
        for req, (src, dst, amount) in zip(
                self.requests, ((USDC, JUP, START), (JUP, USDC, MIN_OUT)), strict=True):
            self.assertEqual(req.method, "GET")
            self.assertEqual(str(req.url).split("?")[0], ex.BUILD)
            self.assertNotIn("authorization", req.headers)
            self.assertEqual(dict(req.url.params), {
                "inputMint": src, "outputMint": dst, "taker": OWNER, "amount": str(amount),
                "slippageBps": "75", "dynamicSwap": "false", "wrapAndUnwrapSol": "false",
                "dexes": ex.DEXES, "transactionVersion": "0", "maxAccounts": "36"})
        self.preflight.assert_awaited_once()
        args = self.preflight.await_args.args
        self.assertEqual((args[1], args[2].minimum, args[3]), (OWNER, MIN_OUT, self.balances))
        self.assertEqual(args[-3:], (USDC, JUP, START))

    async def test_sell_uses_single_quote_and_permits_a_shallower_exit(self):
        self.quotes.depths[JUP] = 1500
        self.quotes.pairs[JUP] = address(11)
        self.responses = [reply(build(END, START, True))]
        sell = replace(BUY, action="HARD_STOP", raw=END, decimals=6)
        checked = await self.checked(sell)
        self.assertEqual(checked.order, sell)
        self.assertIsNone(checked.reverse_minimum)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.preflight.await_args.args[-3:], (JUP, USDC, END))

    async def test_buy_binds_quote_to_audited_pool_and_observation_time(self):
        for changes in (dict(pairs={}), dict(pairs={JUP: address(11)}),
                        dict(quote_times={JUP: NOW - 1})):
            self.orders()
            self.feeds.reprice.return_value = replace(self.quotes, **changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(Blocked, "Entry quote"):
                await self.checked()
        self.preflight.assert_not_awaited()

    async def test_no_new_order_without_audited_pool_and_current_evidence(self):
        for changes in (dict(audited_pool=""), dict(audited_pool=None), dict(observed_at=NOW + 1),
                        dict(observed_at=NOW - 91)):
            with self.subTest(changes=changes), self.assertRaises(Blocked):
                await self.checked(replace(BUY, **changes))
        self.assertEqual(self.requests, [])
        self.preflight.assert_not_awaited()

    async def test_both_route_directions_must_use_only_audited_pool_for_candidate(self):
        for forward in (build(pool=11), fixture(tags=(105, 46), split=True)):
            self.orders(forward=reply(forward))
            with self.subTest(steps=len(forward["routePlan"])), self.assertRaisesRegex(Blocked, "Entry route"):
                await self.checked()
        self.orders(reverse=reply(build(MIN_OUT, START * 988 // 1000, True, pool=11)))
        with self.assertRaisesRegex(Blocked, "Return quote"):
            await self.checked()
        self.preflight.assert_not_awaited()

    async def test_allow_different_pool_only_for_usdc_wsol_bridge(self):
        self.orders(forward=reply(build(bridge=True)),
                    reverse=reply(build(MIN_OUT, START * 988 // 1000, True, bridge=True)))
        checked = await self.checked()
        self.assertEqual(checked.order.audited_pool, POOL)
        self.preflight.assert_awaited_once()

    async def test_reverse_cannot_require_unbudgeted_owner_wsol_rent(self):
        for include_setup in (True, False):
            reverse = build(MIN_OUT, 490_000, True, bridge=True, shared=False)
            if not include_setup:
                reverse["setupInstructions"].pop()
            self.orders(forward=reply(build(bridge=True)), reverse=reply(reverse))
            with self.subTest(include_setup=include_setup), self.assertRaisesRegex(Blocked, "unbudgeted"):
                await self.checked()
        self.preflight.assert_not_awaited()

    async def test_existing_wsol_must_belong_to_owner_and_match_classic_program(self):
        wrapped = ata(OWNER, ex.WSOL)
        existing = dict(account=wrapped, raw=0, decimals=9)
        reverse = build(MIN_OUT, 490_000, True, bridge=True, shared=False)
        for row in (None, {}, {**existing, "account": address(99)},
                    {**existing, "decimals": 6}, {**existing, "program": "wrong"},
                    {**existing, "raw": True}, {**existing, "raw": -1}):
            self.balances["tokens"][ex.WSOL] = row
            self.orders(forward=reply(build(bridge=True)), reverse=reply(reverse))
            with self.subTest(row=row), self.assertRaisesRegex(Blocked, "wrapped SOL"):
                await self.checked()
        self.balances["tokens"][ex.WSOL] = existing
        self.balances["quarantined"] = {wrapped: ex.WSOL}
        self.orders(forward=reply(build(bridge=True)), reverse=reply(reverse))
        with self.assertRaisesRegex(Blocked, "wrapped SOL"):
            await self.checked()
        self.preflight.assert_not_awaited()
        self.balances["quarantined"] = {}
        self.orders(forward=reply(build(bridge=True)), reverse=reply(reverse))
        await self.checked()
        self.preflight.assert_awaited_once()

    async def test_forward_creation_only_works_if_account_cost_already_included(self):
        # A larger entry can clear the hard-stop test even with two accounts.
        amount, out = 750_000, END * 3 // 2
        minimum = (out * (10_000 - COST) + 9999) // 10_000
        order = replace(BUY, raw=amount)
        self.prepared.rent = 2 * RENT
        self.prepared.output = out
        forward = build(amount, out, bridge=True, shared=False)
        reverse = build(minimum, 735_000, True, bridge=True, shared=False)
        self.orders(forward=reply(forward), reverse=reply(reverse))
        self.assertEqual((await self.checked(order)).prepared.rent, 2 * RENT)
        self.preflight.assert_awaited_once()
        forward["setupInstructions"].pop()
        self.orders(forward=reply(forward), reverse=reply(reverse))
        with self.assertRaisesRegex(Blocked, "unbudgeted"):
            await self.checked(order)
        self.preflight.assert_awaited_once()

    async def test_hard_stop_may_use_its_own_simulated_bridge_setup(self):
        self.responses = [reply(build(END, START, True, bridge=True, shared=False))]
        sell = replace(BUY, action="HARD_STOP", raw=END, decimals=6)
        self.prepared.output = START
        self.prepared.rent = RENT
        checked = await self.checked(sell)
        self.assertEqual(checked.prepared.rent, RENT)
        self.assertIsNone(checked.reverse_minimum)
        self.preflight.assert_awaited_once()

    async def test_usdc_drift_cannot_hide_or_manufacture_a_three_percent_usd_move(self):
        qty = 600_000
        self.balances["usdc"] = qty
        order = replace(BUY, raw=qty, price=1.0)
        for rate in (.995, 1.005):
            for spot in (.966, .9699999, .97, 1.03, 1.0300001, 1.034):
                with self.subTest(rate=rate, spot=spot):
                    out = round(qty * rate / spot)
                    threshold = (out * (10_000 - COST) + 9999) // 10_000
                    self.quotes.marks[JUP] = spot
                    self.orders(forward=reply(build(qty, out)),
                                reverse=reply(build(threshold, qty * 988 // 1000, True)))
                    self.preflight.reset_mock()
                    if spot in (.97, 1.03):
                        checked = await self.checked(order, rate)
                        self.assertAlmostEqual(checked.reference, spot / rate)
                        self.assertEqual(checked.reference_usd, spot)
                        self.preflight.assert_awaited_once()
                    else:
                        with self.assertRaisesRegex(Blocked, "Entry price moved"):
                            await self.checked(order, rate)
                        self.preflight.assert_not_awaited()

    async def test_missing_or_lossy_reverse_route_blocks_before_preflight(self):
        for reverse in (reply({}, 503), reply(build(MIN_OUT - 1, START, True)),
                        reply(build(MIN_OUT, START * 92 // 100, True)),
                        reply(build(MIN_OUT, START * 988 // 1000, True), ago=11)):
            self.orders(reverse=reverse)
            with self.assertRaises(Blocked):
                await self.checked()
        self.preflight.assert_not_awaited()

    async def test_nine_decimal_reverse_band_at_both_usdc_limits(self):
        self.rpc.mint_info.return_value = MintInfo(TOKEN_PROGRAM, 9, 10**15)
        self.quotes.marks[JUP] = 1.
        order = replace(BUY, raw=600_000, price=1.)
        forward = build(600_000, 606_000_000)
        self.prepared.output = 606_000_000
        minimum = int(forward["otherAmountThreshold"])
        self.assertEqual(minimum, 601_455_000)
        for rate, low, high in ((.995, 590_774, 622_611), (1.005, 584_895, 616_416)):
            for out in (low - 1, low, high, high + 1):
                with self.subTest(rate=rate, out=out):
                    self.orders(reply(forward), reply(build(minimum, out, True)))
                    self.preflight.reset_mock()
                    if low <= out <= high:
                        checked = await self.checked(order, rate)
                        self.assertEqual(checked.reference_usd, 1.)
                        self.preflight.assert_awaited_once()
                    else:
                        with self.assertRaisesRegex(Blocked, "market quote"):
                            await self.checked(order, rate)
                        self.preflight.assert_not_awaited()

    async def test_executable_return_floor_includes_network_fees_to_the_micro_usdc(self):
        # At the original spot both routes fail the sell-side 3% band.
        # A 1% lower independent mark isolates the fee threshold.
        self.quotes.marks[JUP] = PRICE * .99
        # At $59.66 per SOL the entry and reserved exit cost $0.00411654.
        # Both reverse quotes clear 95% before fees. Only one clears it after.
        self.orders(reverse=reply(build(MIN_OUT, 482_736, True)))
        with self.assertRaisesRegex(Blocked, "95%"):
            await self.checked()
        self.preflight.assert_awaited_once()
        self.orders(reverse=reply(build(MIN_OUT, 482_737, True)))
        self.assertEqual((await self.checked()).reverse_minimum, 479_117)

    async def test_return_price_band_matches_sell_before_preflight(self):
        # At unchanged spot 479,117 clears fees but a sale needs 481,363.
        for out in (482_737, 515_000):
            self.orders(reverse=reply(build(MIN_OUT, out, True)))
            with self.subTest(out=out), self.assertRaisesRegex(Blocked, "market quote"):
                await self.checked()
        self.preflight.assert_not_awaited()
        self.quotes.marks[JUP] = PRICE * .99
        self.orders(reverse=reply(build(MIN_OUT, 506_026, True)))
        await self.checked()
        self.orders(reverse=reply(build(MIN_OUT, 506_027, True)))
        with self.assertRaisesRegex(Blocked, "market quote"):
            await self.checked()
        self.preflight.assert_awaited_once()

    async def test_high_account_rent_that_would_force_an_immediate_stop_is_rejected(self):
        # The total still fits below $1, but two new accounts could make
        # liquidation below the 15% stop likely even if the price holds.
        self.prepared.rent = RENT * 2
        self.orders()
        with self.assertRaisesRegex(Blocked, "hard stop"):
            await self.checked()
        self.preflight.assert_awaited_once()

    async def test_wrong_market_amount_price_impact_or_slippage_blocks(self):
        for response in (reply(build(START + 1)), reply(build(sell=True)), reply(build(out=END * 2)),
                         reply(build(out=END // 2)), reply(build(), ago=11),
                         reply({**build(), "slippageBps": 101}),
                         reply({**build(), "priceImpactPct": ".02"})):
            self.orders(forward=response)
            with self.assertRaises(Blocked):
                await self.checked()
        self.preflight.assert_not_awaited()

    async def test_missing_independent_quote_and_changed_units_block(self):
        for data in ({"source": "mock"}, {"quote_times": {JUP: NOW - 31}},
                     {"quote_times": {JUP: NOW + 1}}, {"quote_times": {}}, {"marks": {}},
                     {"marks": {JUP: float("nan")}}, {"depths": {JUP: 24999.99}}, {"depths": {}}):
            self.orders()
            self.feeds.reprice.return_value = replace(self.quotes, **data)
            with self.subTest(data=data), self.assertRaises(Blocked):
                await self.checked()
        self.feeds.reprice.return_value = self.quotes
        for decimals in (True, -1, 19, 8):
            self.orders()
            self.rpc.mint_info.return_value = MintInfo(TOKEN_PROGRAM, decimals, 10**15)
            with self.assertRaises(Blocked):
                await self.checked(replace(BUY, decimals=6))
        self.preflight.assert_not_awaited()

    async def test_disallow_non_tokens_and_unstable_settlement_before_requests(self):
        for mint in (OWNER, ex.WSOL, USDC):
            with self.assertRaises(Blocked):
                await self.checked(replace(BUY, mint=mint))
        for rate in (1.006, .994, None, False, float("nan")):
            with self.assertRaises(Blocked):
                await self.checked(rate=rate)
        self.assertFalse(self.requests)
        self.preflight.assert_not_awaited()

    async def test_network_cost_and_equity_checks_still_apply_after_preflight(self):
        for changes in (dict(fee=50_001), dict(rent=5_000_001), dict(lamports=1_000_000),
                        dict(equity=8.50)):
            self.orders()
            self.prepared.fee = changes.get("fee", 19_000)
            self.prepared.rent = changes.get("rent", RENT)
            self.view.update(lamports=changes.get("lamports", SOL),
                             equity=changes.get("equity", 10))
            with self.subTest(changes=changes), self.assertRaises(Blocked):
                await self.checked()

    async def test_usdc_premium_counts_toward_one_usd_cap(self):
        # At par this order with rent and fees fits within $1. A 0.5% USDC
        # premium moves its actual combined cost above the allowed ceiling.
        amount = 952_000
        quoted = amount * END // START
        minimum = (quoted * (10_000 - COST) + 9999) // 10_000
        self.balances["usdc"] = amount
        order = replace(BUY, raw=amount)
        for rate in (1., 1.005):
            self.orders(forward=reply(build(amount, quoted)),
                        reverse=reply(build(minimum, amount * 985 // 1000, True)))
            if rate == 1.:
                self.assertEqual((await self.checked(order, rate)).order, order)
            else:
                with self.assertRaisesRegex(Blocked, "size limits"):
                    await self.checked(order, rate)

    async def test_quote_must_still_be_fresh_after_preflight(self):
        for mark_age, duration in ((0, 21), (29, 2)):
            self.orders()
            self.now = NOW
            self.quotes.quote_times[JUP] = NOW - mark_age

            async def delayed(*args, **kwargs):
                self.now += duration
                return self.prepared

            self.preflight.side_effect = delayed
            with self.subTest(mark_age=mark_age), self.assertRaises(Blocked):
                await self.checked(replace(BUY, observed_at=NOW - mark_age))

    async def test_cancellation_propagates(self):
        self.orders()
        self.preflight.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.checked()
