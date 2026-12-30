"""Disposable full-stack market strategy checks. All external interfaces inert."""
import json
import time
import unittest
from dataclasses import replace
from unittest.mock import patch, AsyncMock

from agents.strength import MARKET, ORIGINAL
from core.market_history import INDEX, open_index
from core.models import Batch
from core.pipeline import Pipeline
from core.storage import read, write
from data.mock import strong
from live.admission import Blocked, entry_for
from live import session as s
from live.watch import WatchAccount
from tests import test_balance_integration as f
from tests.test_session import Sandbox, Terminal


class MarketFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fx = t = f.BalanceIntegration(methodName="runTest")
        t.enterContext = self.enterContext
        t.addCleanup = self.addCleanup
        t.setUp()
        self.root = t.state
        self.log = t.state / "decisions.jsonl"

    async def prepare(self, *, warning=False, keep=2, market=True, inactive=False, weaken=True):
        t = self.fx
        await t._fund()
        t.broker = t.session.rpc = t._bank(buy=f.STRONG_BUY, bridge=True)
        t.session.market = market
        t.session.publish("Fixture", available=True)
        now = time.time()
        price = f.STRONG_BUY * 1000 / f.END
        for i in range(keep):
            at = now - (623 if not i else 311)
            c = strong(at, source="live", mint=f.JUP, symbol="TEST", pair=f.POOL,
                       ticket=.80, price=price * (.97 + .01*i), token_program=f.TOKEN_PROGRAM,
                       mint_check="verified", quote_mint=f.WSOL,
                       dev_status="3/3 prior checks, unresolved project risk" if warning and i == 0 else "")
            if warning and not i:
                c = replace(c, pair="another-pool")
            pipe = Pipeline(t.state, t.writer, run_id=f.RUN)
            await pipe.process(Batch(candidates=[c], source="live"), now=at)
        if inactive:
            t.session.enabled_at = time.time() + 180
        blind = dict(x_mentions=None, x_at=None, tg_mentions=None, tg_at=None, dev_rugs=None,
                     dev_at=None, dev_prior_launches=None, quote_mint=f.WSOL)
        if weaken:
            blind.update(whale_net_usd=45, volume_median_5m=25_000)
        return await t._scan(f.STRONG_BUY, 693_000, bridge=True, liquidity=120_000,
                             target=800_000, adverse=blind)

    async def test_market_ten_to_inert_submission_with_original_wallet_limits(self):
        r = await self.prepare()
        t = self.fx
        self.assertEqual(r["roster"], MARKET)
        self.assertEqual(r["yes"], 10, r["votes"])
        self.assertEqual({v["agent"] for v in r["votes"] if v["vote"] == "NO"},
                         {"WHALE_TRACKER", "VOLUME_ANALYST"})
        self.assertTrue(r["approved"])
        self.assertEqual(r["action"], "Awaiting wallet checks")
        await t.session.tick()
        t.send.assert_awaited_once()
        order = t.session.journal.pending["intent"]
        self.assertEqual(order["raw"], f.STRONG_BUY)
        self.assertEqual(len(order["ballot_hash"]), 64)
        self.assertEqual(t.quotes.await_args_list[0].args[2]["amount"], str(f.STRONG_BUY))
        self.assertIsNotNone(t._restart().journal.pending)
        self.assertFalse(t._restart().market)

    async def test_prior_warning_on_same_mint_overrides_eleven_and_restart(self):
        r = await self.prepare(warning=True, weaken=False)
        self.assertIn(f.JUP, open_index(self.root))
        self.assertFalse(r["approved"])
        self.assertIn("warning", next(v["reason"] for v in r["votes"] if v["agent"] == "DEV_WATCHER"))
        await self.fx.session.tick()
        self.fx._never_submitted()

    async def test_history_warmup(self):
        r = await self.prepare(keep=1, weaken=False)
        self.assertFalse(r["approved"])
        await self.fx.session.tick()
        self.fx._never_submitted()

    async def test_earlier_session_cannot_be_used(self):
        r = await self.prepare(inactive=True)
        self.assertTrue(r["approved"])
        await self.fx.session.tick()
        self.fx._never_submitted()

    async def test_original_consent_cannot_use_market_ballot(self):
        r = await self.prepare()
        self.assertTrue(r["approved"])
        t = self.fx
        with self.assertRaisesRegex(Blocked, "strategies differ"):
            await entry_for(t.state, t.session.book, f.JUP, t.session.enabled_at)
        t._never_submitted()

    async def test_replaced_history_during_price_check(self):
        r = await self.prepare()
        t = self.fx
        self.assertTrue(r["approved"])
        order = await t.session.next_order(time.time())
        self.assertTrue(order.buy)
        path = t.state / INDEX
        from core.market_history import save_index
        save_index(t.state, {f.JUP})
        with self.assertRaises(Blocked):
            await t.session.recheck(order)
        path.unlink()
        with self.assertRaises(Blocked):
            await t.session.recheck(order)
        t._never_submitted()

    async def test_reject_forged_missing_or_replayed_evidence(self):
        r = await self.prepare()
        t = self.fx
        self.assertTrue(r["approved"])
        order = await t.session.next_order(time.time())
        for name in ("status.json", "signals.json"):
            source = read(self.root / name)
            for bad in (ORIGINAL, "", None):
                write(self.root / name, source | {"roster": bad})
                with self.assertRaises(Blocked):
                    await t.session.recheck(order)
            write(self.root / name, source)
        source = read(self.root / "status.json")
        for patch_row in ({"roster": ORIGINAL}, {"market_at": time.time()-31},
                          {"market_hash": "a"*64}, {"approved": False}, {"reference_only": True}):
            write(self.root / "status.json", source | {"scans": [source["scans"][0] | patch_row]})
            with self.assertRaises(Blocked):
                await t.session.recheck(order)
        write(self.root / "status.json", source)
        lines = self.log.read_bytes().splitlines(keepends=True)
        self.assertEqual(len(lines), 3)
        bad = json.loads(lines[1])
        bad["evidence"]["price"] *= .9
        for payload in (lines[1:], lines[:-1], lines + [lines[-1]], lines + [b'{'],
                        [lines[0], json.dumps(bad).encode() + b'\n', lines[2]]):
            self.log.write_bytes(b''.join(payload))
            with self.assertRaises(Blocked):
                await t.session.recheck(order)
        self.log.write_bytes(b''.join(lines))
        await t.session.recheck(order)
        t._never_submitted()

    async def test_rejected_buy_when_current_order_not_approved(self):
        r = await self.prepare(market=False)
        self.assertEqual(r["roster"], ORIGINAL)
        self.assertFalse(r["approved"])
        self.fx.session.market = True
        await self.fx.session.tick()
        self.fx._never_submitted()


