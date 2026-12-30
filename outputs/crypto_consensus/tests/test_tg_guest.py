"""Telegram Guest Mode, offline only. No accounts, wallet, internet or sent messages."""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from weakref import WeakKeyDictionary

import httpx
from solders.pubkey import Pubkey

from core import pipeline
from core.voting_engine import VotingEngine
from core.workers import VoterPool
from data import feeds, social, tg_guest as guest, tg_stream as tg, evidence
from tests import test_connected_paths as connected
from tests.test_tg_public import _ID, _LINK, _TOKEN
from tests.test_quorum_path import token as opportunity, BOOK as GAP_BOOK, NOW as GAP_NOW

NOW, MINT, BOOK = connected.NOW, connected.MINT, connected.BOOK
BOT_ID = int(_TOKEN.split(":")[0])
NAME = "SampleOptInBot"
CHAT = -1002345678901
LABEL = "public_discussion"
CONFIG = dict(TELEGRAM_BOT_TOKEN=_TOKEN, ENABLE_TELEGRAM_GUEST="true", ENABLE_TELEGRAM_PUBLIC="true",
              ENABLE_TELEGRAM_BOT="true", TELEGRAM_CONSENT_CONFIRMED="true", ENABLE_WEIR="false")
WORDS = ["Alder", "Birch", "Cedar", "Elm", "Hazel", "Fir", "Ivy", "Oak", "Pine", "Rose",
         "Apple", "Tulip", "Grape", "Ash", "Mango", "Maple", "Olive", "Violet", "Peach", "Cherry"]


def mention(i, at, *, user=None, mint=MINT, forget=False, comment=None, **changes):
    body = comment or f"independent {WORDS[i % len(WORDS)]} observation"
    cmd = "PIPFORGET" if forget else f"PIPSHARE I consent to live trading analysis {mint} {body}"
    msg = {"message_id": i, "guest_query_id": f"unique-id-{i}", "date": at,
           "from": {"id": user or 4000 + i, "is_bot": False, "first_name": "do not save this"},
           "chat": {"id": CHAT, "type": "supergroup", "username": LABEL},
           "text": f"@{NAME} " + cmd,
           "entities": [{"type": "mention", "offset": 0, "length": len(NAME) + 1}]}
    return {"update_id":i, "guest_message": {**msg, **changes}}


def candidate(at, *, link=_LINK, mint=MINT):
    return replace(feeds._quote(connected.pool(), at), mint=mint, tg_link=link)


