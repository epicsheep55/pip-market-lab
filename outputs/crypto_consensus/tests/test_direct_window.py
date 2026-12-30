"""No-join consent stream. Synthetic account, clock, messages and market only."""
import asyncio
import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from solders.pubkey import Pubkey

from core import pipeline
from core.voting_engine import VotingEngine
from core.workers import VoterPool
from data import evidence, feeds, social, tg_guest as guest, tg_stream as tg
from data.tg_direct_window import DirectWindow
from tests import test_tg_member as member, test_tg_guest as g
from tests.test_tg_guest import NOW, MINT, BOOK, candidate

DIRECT = dict(member.CONFIG, ENABLE_TELEGRAM_DIRECT="true")


def direct(i, at, **fields):
    msg = member.contribution(i, at, **fields)
    c = msg["message"]
    c["chat"] = {"type": "private", "id": c["from"]["id"], "first_name": "discard"}
    return msg


class Window(unittest.IsolatedAsyncioTestCase):
    step = member.Member.step
    rows = member.Member.rows
    session = member.Member.session
    tearDown = member.Member.tearDown
    reply = member.Member.reply

    def setUp(self):
        member.Member.setUp(self)
        self.role["status"] = "left"
        self.enterContext(patch.dict(os.environ, DIRECT))
        self.now = NOW - 660

    async def warm(self, link=None):
        self.queue = [direct(i, NOW-600+50*i) for i in range(1, 6)]
        self.queue += [direct(i, NOW-295+27*(i-6)) for i in range(6, 16)]
        for n in range(11):
            r = await self.step(**({} if link is None else {"link": link}))
            self.assertIn("Telegram direct", r)
            self.assertFalse(self.rows()[0])
            self.assertEqual("Direct opt-ins warming up (10m)", self.rows()[2])
            self.now += 60

    async def test_no_invite_or_group_listing_needed(self):
        await self.warm("")
        status = await self.step(link="")
        self.assertEqual(status["Telegram direct"], "1 tracked · 15 accepted in 10 min")
        self.assertEqual(status["Telegram opt-ins"], "0 accepted in 10 min")
        self.assertEqual(guest.sample_source(MINT), "Direct opt-ins")
        self.assertEqual(len(self.rows()[0]), 15)
        self.assertEqual(guest.direct_progress(MINT), {"seconds": 600, "previous": 5, "current": 10})
        self.assertTrue(await social.guest_can_contribute(MINT, self.now))
        self.assertNotIn("getChatMember", [k for k,_ in self.calls])
        self.assertNotIn("getChat", [k for k,_ in self.calls])
        self.assertFalse(self.session.events)

    async def test_no_group_direct_mix_during_enrollment_change(self):
        await self.warm()
        await self.step()
        self.assertTrue(self.rows()[0])
        self.role["status"] = "member"
        self.now += 30
        await self.step()
        self.assertEqual(guest.sample_source(MINT), "Verified group")
        self.assertFalse(self.rows()[0])
        self.assertFalse(self.session.direct.events)
        self.role["status"] = "left"
        self.now += 30
        await self.step()
        self.assertEqual(self.rows()[2], "Direct opt-ins warming up (10m)")
        self.assertFalse(self.rows()[0])

    async def test_disable_or_clock_gap_discards_history(self):
        await self.warm()
        await self.step()
        previous = self.session
        self.now += tg._GAP + 1
        await self.step()
        self.assertFalse(self.rows()[0])
        self.assertFalse(previous.direct.events)
        self.assertFalse(previous.direct.summary(self.now).startswith("0 tracked"))
        self.queue.append(direct(16, self.now+5))
        self.now += 30
        await self.step()
        self.assertTrue(previous.direct.events)
        with patch.dict(os.environ, {"ENABLE_TELEGRAM_DIRECT":"false"}):
            self.assertFalse(self.rows()[0])
            self.assertFalse(previous.direct.events)
            self.assertFalse(previous.direct.tracked)
            n=sum(k=="getUpdates" for k,_ in self.calls)
            await self.step()
            self.assertEqual(n,sum(k=="getUpdates" for k,_ in self.calls))

    async def test_private_inbox_never_read_without_valid_dedicated_permissions(self):
        for key in ("ENABLE_TELEGRAM_BOT", "ENABLE_TELEGRAM_MEMBER", "TELEGRAM_CONSENT_CONFIRMED"):
            with patch.dict(os.environ, {key:"false"}):
                await self.step()
        with patch.dict(os.environ,{"TELEGRAM_CHAT_IDS":str(g.CHAT)}):
            await self.step()
        with patch.dict(self.hook,{"url":"https://example.invalid/api"}):
            await self.step()
        self.assertNotIn("getUpdates",[k for k,_ in self.calls])

    async def test_queue_gap_erases_unfinished_window(self):
        await self.warm()
        await self.step()
        self.queue.append(direct(17,NOW))
        result = await self.step()
        self.assertIn("gap", result["Telegram stream"])
        self.assertNotIn("Telegram direct",result)
        self.assertFalse(self.rows()[0])
        self.assertFalse(self.session.direct.events)
        self.assertFalse(self.session.direct.tracked)

    async def test_lost_group_message_resets_other_samples_even_when_delivery_is_delayed(self):
        await self.warm("")
        await self.step(link="")
        other = str(Pubkey.from_bytes(bytes([105]) * 32))
        self.role["status"] = "member"

        async def scan():
            return await guest.prepare([candidate(self.now, link=""), candidate(self.now, mint=other)])

        self.now += 10
        await scan()
        self.assertTrue(self.session.direct.events)
        self.assertIn(other, self.session.enrolled)
        self.role["status"] = "left"
        self.now += 10
        await scan()
        self.assertTrue(self.session.direct.events)
        self.assertFalse(self.session.enrolled)
        self.assertTrue(self.session.lost_groups)
        self.assertNotIn(str(g.CHAT), repr(self.session.lost_groups))
        # Never inspect the body from a group whose membership has lapsed.
        self.queue.append(member.contribution(16, self.now-11, forget=True, user=4015))
        self.now += 10
        with patch("data.tg_guest_event._addressed", side_effect=AssertionError("unverified text")):
            status = await scan()
        self.assertIn("bot membership changed", status["Telegram stream"])
        self.assertFalse(self.session.direct.events or self.session.events or self.session.lost_groups)
        self.assertEqual(self.session.offset, 17)
        self.assertFalse(self.rows()[0])

    async def test_early_unknown_and_unrelated_fail_closed(self):
        first = direct(1,self.now-1)
        other = direct(2,self.now, text="not a contribution")
        self.queue.extend((first,other))
        await self.step()
        self.now+=30
        unknown=direct(3,self.now)
        unknown["message"]["text"]=unknown["message"]["text"].replace(MINT,str(Pubkey.new_unique()))
        self.queue.append(unknown)
        data=await self.step()
        self.assertEqual(data["Telegram direct"],"1 tracked · 0 accepted in 10 min")
        self.assertFalse(self.session.direct.events)

    async def test_consent_tenth_vote_then_withdrawal_on_twelve_workers(self):
        asyncio.get_running_loop().slow_callback_duration=3
        folder = Path(self.enterContext(TemporaryDirectory()))
        parent=g.connected.ConnectedPaths("test_nine_to_ten_and_both_vetoes_across_real_workers")
        parent.enterContext=self.enterContext
        book=SimpleNamespace(snapshot=BOOK.copy,voting_snapshot=BOOK.copy,held=lambda:[])
        async with VoterPool(folder,"offline-volunteers") as workers:
            parent.isolate(folder)
            with patch.dict(os.environ,DIRECT),patch.object(tg,"_transport",lambda:httpx.MockTransport(self.reply)):
                await self.warm()
                app=pipeline.Pipeline(folder,book,engine=VotingEngine(workers.voters,timeout=8))
                app.workers=workers
                async with feeds.MarketFeeds(httpx.MockTransport(parent.reply)) as feed:
                    for age,vol in ((900,1000),(600,1100),(300,1200)):
                        prior=feeds._quote(g.connected.pool()|{"volume":{"m5":vol}},NOW-age)
                        evidence.record_volume(feed.client,prior,NOW-age)
                    await app.live_cycle(feed)
                    row,=app.status["scans"]
                    self.assertEqual((row["yes"],row["approved"],row["entered"]),(10,True,False),row["votes"])
                    self.assertEqual(row["tg_source"],"Direct opt-ins")
                    self.assertTrue(row["tg_coverage"])
                    self.assertEqual({v["agent"] for v in row["votes"] if v["vote"]=="NO"},
                                     {"DEV_WATCHER","X_SENTIMENT"})
                    self.assertIn("15 accepted",app.status["sources"]["Telegram direct"])
                    self.assertIn("0 enrolled",app.status["sources"]["Telegram groups"])
                    self.queue.append(direct(16,NOW,forget=True,user=4015))
                    await app.live_cycle(feed)
                    after,=app.status["scans"]
                    self.assertEqual((after["yes"],after["approved"],after["entered"]),(9,False,False))
                    self.assertTrue(after["tg_coverage"])
                    self.assertIn("9 independent",next(v for v in after["votes"] if v["agent"]=="TG_SCANNER")["reason"])
                    self.assertEqual(len({w["pid"] for w in workers.snapshot().values()}),12)
                    self.assertFalse(any(host=="api.weirapp.io" for host,_ in parent.calls))
                    for f in ("decisions.jsonl","signals.json","status.json"):
                        raw=(folder/f).read_text(encoding="utf-8")
                        for forbidden in (g._TOKEN,g.NAME,str(g.CHAT),"independent Cedar","sender_id",
                                          "phrase_id","/pipshare","do not save this","discard"):
                            self.assertNotIn(forbidden,raw)


