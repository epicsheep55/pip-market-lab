"""Public metadata growth research. All requests use deterministic local fixtures."""
import asyncio
import json
import os
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
from weakref import WeakKeyDictionary

import httpx
from solders.pubkey import Pubkey

from agents.market import tg_scanner
from core.models import Candidate
from data import tg_growth as watch, tg_public as public, tg_stream as tg
from tests.test_tg_public import _TOKEN


def key(i):
    return str(Pubkey.from_bytes(bytes([i])*32))


class Client:
    pass


class Growth(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = Client()
        self.env = self.enterContext(patch.dict(os.environ, {
            "ENABLE_TELEGRAM_PUBLIC": "true", "TELEGRAM_BOT_TOKEN": _TOKEN}, clear=True))
        self.wall = 1700000000
        self.tick = 1000
        self.calls = []
        self.counts = {}
        self.labels = {}
        self.error = None
        clock = SimpleNamespace(time=lambda: self.wall, monotonic=lambda: self.tick)
        for module in (watch, public, tg):
            self.enterContext(patch.object(module, "time", clock))
        self.enterContext(patch.object(tg, "_transport", lambda: httpx.MockTransport(self.reply)))
        self.enterContext(patch.object(public, "_CACHE", WeakKeyDictionary()))
        self.enterContext(patch.object(tg, "_COOLDOWNS", WeakKeyDictionary()))
        self.enterContext(patch.object(watch, "_STATES", WeakKeyDictionary()))

    async def reply(self, request):
        method = request.url.path.rsplit("/",1)[-1]
        params = json.loads(request.content)
        self.calls.append((method, params))
        if self.error == "wait":
            await asyncio.Event().wait()
        if self.error:
            return self.error
        await asyncio.sleep(0)
        if method == "getChat":
            name = params["chat_id"][1:]
            i = int(name[6:])
            result = {"type":"supergroup", "id":-1000000000-i, "username":name,
                      "pinned_message":{"text":"hidden"}, "description":"never record",
                      **self.labels.get(i, {})}
        elif method == "getChatMemberCount":
            result = self.counts.get(-1000000000-params["chat_id"], 500)
        else:
            raise AssertionError("Only public counts and group metadata allowed")
        return httpx.Response(200, json={"ok":True, "result":result})

    def advance(self, seconds=60):
        self.tick += seconds
        self.wall += seconds

    def token(self, n=1, **kw):
        return replace(Candidate(
            mint=key(n), pair=key(200), symbol="demo", creator=key(201), price=.5,
            tg_link=f"https://t.me/Public{n}", observed_at=self.wall,
            volume_5m=3000, volume_median_5m=1000, volume_windows=3, buy_share_pct=70,
            buys_5m=39, sells_5m=23, wash_pct=10, seller_wallets=2, flow_wallets=25,
            flow_at=self.wall, sale_at=self.wall-4), **kw)

    def current(self, *tokens):
        return watch.report(self.client, list(tokens) or [self.token()])

    async def observe(self, *tokens, pool=()):
        tokens = list(tokens) or [self.token()]
        await watch.observe(self.client, tokens, pool)
        return self.current(*tokens)

    async def run_series(self, counts, interval=60):
        for i, n in enumerate(counts):
            if i:
                self.advance(interval)
            self.counts[1] = n
            result = await self.observe()
        return result

    @property
    def history(self):
        return next(iter(watch._STATES[self.client].series.values())).points

    async def test_rising_requires_two_windows_and_never_changes_a_vote(self):
        partial, detail = await self.run_series(range(500,510))
        self.assertEqual(detail, ["Group · 9/10 min · buying confirmed"])
        self.assertIn("0 measured", partial["Telegram growth"])
        self.advance()
        self.counts[1] = 510
        c = self.token()
        before = await tg_scanner(SimpleNamespace(token=c,now=self.wall))
        summary, detail = await self.observe(c)
        after = await tg_scanner(SimpleNamespace(token=c,now=self.wall))
        self.assertEqual(before,after)
        self.assertEqual(after["vote"], "NO")
        self.assertIsNone(c.tg_at)
        self.assertEqual(summary,{"Telegram growth":"1 tracking · 1 measured · 1 rising · 0 flagged"})
        self.assertEqual(detail,["Group · Rising +10 · buying confirmed"])
        self.assertEqual({m for m,_ in self.calls},{"getChat","getChatMemberCount"})
        raw = repr(watch._STATES[self.client]) + repr(public._CACHE[asyncio.get_running_loop()])
        for private in (_TOKEN,"public1","hidden","never record",key(1),key(200),"-1000000001"):
            self.assertNotIn(private, raw)

    async def test_capped_cache_and_double_reads_share_actual_timestamps(self):
        c = self.token()
        result, _ = await asyncio.gather(public.public_channel(self.client,c.tg_link), self.observe(c))
        self.assertEqual(result,(500,"public member count only"))
        self.assertEqual(len(self.calls),2)
        self.counts[1] = 520
        for _ in range(3):
            self.advance(19)
            await self.observe()
        self.assertEqual(list(self.history),[(1000,500)])
        self.assertEqual(len(self.calls),2)
        self.advance(3)
        await self.observe()
        self.assertEqual(list(self.history),[(1000,500),(1060,520)])
        self.assertEqual(len(self.calls),4)

    async def test_volatile_churn_spike_and_reversal(self):
        source, label = await self.run_series([500]*10+[530])
        self.assertIn("Spike risk",label[0])
        self.assertIn("1 flagged",source["Telegram growth"])
        self.advance()
        self.counts[1]=502
        source, label = await self.observe(self.token(wash_pct=54))
        self.assertEqual(label,["Group · Reversal risk · churn elevated"])
        self.assertIn("0 rising",source["Telegram growth"])
        self.assertIn("1 flagged",source["Telegram growth"])

    async def test_channel_is_never_labelled_a_group_and_market_is_independent(self):
        self.labels[1]={"type":"channel"}
        summary,label=await self.run_series(range(530,519,-1))
        self.assertEqual(label,["Channel · Falling -10 · buying confirmed"])
        for changes, market in (({"wash_pct":None},"flow missing"),
                                ({"flow_at":self.wall-121},"flow missing"),
                                ({"seller_wallets":0},"no recent sale"),
                                ({"sale_at":self.wall+1},"no recent sale"),
                                ({"volume_windows":2},"buy activity"),
                                ({"volume_5m":1000},"flow mixed")):
            later, detail=self.current(self.token(**changes))
            self.assertEqual(summary,later)
            self.assertTrue(detail[0].endswith(" · "+market))

    async def test_intervals_and_no_fabricated_growth(self):
        for vals, interval, label in (
            (range(3,14),60,"Small baseline"),
            ([500]*11,60,"Flat"),
            (range(5000,5011),60,"Mixed +10"),
            (range(500,506),120,"Sparse readings"),
            (range(500,508),100,"Rising +7"),
            (range(500,509),75,"Rising +8"),
            (range(500,511),67,"Rising +9")):
            with self.subTest(label=label):
                self.advance(180)
                _, detail=await self.run_series(vals,interval)
                self.assertIn(label,detail[0])

    async def test_discovery_warms_background_independent_of_selected_ballots(self):
        groups=tuple(range(1,14))
        self.labels[1]={"type":"channel"}
        for i in range(11):
            self.counts[2]=500+i
            self.calls.clear()
            pool=[self.token(n) for n in groups]
            await watch.observe(self.client,[],pool)
            self.assertLessEqual(len(self.calls),8)
            if i == 0:
                self.assertEqual(len(self.calls),8)
            if i<10:
                self.advance()
        self.assertGreaterEqual(len(watch._STATES[self.client].checked),13)
        # The caller can re-use a background observation on its final pool.
        _,details=await self.observe(self.token(2),pool=pool)
        self.assertIn("Rising +10",details[0])
        other=Client()
        self.assertEqual(watch.report(other,[self.token(2)])[1],["Waiting for sample"])

    async def test_rotation_carries_a_series_without_a_new_observation_or_message(self):
        for round_number in range(8):
            c = self.token(dex_id="raydium", quote_mint=key(51))
            self.counts[1] = 500 + round_number
            await watch.observe(self.client, [], [c])
            self.assertEqual(len(self.history), round_number+1)
            if round_number == 7:
                break
            resting = ((c.mint, c.pair, c.dex_id, c.quote_mint),)
            for _ in range(2):
                self.advance(30)
                self.calls.clear()
                await watch.observe(self.client, [], [], resting=resting)
                self.assertEqual(self.calls, [])
                self.assertEqual(len(self.history), round_number+1)
                self.assertIn("0 tracking", self.current(c)[0]["Telegram growth"])
            self.advance(30)
        self.assertIn("Rising +7", self.current(c)[1][0])
        self.advance(30)
        # The same mint, pool and group on a contradictory venue must reset.
        d = self.token(dex_id="pumpswap", quote_mint=key(51))
        self.assertEqual((await self.observe(d))[1], ["Waiting for sample"])
        self.assertFalse(watch._STATES[self.client].series)
        self.advance(30)
        self.assertIn("0/10 min", (await self.observe(replace(d,observed_at=self.wall)))[1][0])
        self.assertEqual(len(self.history), 1)
        self.advance(30)
        await watch.observe(self.client, [], [])
        self.assertFalse(watch._STATES[self.client].series)

    async def test_listing_changes_shared_link_and_pool_changes(self):
        await self.run_series(range(500,511))
        self.advance()
        self.labels[1]={"id":-1000000088}
        self.assertEqual((await self.observe())[1],["Listing changed"])
        self.advance()
        self.assertIn("0/10 min",(await self.observe())[1][0])
        self.advance()
        self.assertIn("0/10 min",(await self.observe(self.token(pair=key(203))))[1][0])
        self.advance()
        self.calls.clear()
        source, detail=await self.observe(self.token(),self.token(2,tg_link=self.token().tg_link))
        self.assertEqual(detail,["Shared audience"]*2)
        self.assertIn("2 flagged",source["Telegram growth"])
        self.assertFalse(self.calls)
        self.advance()
        self.labels[2]={"id":-1000000088}
        self.assertEqual((await self.observe(self.token(),self.token(2)))[1],["Shared audience"]*2)
        self.assertFalse(watch._STATES[self.client].series)
        self.advance()
        self.assertEqual((await self.observe(self.token(),pool=[self.token(pair=key(202))]))[1],
                         ["Listing changed"])

    async def test_different_mints_on_different_scans_cannot_reuse_a_group(self):
        await self.observe()
        self.advance()
        self.labels[2] = {"id":-1000000001}
        for _ in range(10):
            self.assertEqual((await self.observe(self.token(2)))[1], ["Shared audience"])
            self.advance()
        self.assertIn("0/10 min",(await self.observe(self.token(2)))[1][0])

    async def test_failed_metadata_or_invalid_names_never_form_a_sample(self):
        for changes in ({"tg_link":""},{"tg_link":"https://t.me/+PrivateId"},
                        {"source":"mock"},{"mint":"bad"},{"pair":key(1)},
                        {"observed_at":self.wall-121},{"observed_at":self.wall+1}):
            self.assertIn((await self.observe(self.token(**changes)))[1][0],
                          ("Fresh pool needed","No public link"))
        self.assertFalse(self.calls)
        await self.observe()
        for changes in ({"has_protected_content":True},{"is_scam":None},{"username":"another"},
                        {"is_direct_messages":True},{"type":"private"}):
            self.advance()
            self.labels[1]=changes
            self.assertEqual((await self.observe())[1],["Count unavailable"])
            self.assertFalse(watch._STATES[self.client].series)

    async def test_unavailable_source_and_shared_rate_limit(self):
        self.error=httpx.Response(429,json={"ok":False,"parameters":{"retry_after":96}})
        self.assertEqual((await self.observe())[1],["Rate limited"])
        self.error=None
        self.advance()
        self.assertEqual((await self.observe(self.token(2)))[1],["Rate limited"])
        self.assertEqual(len(self.calls),1)
        self.advance()
        self.assertIn("0/10 min",(await self.observe())[1][0])
        self.advance()
        self.error="wait"
        with patch.object(watch,"_TIMEOUT",.01):
            self.assertEqual((await self.observe())[1],["Count unavailable"])

    async def test_opt_out_generation_gap_and_clock_changes(self):
        await self.run_series(range(500,511))
        self.advance(125)
        self.assertEqual(self.current()[1],["Waiting for sample"])
        self.assertIn("0/10 min",(await self.observe())[1][0])
        self.advance()
        self.wall+=30
        self.assertIn("0/10 min",(await self.observe())[1][0])
        self.advance()
        self.env["PIP_GUEST_GENERATION"]="private generation"
        self.assertIn("0/10 min",(await self.observe())[1][0])
        self.env["ENABLE_TELEGRAM_PUBLIC"]="false"
        self.calls.clear()
        self.assertEqual(await self.observe(),({},[""]))
        self.assertNotIn(self.client,watch._STATES)
        self.assertFalse(self.calls)
        self.env["ENABLE_TELEGRAM_PUBLIC"]="true"
        self.advance()
        await self.observe()
        watch.disconnect(self.client)
        self.assertNotIn(self.client,watch._STATES)

    async def test_cancellation_cannot_publish_partial_growth(self):
        self.error="wait"
        task=asyncio.create_task(self.observe())
        for _ in range(6):
            await asyncio.sleep(0)
            if self.calls:
                break
        self.assertTrue(self.calls)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertNotIn(self.client,watch._STATES)

    def test_public_labels_are_narrow_and_bounded(self):
        label="3 tracking · 2 measured · 1 rising · 1 flagged"
        self.assertEqual(watch.safe_summary(label),label)
        for value in (None,False,{},[],label+" @name",label+"\n",label.replace("1 rising","3 rising"),
                      label.replace("3 tracking","1 tracking"),label.replace("3 tracking","25 tracking"),
                      label.replace("1 flagged","3 flagged"),"unknown"):
            self.assertEqual(watch.safe_summary(value),"")
        for value in (None,False,{},[],"@handle",_TOKEN,"Group · Rising +123456789 · buying confirmed",
                      "Group · 10/10 min · flow missing","Group · Rising +1 · YES","Count unavailable "):
            self.assertEqual(watch.safe_detail(value),"")