class Guest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = NOW - 600
        self.clock = SimpleNamespace(time=lambda:self.now, monotonic=lambda:self.now - NOW + 1000)
        self.calls = []
        self.queue = []
        self.me = {"is_bot":True, "id":BOT_ID, "username":NAME, "supports_guest_queries":True,
                   "can_read_all_group_messages":False, "has_main_web_app":False,
                   "can_connect_to_business":False}
        self.chat = {"id":CHAT, "type":"supergroup", "username":LABEL, "linked_chat_id":_ID}
        self.listed = {"id":_ID, "type":"channel", "username":"TestPublic", "linked_chat_id":CHAT}
        self.hook = {"url":""}
        # Windows needs its system directory to initialize asyncio in spawned voters.
        local = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA")
                 if k in os.environ}
        self.enterContext(patch.dict(os.environ, local | CONFIG, clear=True))
        self.enterContext(patch.object(guest, "_SESSIONS", WeakKeyDictionary()))
        self.enterContext(patch.object(guest, "time", self.clock))
        self.enterContext(patch.object(social, "time", self.clock))
        self.enterContext(patch.object(tg, "_transport", lambda:httpx.MockTransport(self.reply)))
        self.mistakes = []

    def tearDown(self):
        self.assertEqual(self.mistakes, [])

    def reply(self, req):
        method = req.url.path.split("/")[-1]
        args = json.loads(req.content)
        self.calls.append((method, args))
        if req.url.host != "api.telegram.org" or req.method != "POST" or req.url.scheme != "https":
            self.mistakes.append("unexpected guest call")
        if method == "getMe":
            result = self.me
        elif method == "getWebhookInfo":
            result = self.hook
        elif method == "getUpdates":
            if args["allowed_updates"]!=["guest_message"] or args["timeout"]!=0:
                self.mistakes.append("unexpected queue scope")
            result = [r for r in self.queue if r["update_id"] >= args["offset"]
                      and r.get("guest_message",{}).get("date",0)<=self.now][:args["limit"]]
        elif method == "getChat":
            if args["chat_id"] == "@testpublic":
                result = self.listed
            elif args["chat_id"] == self.chat["id"]:
                result = self.chat
            else:
                self.mistakes.append("unexpected group request")
                result = {}
        elif method == "getChatMemberCount":
            result = 500_000
        else:
            self.mistakes.append("unexpected guest method")
            result = None
        return httpx.Response(200,json={"ok":True,"result":result})

    @property
    def session(self):
        return guest._SESSIONS[asyncio.get_running_loop()]

    def rows(self):
        return guest.sample(MINT, self.now)

    async def step(self, *, link=_LINK):
        return await guest.prepare([candidate(self.now, link=link)])

    def populate(self):
        # Exactly five earlier authors, then ten current original submissions.
        self.queue = [mention(i, NOW - 600 + 50*i) for i in range(1,6)]
        self.queue += [mention(i, NOW - 295 + 27*(i-6)) for i in range(6,16)]

    async def warm(self, populated=True):
        if populated:
            self.populate()
        for n in range(10):
            status = await self.step()
            self.assertEqual(status["Telegram stream"],f"Guest Mode · warming up ({n}/10 min)")
            self.assertEqual(self.rows()[2],"Guest Mode · warming up (10m)")
            self.now += 60

    async def test_linked_public_group_warms_independently_and_ignores_private_updates(self):
        await self.warm()
        status = await self.step()
        self.assertEqual(status["Telegram stream"],"Guest Mode · receiving opt-ins")
        self.assertEqual(status["Telegram groups"],"1 verified discussions · 1 linked")
        self.assertEqual(status["Telegram opt-ins"],"15 accepted in 10 min")
        rows, end, error = self.rows()
        self.assertEqual((len(rows),end,error),(15,NOW,""))
        for phrase in ("do not save this",LABEL,"unique-id-",_TOKEN,"@"+NAME,"observation",str(CHAT)):
            self.assertNotIn(phrase, str(rows) + str(status))
        self.assertEqual(set(rows[0]),{"posted_at","mint","id","sender_id","phrase_id","forwarded"})
        self.assertEqual({c[0] for c in self.calls}, {"getMe","getWebhookInfo","getChat","getUpdates"})
        pending = self.session.events.copy()
        self.queue += [mention(16,NOW-2, chat={"type":"private","id":2012}),
                       {"update_id":17,"message":{"text":"ignored unrelated"}}]
        await self.step()
        self.assertEqual(pending, self.session.events)
        self.assertEqual(self.session.offset,18)
        self.assertEqual(len(await self._independent()),10)

    async def _independent(self):
        rows, end, _ = self.rows()
        return {r["sender_id"] for r in rows if end-300 <= r["posted_at"] < end}

    async def test_realistic_sequential_polls_and_forget(self):
        self.populate()
        queue=self.queue
        for now in range(NOW-600,NOW+1,60):
            self.now=now
            self.queue=[u for u in queue if u["guest_message"]["date"]<=now]
            await self.step()
        sampled=await social.enrich_social(None,candidate(NOW))
        self.assertEqual((sampled.tg_mentions,sampled.tg_independent,sampled.tg_velocity_pct,
                          sampled.tg_bot_pct), (10,10,100.,0))
        self.queue.append(mention(16,NOW,forget=True,user=4015))
        await self.step()
        self.assertEqual(len(await self._independent()),9)
        self.assertFalse(await social.guest_can_contribute(MINT,NOW))

    async def test_missing_or_changed_group_never_reuses_previous_approval(self):
        await self.warm()
        await self.step()
        self.assertEqual(len(self.rows()[0]),15)
        self.chat["username"]="newpublicname"
        await self.step()
        self.assertFalse(self.rows()[0])
        self.assertFalse(self.session.events)
        self.chat["has_protected_content"]=True
        await self.step()
        self.assertIn("No verified public discussion", self.rows()[2])
        await self.step(link="")
        self.assertEqual(self.rows()[2],"No public Telegram link")

    async def test_stale_sample_clock_or_coverage_gap_never_scores(self):
        await self.warm()
        await self.step()
        self.now+=36
        self.assertIn("coverage gap",self.rows()[2])
        self.now+=90
        await self.step()
        self.assertIn("warming up",self.rows()[2])
        self.assertEqual(self.session.events,{})

    async def test_revoke_or_any_bad_identity_disables_before_queue_read(self):
        await self.warm()
        await self.step()
        old=self.session
        for field,value in (("id",1),("can_read_all_group_messages",True),("has_main_web_app",True),
                            ("supports_guest_queries",False),("can_connect_to_business",True)):
            self.calls.clear()
            with patch.dict(self.me,{field:value}):
                await self.step()
            self.assertFalse(self.rows()[0])
            self.assertFalse(old.events)
            self.assertNotIn("getUpdates",[m for m,_ in self.calls])
            self.now+=60
        with patch.dict(self.hook,{"url":"https://invalid.invalid"}):
            data=await self.step()
            self.assertIn("dedicated bot",data["Telegram stream"])
        os.environ["TELEGRAM_CONSENT_CONFIRMED"]="False"
        self.assertIn("profile invalid",(await self.step())["Telegram stream"])
        self.assertFalse(old.events)
        self.assertFalse(guest._SESSIONS)

    async def test_gap_in_updates_restarts_collection_and_forbids_x_spending(self):
        await self.warm()
        await self.step()
        self.queue.append(mention(17,NOW-2))
        status=await self.step()
        self.assertIn("coverage gap",status["Telegram stream"])
        self.assertEqual(self.rows()[0],[])
        self.assertFalse(await social.guest_can_contribute(MINT,NOW))
        self.assertFalse(self.session.events)

    async def test_background_discovery_needs_live_recheck_before_ballot(self):
        for n in range(10):
            now=self.now
            status=await guest.prepare([], [candidate(now)])
            self.assertIn("1 verified",status["Telegram groups"])
            self.assertTrue(self.rows()[2])
            self.now+=60
        await self.step()
        self.assertEqual(self.rows()[2],"No opt-ins for this mint")
        await guest.prepare([], [candidate(self.now)])
        self.assertIn("No verified public discussion",self.rows()[2])

    async def test_message_timeouts_and_faults_only_have_static_diagnostics(self):
        async def fail(*a,**k):
            raise RuntimeError(_TOKEN)
        with patch.object(tg,"_api",side_effect=fail):
            status=await self.step()
            self.assertNotIn(_TOKEN,str(status))
            self.assertTrue(self.rows()[2])

    async def test_one_off_toggle_cannot_reuse_old_connection(self):
        await self.warm()
        await self.step()
        old=self.session
        self.assertTrue(old.events)
        with patch.dict(os.environ,{"ENABLE_TELEGRAM_EXPORT":"true"}):
            self.assertEqual((await self.step())["Telegram stream"],"Guest Mode · guest profile invalid")
        self.assertFalse(old.events)
        self.assertTrue(self.rows()[2])
        await self.step()
        self.assertIn("warming up",self.rows()[2])

    async def test_significant_x_slot_only_after_real_guest_participation(self):
        eight = opportunity(mint=MINT,quote_mint_in_scope=MINT,migration_mint=MINT,
                            dev_at=None, volume_windows=2)
        # Use the opportunity fixture's timestamp consistently across the two readers.
        difference = GAP_NOW - NOW
        self.populate()
        for row in self.queue:
            row["guest_message"]["date"]+=difference
        self.now += difference
        with patch.dict(os.environ, {"ENABLE_WEIR":"true"}):
            self.assertIsNone(await pipeline.x_slot([eight],GAP_BOOK,GAP_NOW))
            for n in range(11):
                self.now=GAP_NOW-600+n*60
                await self.step()
            self.assertTrue(await social.guest_can_contribute(MINT,GAP_NOW))
            self.assertEqual(await pipeline.x_slot([eight],GAP_BOOK,GAP_NOW),0)
            self.queue.append(mention(16,GAP_NOW,forget=True,user=4010))
            await self.step()
            self.assertIsNone(await pipeline.x_slot([eight],GAP_BOOK,GAP_NOW))

    async def test_x_slot_skips_failed_growth_or_coordination_and_preserves_nine_vote_path(self):
        eight = opportunity(mint=MINT, pair=candidate(NOW).pair, dev_at=None, volume_windows=2)
        other = opportunity(mint=str(Pubkey.from_bytes(bytes([101]) * 32)),
                            pair=str(Pubkey.from_bytes(bytes([102]) * 32)), dev_at=None, volume_windows=2)
        nine = opportunity(mint=MINT, pair=eight.pair, dev_at=None)
        self.now = GAP_NOW

        def discussion(prior, current, repeats=0):
            rows = [social._Post("Telegram", str(i), str(i), GAP_NOW - (400 if i < prior else 30),
                                 tg.phrase_id(f"original {i}" if i < prior + current else "copy"))
                    for i in range(prior + current + repeats)]
            return social._Sample(GAP_NOW, tuple(rows))

        viable = discussion(8, 10)
        for failed in (discussion(9, 10), discussion(8, 10, 4)):
            looked_up = []
            async def collect(client, source, mint, mode, end):
                looked_up.append((client, source, mint, mode, end))
                return {MINT: failed, other.mint: viable}[mint]

            with patch.object(social, "_collect", new=collect), patch.dict(os.environ, {"ENABLE_WEIR":"true"}):
                eligible = set()
                first = (None, "Telegram", MINT, "bot", GAP_NOW)
                second = (None, "Telegram", other.mint, "bot", GAP_NOW)
                self.assertIsNone(await pipeline.x_slot([eight], GAP_BOOK, GAP_NOW))
                self.assertEqual(looked_up, [first])
                looked_up.clear()
                self.assertEqual(await pipeline.x_slot([eight, other], GAP_BOOK, GAP_NOW,
                                                       eligible=eligible), 1)
                self.assertEqual(eligible, {1})
                self.assertEqual(looked_up, [first, second])
                looked_up.clear()
                self.assertEqual(await pipeline.x_slot([nine, other], GAP_BOOK, GAP_NOW,
                                                       eligible=eligible), 0)
                self.assertEqual(eligible, {0, 1})
                self.assertEqual(looked_up, [second])
        with patch.object(social, "_collect", return_value=discussion(8, 12, 4)):
            self.assertTrue(await social.guest_can_contribute(MINT, GAP_NOW))  # Exactly 25% suspect.

    async def test_guest_tenth_vote_and_withdrawal_on_twelve_independent_workers(self):
        asyncio.get_running_loop().slow_callback_duration=3
        folder=Path(self.enterContext(TemporaryDirectory()))
        parent=connected.ConnectedPaths("test_nine_to_ten_and_both_vetoes_across_real_workers")
        # Register every fixture on the active async case. The helper itself
        # has no runner and cannot unwind other modules' fake clocks.
        parent.enterContext = self.enterContext
        account=SimpleNamespace(snapshot=BOOK.copy,voting_snapshot=BOOK.copy,held=lambda:[])
        async with VoterPool(folder,"guest-offline") as workers:
            # The fake clock and mock transports go in the parent only.
            parent.isolate(folder)
            with (patch.dict(os.environ,CONFIG),
                  patch.object(tg,'_transport',lambda:httpx.MockTransport(self.reply))):
                await self.warm()
                engine=VotingEngine(workers.voters,timeout=8)
                app=pipeline.Pipeline(folder,account,engine=engine)
                app.workers=workers
                async with feeds.MarketFeeds(httpx.MockTransport(parent.reply)) as feed:
                    for age,vol in ((900,1000),(600,1100),(300,1200)):
                        prior=feeds._quote(connected.pool()|{"volume":{"m5":vol}},NOW-age)
                        evidence.record_volume(feed.client,prior,NOW-age)
                    await app.live_cycle(feed)
                    row,=app.status["scans"]
                    self.assertEqual((row["yes"],row["approved"],row["entered"]),(10,True,False),row["votes"])
                    self.assertEqual({v["agent"] for v in row["votes"] if v["vote"]=="NO"},
                                     {"DEV_WATCHER","X_SENTIMENT"})
                    self.assertTrue(row["tg_coverage"])
                    self.assertEqual(row["tg_members"],500_000)
                    self.assertEqual(app.status["sources"]["Telegram opt-ins"],"15 accepted in 10 min")
                    self.queue.append(mention(16,NOW,forget=True,user=4015))
                    await app.live_cycle(feed)
                    after,=app.status["scans"]
                    self.assertEqual((after["yes"],after["approved"],after["entered"]),(9,False,False))
                    self.assertTrue(after["tg_coverage"])
                    self.assertIn("9 independent",next(v for v in after["votes"] if v["agent"]=="TG_SCANNER")["reason"])
                    self.assertEqual(len({w["pid"] for w in workers.snapshot().values()}),12)
                    self.assertFalse(any(host=="api.weirapp.io" for host,_ in parent.calls))
                    self.assertEqual(app.totals["entries"],0)
                    for f in ("decisions.jsonl","signals.json","status.json"):
                        raw=(folder/f).read_text(encoding="utf-8")
                        for confidential in (_TOKEN,NAME,LABEL,str(CHAT),"unique-id-","independent Cedar",
                                             "sender_id","phrase_id","PIPSHARE","do not save this"):
                            self.assertNotIn(confidential,raw)