class Listed(unittest.TestCase):
    def test_changed_listing_or_unselected_market_cannot_inherit_opt_ins(self):
        first = candidate(NOW)
        for field, value in (("pair", str(Pubkey.new_unique())), ("dex_id", "pumpswap"),
                             ("quote_mint", str(Pubkey.new_unique()))):
            if getattr(first, field) == value:
                value = "raydium"
            state = DirectWindow()
            state.update([first], [], set(), NOW, NOW)
            state.ingest(direct(1, NOW+3), g.NAME.lower(), NOW, NOW+4, {})
            self.assertEqual(state.progress(MINT, NOW+4, NOW, NOW+4),
                             {"seconds": 3, "previous": 0, "current": 1})
            state.update([], [first], set(), NOW+5, NOW)
            self.assertFalse(state.progress(MINT, NOW+5, NOW, NOW+5))
            second = replace(first, observed_at=NOW+6, **{field: value})
            state.update([second], [], set(), NOW+6, NOW)
            self.assertFalse(state.events, field)
            self.assertFalse(state.progress(MINT, NOW+6, NOW, NOW+6).get("current"))
            state.update([second], [first], set(), NOW+7, NOW)
            self.assertNotIn(MINT, state.tracked)

    def test_different_spelling_of_same_public_group_is_not_a_conflict(self):
        from data.public_links import token_links
        links = [{"type":"telegram","url":v} for v in (
            "https://t.me/MarketSample", "https://telegram.me/marketsample/")]
        self.assertEqual(token_links(links)["tg_link"], links[0]["url"])
        self.assertEqual(token_links(links + [{"type":"telegram","url":"https://t.me/OtherLink"}])["tg_link"], "")

    def test_requires_fresh_real_mint_exact_pair_and_continuity(self):
        state=DirectWindow()
        current=candidate(NOW)
        state.update([current],[],set(),NOW,NOW)
        state.ingest(direct(1,NOW+3),g.NAME.lower(),NOW,NOW+4,{})
        self.assertTrue(state.events)
        state.update([],[],set(),NOW+90,NOW)
        self.assertFalse(state.sample(MINT,NOW+90,NOW,NOW+90)[0])
        self.assertTrue(state.events)
        state.update([replace(current,pair=str(Pubkey.new_unique()),observed_at=NOW+91)],[],set(),NOW+91,NOW)
        self.assertFalse(state.events)
        self.assertEqual(state.tracked[MINT].since,NOW+92)
        with patch("data.tg_direct._phrase", side_effect=AssertionError("pre-activation text")):
            state.ingest(direct(2,NOW+91),g.NAME.lower(),NOW,NOW+92,{})
        self.assertFalse(state.events)
        state.ingest(direct(3,NOW+92),g.NAME.lower(),NOW,NOW+92,{})
        self.assertEqual([r["posted_at"] for r in state.events.values()], [NOW+92])
        state.update([replace(current,source="mock")],[],set(),NOW+92,NOW)
        self.assertNotIn(MINT,state.tracked)
        state.update([current],[],set(),NOW+125,NOW)
        self.assertNotIn(MINT,state.tracked)

    def test_one_fresh_discovery_required_no_unrequested_acquisition(self):
        state=DirectWindow()
        pool=[candidate(NOW,mint=str(Pubkey.new_unique())) for _ in range(138)]
        state.update([candidate(NOW)],pool,set(),NOW,NOW-660)
        self.assertEqual(len(state.tracked),128)
        self.assertIn(MINT,state.tracked)
        self.assertFalse(state.sample(MINT,NOW,NOW-660,NOW)[0])
        state.update([candidate(NOW),replace(candidate(NOW),pair=str(Pubkey.new_unique()))],[],set(),NOW,NOW)
        self.assertNotIn(MINT,state.tracked)
