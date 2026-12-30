"""Real code against fake Telegram updates. No remote calls or trading."""
from __future__ import annotations

import asyncio
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from core import pipeline
from core.voting_engine import VotingEngine
from core.workers import VoterPool
from data import connection_checks, evidence, feeds, social, tg_guest as guest, tg_stream as tg
from data import tg_guest_setup, tg_membership
from tests import test_tg_guest as g, test_tg_guest_setup as setup
from tests.test_tg_guest import NOW, MINT, NAME, CHAT, LABEL, BOOK, BOT_ID, _TOKEN, candidate

CONFIG = {**g.CONFIG, "ENABLE_TELEGRAM_GUEST":"false", "ENABLE_TELEGRAM_MEMBER":"true"}
KINDS = ["message", "edited_message", "my_chat_member"]


def contribution(i, at, *, user=None, forget=False, **fields):
    msg = g.mention(i, at, user=user, forget=forget)["guest_message"]
    del msg["guest_query_id"]
    command = ("/pipforget@" if forget else "/pipshare@") + NAME
    msg["text"] = command if forget else command + " " + msg["text"].split(" ", 2)[2]
    msg["entities"] = [{"type":"bot_command", "offset":0, "length":len(command)}]
    return {"update_id":i, "message":msg | fields}


class Member(unittest.IsolatedAsyncioTestCase):
    step = g.Guest.step
    rows = g.Guest.rows
    session = g.Guest.session
    tearDown = g.Guest.tearDown

    def setUp(self):
        g.Guest.setUp(self)
        self.enterContext(patch.dict(os.environ, CONFIG))
        self.me.update(supports_guest_queries=False, can_join_groups=True)
        self.role = {"user":{"id":BOT_ID, "is_bot":True}, "status":"member"}

    def reply(self, req):
        method = req.url.path.split("/")[-1]
        args = json.loads(req.content)
        if method not in ("getChatMember", "getUpdates"):
            return g.Guest.reply(self, req)
        self.calls.append((method, args))
        if req.url.host != "api.telegram.org" or req.method != "POST":
            self.mistakes.append("invalid origin")
        if method == "getChatMember":
            if args != {"chat_id":CHAT, "user_id":BOT_ID}:
                self.mistakes.append("may only check bot membership")
            result = self.role
        else:
            if args["allowed_updates"] != KINDS or args["timeout"] != 0:
                self.mistakes.append("unexpected queue scope")
            result = [r for r in self.queue if r["update_id"] >= args["offset"]
                      and r.get("message",{}).get("date",0) <= self.now][:args["limit"]]
        return httpx.Response(200,json={"ok":True,"result":result})

    async def warm(self):
        self.queue = [contribution(i, NOW-600+50*i) for i in range(1,6)]
        self.queue += [contribution(i,NOW-295+27*(i-6)) for i in range(6,16)]
        for n in range(10):
            status = await self.step()
            self.assertEqual(status["Telegram stream"],f"Member mode · warming up ({n}/10 min)")
            self.assertEqual(self.rows()[2],"Member mode · warming up (10m)")
            self.now += 60

    async def test_empty_group_no_queue_read_no_fake_activity(self):
        self.role["status"] = "left"
        for _ in range(12):
            data = await self.step()
            self.now += 60
            self.assertEqual(data, {"Telegram stream":"Member mode · waiting for group access",
                "Telegram groups":"1 verified discussions · 0 enrolled",
                "Telegram opt-ins":"0 accepted in 10 min"})
            self.assertEqual(self.rows()[2], "Bot not a group member")
        self.assertNotIn("getUpdates", [m for m,_ in self.calls])
        self.assertFalse(await social.guest_can_contribute(MINT,self.now))
        self.role["status"] = "member"
        self.queue.append(contribution(1,self.now-1))
        self.assertIn("0/10 min",(await self.step())["Telegram stream"])
        self.assertFalse(self.session.events)
        self.assertEqual(self.rows()[2],"Member mode · warming up (10m)")

    async def test_absent_permission_or_header_cannot_poll(self):
        for key, value in (("supports_guest_queries",True),("can_join_groups",False),
                           ("can_read_all_group_messages",True),("has_main_web_app",True),
                           ("can_connect_to_business",True),("id",True)):
            with patch.dict(self.me,{key:value}):
                self.assertNotIn("verified ·", await connection_checks._telegram())
                await self.step()
                self.assertFalse(self.rows()[0])
                self.now += 60
        with patch.dict(os.environ,{"ENABLE_TELEGRAM_GUEST":"true"}):
            self.assertIn("profile invalid",(await self.step())["Telegram stream"])
        with patch.dict(self.hook, {"url":"https://example.invalid"}):
            self.assertIn("dedicated bot",(await self.step())["Telegram stream"])
        with self.assertRaises(tg.TelegramUnavailable):
            tg._settings()
        self.assertNotIn("getUpdates", [m for m,_ in self.calls])
        self.assertIn("member opt-ins", await connection_checks._telegram())

    async def test_missing_membership_unverified_identity_or_excess_rights(self):
        for role in ("administrator","creator","restricted","kicked","left",None,True):
            self.role["status"]=role
            await self.step()
            self.assertFalse(self.rows()[0])
            self.assertFalse(self.session.enrolled)
            self.now+=60
        self.role["status"]="member"
        for item in (False,None,{},{"id":BOT_ID,"is_bot":False},{"id":BOT_ID+1,"is_bot":True}):
            self.role["user"]=item
            await self.step()
            self.assertEqual(self.rows()[2],"Group membership unverified")
        self.assertNotIn("getUpdates",[m for m,_ in self.calls])

    async def test_removal_resets_history_and_forbids_poll(self):
        await self.warm()
        await self.step()
        self.assertTrue(await social.guest_can_contribute(MINT,NOW))
        self.calls.clear()
        self.role["status"]="left"
        status = await self.step()
        self.assertFalse(self.session.events)
        self.assertEqual(status["Telegram groups"],"1 verified discussions · 0 enrolled")
        self.assertNotIn("getUpdates",[m for m,_ in self.calls])
        self.assertFalse(await social.guest_can_contribute(MINT,NOW))
        self.role["status"]="member"
        self.now+=60
        self.assertIn("0/10 min",(await self.step())["Telegram stream"])
        self.assertFalse(self.session.events)

    async def test_private_updates_discarded_and_group_change_clears_sample(self):
        await self.warm()
        self.queue.extend([contribution(16,NOW-5,chat={"type":"private","id":301}),
                           g.mention(17,NOW-3)])
        data=await self.step()
        self.assertEqual(data["Telegram opt-ins"],"15 accepted in 10 min")
        self.assertEqual(self.session.offset,18)
        self.queue += [{"update_id":18,"my_chat_member":{"chat":{"id":CHAT}}},contribution(19,NOW)]
        await self.step()
        self.assertFalse(self.session.events)
        self.assertFalse(self.session.enrolled)
        self.assertFalse(await social.guest_can_contribute(MINT,NOW))
        self.now+=60
        await self.step()
        self.assertEqual(self.rows()[2],"Member mode · warming up (10m)")

    async def test_loss_of_link_in_background_stops_polls(self):
        await self.step()
        self.calls.clear()
        self.now+=60
        self.listed["linked_chat_id"]=None
        await guest.prepare([],[])
        self.assertNotIn("getUpdates",[m for m,_ in self.calls])
        self.assertFalse(self.session.enrolled)
        self.assertFalse(self.session.events)

    async def test_no_verified_group_no_polls_or_membership_calls(self):
        await self.step(link="")
        self.assertEqual(self.rows()[2],"No public Telegram link")
        self.assertFalse(any(m in ("getChatMember","getUpdates") for m,_ in self.calls))
        self.assertEqual(await tg_membership.membership_status(None,_TOKEN,BOT_ID,[],set()),{})

    async def test_guest_mode_never_inherits_member_window(self):
        await self.warm()
        await self.step()
        previous = self.session
        self.assertEqual(len(previous.events),15)
        with patch.dict(os.environ,{"ENABLE_TELEGRAM_MEMBER":"false","ENABLE_TELEGRAM_GUEST":"true"}):
            self.assertIn("changed",self.rows()[2])
            self.assertFalse(previous.events)
            self.assertFalse(previous.enrolled)

    async def test_tenth_vote_withdrawal_and_private_journal_across_real_workers(self):
        asyncio.get_running_loop().slow_callback_duration=3
        folder=Path(self.enterContext(TemporaryDirectory()))
        parent=g.connected.ConnectedPaths("test_nine_to_ten_and_both_vetoes_across_real_workers")
        parent.enterContext=self.enterContext
        account=SimpleNamespace(snapshot=BOOK.copy,voting_snapshot=BOOK.copy,held=lambda:[])
        async with VoterPool(folder,"members-offline") as workers:
            parent.isolate(folder)
            with patch.dict(os.environ,CONFIG),patch.object(tg,"_transport",lambda:httpx.MockTransport(self.reply)):
                await self.warm()
                app=pipeline.Pipeline(folder,account,engine=VotingEngine(workers.voters,timeout=8))
                app.workers=workers
                async with feeds.MarketFeeds(httpx.MockTransport(parent.reply)) as feed:
                    for age,vol in ((900,1000),(600,1100),(300,1200)):
                        prior=feeds._quote(g.connected.pool()|{"volume":{"m5":vol}},NOW-age)
                        evidence.record_volume(feed.client,prior,NOW-age)
                    await app.live_cycle(feed)
                    row,=app.status["scans"]
                    self.assertEqual((row["yes"],row["approved"],row["entered"]),(10,True,False),row["votes"])
                    self.assertEqual({v["agent"] for v in row["votes"] if v["vote"]=="NO"},
                                     {"DEV_WATCHER","X_SENTIMENT"})
                    self.assertTrue(row["tg_coverage"])
                    self.assertEqual(row["tg_members"],500_000)
                    self.assertEqual(app.status["sources"]["Telegram opt-ins"],"15 accepted in 10 min")
                    self.queue.append(contribution(16,NOW,forget=True,user=4015))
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
                        for secret in (_TOKEN,NAME,LABEL,str(CHAT),"independent Cedar","sender_id",
                                       "phrase_id","/pipshare","do not save this"):
                            self.assertNotIn(secret,raw)


class TelegramSetupRefusal(unittest.IsolatedAsyncioTestCase):
    setUp=setup.GuestSetup.setUp
    read=setup.GuestSetup.read
    save=setup.GuestSetup.save
    handle=setup.GuestSetup.handle
    run_setup=setup.GuestSetup.run_setup

    async def test_fragment_error_has_static_feedback_with_no_profile_change(self):
        description="Bad Request: BOT_GUESTCHAT_FRAGMENT_USERNAME_REQUIRED"
        for value, message in ((description,tg_guest_setup.FRAGMENT_REQUIRED),
                               (description+" "+_TOKEN,tg_guest_setup.CHECK_REMOTE)):
            self.calls.clear()
            self.behavior[3]=httpx.Response(400,json={"ok":False,"error_code":400,"description":value})
            self.assertEqual(await self.run_setup(True),message)
            self.assertEqual(self.writes,[])
            self.assertEqual(self.saved,setup.PUBLIC)