class StrategyWindow(Sandbox, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.provision()
        self.enterContext(patch.object(s.sys, "stdin", Terminal()))
        self.enterContext(patch.object(s.sys, "stderr", Terminal()))
        self.rates.return_value = (60., 1.)
        self.balance.update(lamports=10_000_000, usdc=7_400_000)

    async def test_market_cannot_take_over_first_funding_or_original_confirmation(self):
        visible = []
        async def observe(sess):
            sess.publish("Test", available=True)
            visible.append(WatchAccount(self.state).snapshot().get("entry_strategy"))
        with self.monitor(), patch.object(s.Session, "run", new=observe):
            self.answer("ARM MARKET NO PAUSE ABCDEF 8.00")
            with self.assertRaisesRegex(Blocked, "existing funded"):
                await s.operate(self.state, "arm-market")
            self.assertFalse((self.root / "book.json").exists())
            self.answer("ARM NO PAUSE ABCDEF 8.00")
            await s.operate(self.state, "arm-balance")
            with self.assertRaisesRegex(Blocked, "Cancelled"):
                await s.operate(self.state, "arm-market")
            self.assertFalse(WatchAccount(self.state).snapshot()["authorized"])
            self.answer("ARM MARKET NO PAUSE ABCDEF 8.00")
            await s.operate(self.state, "arm-market")
            self.assertEqual(visible, [None, MARKET])
            self.assertNotIn("entry_strategy", WatchAccount(self.state).snapshot())
            self.assertIn("EXPERIMENTAL MARKET STRATEGY", self.out.getvalue())
