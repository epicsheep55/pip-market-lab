"""Offline, anonymous $8.27 reference. Stop at unsigned preflight, never start a session."""
from __future__ import annotations

import asyncio
import os
import tempfile
from dataclasses import replace
import time
import unittest
from decimal import Decimal
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from agents.trade import make_plan
from core.models import AGENTS, Batch
from core.pipeline import Pipeline
from core.storage import exclusive, write
from data import entry_quotes, market_checks
from data.mock import strong
from live import exchange
from live.admission import Blocked, entry_for
from live.rpc import ata
from live.tokens import TOKEN_2022, USDC, WSOL
from tests.test_admission import FakeBook, NOW, RUN, funded_balance
from tests.test_preflight import FEE, RENT, SOL_USD, token
from tests.test_token2022 import MINT, OWNER, RENT22, PumpRpc, build, newer


CASH = 7_673_400  # Fictional cash plus 0.01 SOL at the assumed price.
PRICE = .005  # Candidate and settlement amounts each use six decimals.
BRIDGE_LIMIT = 726_224  # floor((.82 - (1_521_825 + 50_000) * 59.66 / 10**9) * 10**6)


class SmallWalletRoutes(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("guardian", "supervisor", "worker"):
            self.enterContext(exclusive(self.folder / (name + ".lock")))
        self.book = FakeBook()
        self.book.owner = OWNER
        self.book.view.update(funded_balance("8.27"), wallet=OWNER, usdc_price=1.,
                              authorized=True, pending=False)
        self.assertEqual(int(self.book.view["cash"] * 1_000_000), CASH)
        self.pipe = Pipeline(self.folder, self.book, run_id=RUN)
        self.pipe.workers = SimpleNamespace(
            ready=lambda: True,
            snapshot=lambda: {name: dict(pid=1000 + i, state="ready", heartbeat=NOW)
                              for i, name in enumerate(AGENTS)})
        pid = self.pipe.status["pid"]
        pulse = dict(guardian_id="cd" * 16, at=NOW, state="running")
        write(self.folder / "guardian.json", dict(pulse, pid=pid + 1, supervisor_pid=pid + 2))
        write(self.folder / "supervisor.json", dict(pulse, pid=pid + 2, guardian_pid=pid + 1,
                                                    worker_pid=pid, run_id=RUN, online=12))
        clock = SimpleNamespace(time=lambda: NOW, monotonic=time.monotonic)
        for module in (entry_quotes, market_checks, exchange):
            self.enterContext(patch.object(module, "time", clock))
        self.enterContext(patch.object(entry_quotes, "_GAP", 0))

    async def _check(self, depth, bridge, target, principal, *, min_return=None, spot=PRICE, x_for_dev=False):
        asyncio.get_running_loop().slow_callback_duration = 1.
        rpc = PumpRpc(bridge=bridge)
        rpc.balances["usdc"] = CASH
        rpc.initial[ata(OWNER, USDC)] = token(USDC, CASH)
        rpc.after[1:3] = [token(USDC, CASH - principal), newer(MINT, principal * 200)]
        c = strong(NOW, source="live", mint=MINT, pair=rpc.pool, quote_mint=WSOL if bridge else USDC,
                   price=PRICE, closes=tuple(PRICE * f for f in (.93, .95, .97, .99)),
                   liquidity_usd=depth, token_program=TOKEN_2022, mint_check="verified · restricted routes",
                   x_mentions=None, x_at=None, tg_mentions=None, tg_at=None)
        plan = make_plan(c, self.book.snapshot())
        self.assertEqual(plan.amount, target / 1_000_000)
        requests = []

        def respond(req):
            # One indicative round trip, then a separately priced wallet-sized round trip.
            params = req.url.params
            leg = len(requests)
            screening, sell = leg < 2, leg % 2 == 1
            self.assertEqual(req.url.path, "/swap/v2/order" if screening else "/swap/v2/build")
            self.assertEqual(params.get("taker"), None if screening else OWNER)
            size = target if screening else principal
            raw = int(params["amount"])
            self.assertEqual(raw, requests[-1] if sell else size)
            slip = 74 if screening else 75
            self.assertEqual(params["slippageBps"], str(slip))
            out = size * 98 // 100 if sell else size * 200
            if leg == 3 and min_return is not None:
                # Invert Jupiter's ceil(out * 9925 / 10000) for a precise boundary.
                out = min_return * 10_000 // 9925
            payload = build(sell=sell, bridge=bridge, qty=raw, out=out)
            if bridge:
                a, b = payload["routePlan"]
                wrapped = str(int(size * 1000 / SOL_USD))
                a["swapInfo"]["outAmount"] = b["swapInfo"]["inAmount"] = wrapped
            if screening:
                payload = {k: payload[k] for k in ("inputMint", "outputMint", "inAmount",
                           "outAmount", "routePlan", "swapMode", "priceImpactPct")}
                payload.update(router="metis", slippageBps=slip,
                               otherAmountThreshold=str(out * (10_000 - slip) // 10_000))
            requests.append(int(payload["otherAmountThreshold"]))
            return httpx.Response(200, json=payload, headers={"date": formatdate(NOW, usegmt=True)})

        async def rent_for(run, cycle, mint, program):
            self.assertEqual((run, cycle, mint, program), (RUN, self.pipe.cycle, MINT, TOKEN_2022))
            return await exchange.measure_rent(rpc, program)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False) as client:
            quoted = await entry_quotes.enrich_quotes(client, c, plan)
            self.assertTrue(quoted.quote_full, quoted.quote_status)
            self.assertEqual(len(requests), 2)
            if x_for_dev:
                from core.pipeline import x_slot
                from data import social
                from data.issuer_status import PUMP_SHARING

                # Offline independent authors. Five in the baseline, then ten.
                async def reader(client, mint, end):
                    self.assertEqual((mint, end), (MINT, NOW-15))
                    rows = [{"id":str(i), "sender_id":str(i+500), "posted_at":end-i*(20 if i<=10 else 35),
                             "text":f"Public observation {i} about {MINT}"} for i in range(1,16)]
                    return {"type":"coverage","from":end-600,"through":end,"events":15}, rows
                quoted = replace(quoted,dev_at=None,dev_status=PUMP_SHARING,dev_prior_launches=None,
                                 dev_rugs=None,dev_dumps=None,x_link="https://x.com/Example")
                self.assertEqual(await x_slot([quoted], self.book.snapshot(), NOW), 0)
                with patch.dict(os.environ, {}, clear=True), patch.object(social.time, "time",return_value=NOW):
                    quoted = await social.enrich_social(client, quoted, x_reader=reader)
                self.assertEqual(quoted.x_independent, 10)
                self.assertIsNone(quoted.tg_at)
                self.assertIsNone(quoted.dev_at)
            await self.pipe.process(Batch(source="live", candidates=[quoted],
                                          sources={"BTC": "Kraken", "SOL": "Coinbase"}), now=NOW)
            row, = self.pipe.status["scans"]
            self.assertEqual((row["yes"], row["approved"], row["entered"]), (10, True, False))
            self.assertEqual({v["agent"] for v in row["votes"] if v["vote"] == "NO"},
                             {"DEV_WATCHER" if x_for_dev else "X_SENTIMENT", "TG_SCANNER"})
            order = await entry_for(self.folder, self.book, MINT, NOW - 1, NOW, rent_for=rent_for)
            self.assertEqual((order.raw, order.audited_pool), (principal, rpc.pool))
            batch = Batch(source="live", quote_times={MINT: NOW}, marks={MINT: spot},
                          depths={MINT: depth}, pairs={MINT: rpc.pool})
            feeds = SimpleNamespace(reprice=AsyncMock(return_value=batch))
            checked = await exchange.check_order(client, rpc, feeds, self.book, order, rpc.balances, 1.)
        self.assertEqual(len(requests), 4)
        self.assertEqual(checked.reverse_minimum, requests[3])
        self.assertEqual(checked.prepared.rent, RENT22 + (RENT if bridge else 0))
        self.assertEqual(checked.prepared.fee, FEE)
        self.assertIn("simulateTransaction", dict(rpc.calls))
        cost = Decimal(principal) / 10**6 + Decimal(checked.prepared.rent + FEE) * Decimal("59.66") / 10**9
        self.assertLessEqual(cost, Decimal(".82"))
        return checked

    async def test_x_can_supply_tenth_vote_through_unsigned_checks_without_telegram_or_creator(self):
        checked = await self._check(120_000, True, 820_000, BRIDGE_LIMIT, x_for_dev=True)
        self.assertGreater(checked.reverse_minimum, 699155)
        with self.assertRaisesRegex(Blocked, "15% hard stop"):
            await self._check(80_000, True, 620_000, 620_000, x_for_dev=True)

    async def test_ten_votes_to_direct_usdc_at_both_lower_sizes(self):
        for depth, size in ((40_000, 420_000), (80_000, 620_000)):
            with self.subTest(size=size):
                await self._check(depth, False, size, size)

    async def test_two_new_accounts_fail_lower_sizes_despite_ten_votes(self):
        for depth, size in ((40_000, 420_000), (80_000, 620_000)):
            with self.subTest(size=size), self.assertRaisesRegex(Blocked, "15% hard stop"):
                await self._check(depth, True, size, size)

    async def test_bridge_at_upper_size_with_measured_rent_and_exact_hard_stop_boundary(self):
        # At the capped debit, 85% of cost plus the exit fee is 698511.598575 micro-USDC.
        args = 120_000, True, 820_000, BRIDGE_LIMIT
        with self.assertRaisesRegex(Blocked, "market quote"):
            await self._check(*args, min_return=698_512)
        ok = await self._check(*args, min_return=698_512, spot=PRICE * .99)
        self.assertEqual(ok.reverse_minimum, 698_512)
        with self.assertRaisesRegex(Blocked, "15% hard stop"):
            await self._check(*args, min_return=698_511, spot=PRICE * .99)

    async def test_direct_return_after_fees_one_atomic_unit_either_side(self):
        # 95% of 420000 plus both network charges is 403235.86 micro-USDC.
        args = 40_000, False, 420_000, 420_000
        with self.assertRaisesRegex(Blocked, "market quote"):
            await self._check(*args, min_return=403_236)
        ok = await self._check(*args, min_return=403_236, spot=PRICE * .99)
        self.assertEqual(ok.reverse_minimum, 403_236)
        with self.assertRaisesRegex(Blocked, "95% after network fees"):
            await self._check(*args, min_return=403_235, spot=PRICE * .99)

    async def test_changed_price_stops_a_fully_approved_entry(self):
        with self.assertRaisesRegex(Blocked, "Entry price moved"):
            await self._check(120_000, True, 820_000, BRIDGE_LIMIT, spot=.005151)

    async def test_unchanged_spot_minimum_return_to_one_micro_usdc(self):
        # The reverse sale must price the minimum received, not the ballot target.
        for args, floor in (
                ((40_000, False, 420_000, 420_000), 404_345),
                ((80_000, False, 620_000, 620_000), 596_890),
                ((120_000, True, 820_000, BRIDGE_LIMIT), 699_155)):
            with self.subTest(size=args[-1]):
                self.assertEqual((await self._check(*args, min_return=floor)).reverse_minimum, floor)
                with self.assertRaisesRegex(Blocked, "market quote"):
                    await self._check(*args, min_return=floor - 1)
