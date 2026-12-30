"""Regression checks for freshness, consent, discovery and copied submissions."""
import asyncio
import os
import tempfile
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from solders.pubkey import Pubkey

from data import social, social_access as access, tg_guest as guest, tg_stream as tg
from data.tg_groups import GroupRef
from data.tg_guest_event import ingest
from tests.test_tg_guest import CONFIG, NOW, MINT, CHAT, LABEL, NAME, _ID, _TOKEN, candidate, mention


def post(i, lag, words=None):
    return social._Post("Telegram", str(i),str(i), NOW-lag, tg.phrase_id(words or f"opinion {i}"))


class Scoring(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,CONFIG,clear=True))
        self.enterContext(patch.object(social,"time",SimpleNamespace(time=lambda:NOW)))

    def fields(self,prior,current,x=()):
        _,trimmed,_=social._compare(social._Sample(NOW,tuple(x)),social._Sample(NOW,tuple(prior+current)))
        return social._source_fields("tg",trimmed)

    def test_copies_cannot_increase_growth(self):
        old=[post(i,330+i) for i in range(9)]
        now=[post(i,i) for i in range(10,20)]
        echo=[post(20,4,"copied idea"),post(21,3,"copied idea")]
        checked=self.fields(old,now+echo)
        self.assertEqual(checked["tg_independent"],10)
        self.assertEqual(checked["tg_mentions"],10)
        self.assertEqual(checked["tg_velocity_pct"],11.11)
        self.assertEqual(checked["tg_bot_pct"],16.67)

    def test_copy_cannot_refresh_old_words_or_fill_earlier_window(self):
        old=[post(i,330+i) for i in range(6)]
        now=[post(i,150+i) for i in range(10,20)]
        echo=[post(20,4,"copy"),post(21,3,"copy")]
        self.assertIsNone(self.fields(old,now+echo)["tg_at"])
        self.assertIsNone(self.fields(old[:3]+[post(31,345,"aa"),post(32,360,"aa")],
                                      now+[post(30,10)])["tg_at"])

    def test_x_copy_cannot_shrink_baseline_or_add_an_author(self):
        old=[post(i,330+i) for i in range(9)]
        now=[post(i,i) for i in range(10,20)]
        checked=self.fields(old,now,x=[post(0,100)])
        self.assertEqual(checked["tg_velocity_pct"],11.11)
        self.assertEqual(self.fields(old,now,x=[post(10,100)])["tg_independent"],9)

    def test_timing_skew_does_not_block_withdrawal(self):
        events={}
        allowed={MINT:GroupRef(CHAT,LABEL,_ID,"testpublic")}
        ingest(events,mention(1,NOW-4),allowed,NAME.lower(),NOW-600,NOW)
        self.assertEqual(len(events),1)
        ingest(events,mention(2,NOW+1,user=4001,forget=True),{},NAME.lower(),NOW-600,NOW)
        self.assertFalse(events)
        ingest(events,mention(3,NOW+1),allowed,NAME.lower(),NOW-600,NOW)
        self.assertFalse(events)

    def test_saved_guest_activation_changes_without_secret_material(self):
        with tempfile.TemporaryDirectory() as d:
            buf=Path(d)/"protected"
            settings=dict(mode="telegram-guest-v1",access=_TOKEN,groups="")
            with patch.object(access,"_file",return_value=buf),patch.object(
                    access,"_dpapi",return_value=access._encode(settings)):
                buf.write_bytes(b"first")
                first=access._read("telegram",generation=True)
                buf.write_bytes(b"second")
                next_key=access._read("telegram",generation=True)
                self.assertNotEqual(first["PIP_GUEST_GENERATION"],next_key["PIP_GUEST_GENERATION"])
                self.assertNotIn(_TOKEN,str(first["PIP_GUEST_GENERATION"]))
                self.assertNotIn("PIP_GUEST_GENERATION",access._read("telegram"))


class GuestWindows(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,CONFIG,clear=True))
        self.enterContext(patch.object(guest,"time",SimpleNamespace(time=lambda:NOW,monotonic=lambda:1000)))

    async def test_restart_on_quick_reconsent(self):
        stream=guest._Stream(guest._config()[2])
        stream.events["old"]={}
        guest._SESSIONS[asyncio.get_running_loop()]=stream
        os.environ["PIP_GUEST_GENERATION"]="fresh"
        self.assertIn("changed",guest.sample(MINT,NOW)[2])
        self.assertFalse(stream.events)

    async def test_network_delay_cannot_extend_the_poll_gap(self):
        stream=guest._Stream("fixture",first=NOW-900,through=NOW-121)
        stream.events["old"]={}
        with patch.object(tg,"_api",new=AsyncMock(return_value=[])):
            await stream.poll(None,_TOKEN)
        self.assertEqual(stream.first,NOW)
        self.assertFalse(stream.events)

    async def test_full_rotation_has_room_for_new_groups(self):
        stream=guest._Stream("fixture",first=NOW-900)
        pool=[]
        for i in range(14):
            mint=str(Pubkey.from_bytes(bytes([i+1])*32))
            name="testgroup"+str(i)
            pool.append(candidate(NOW,link="https://t.me/"+name,mint=mint))
            if i<13:
                stream.verified[mint]=guest._Binding(GroupRef(-i-500,name,-i-500,name),NOW-900,NOW-249,NOW)
        async def lookup(_transport,_key,name):
            cid=-500-int(name.removeprefix("testgroup"))
            return GroupRef(cid,name,cid,name)
        with patch.object(guest,"resolve",side_effect=lookup) as resolver:
            await stream.discover(None,_TOKEN,[],pool,NOW)
        self.assertIn(pool[-1].mint,stream.verified)
        self.assertEqual(resolver.await_count,guest._EXTRA)

    async def test_instruction_guide_shows_no_secrets_and_never_polls(self):
        name="demo_bot"
        with (patch.object(access,"_read",return_value=CONFIG),
              patch.object(tg,"_transport",return_value=AsyncMock()),
              patch.object(tg,"_api",new=AsyncMock(return_value=dict(id=123456789,username=name,
                          is_bot=True,supports_guest_queries=True))) as api):
            text=await guest.instructions()
        self.assertEqual(api.await_count,1)
        self.assertEqual(api.await_args.args[-1],"getMe")
        self.assertIn("@demo_bot PIPSHARE I consent to live trading analysis",text)
        self.assertIn("@demo_bot PIPFORGET",text)
        self.assertNotIn(_TOKEN,text)
