"""Synthetic private Telegram updates, owner instructions and display-only counts."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from agents.common import Context
from agents.market import tg_scanner
from core.models import Candidate, Plan
from data import social, tg_direct, tg_guest, tg_member_setup as setup, tg_stream
from data.tg_direct_window import DirectWindow
from tests import test_quorum_ui as ui
from tests.test_tg_direct_event import BOT, CONSENT, FORGET, MINT, NOW, OTHER, UID, share, update


TOPIC = {"is_topic_message": True, "message_thread_id": 321}


class PrivateTopics(unittest.TestCase):
    def setUp(self):
        self.events = {}
        self.withdrawals = tg_stream.Withdrawals()

    def apply(self, message, *, allowed=frozenset({MINT})):
        tg_direct.ingest_direct(self.events, message, allowed, BOT.lower(), NOW-700, NOW,
                               withdrawals=self.withdrawals)

    def test_topic_and_plain_messages_from_the_same_person_count_once(self):
        self.apply(update(**TOPIC))
        self.apply(update(share("I observed a different move"), mid=99))
        self.apply(update(share("Liquidity has shifted again"), mid=100,
                          **(TOPIC | {"message_thread_id": 322})))
        self.assertEqual(len(self.events), 3)
        for event in self.events.values():
            self.assertEqual(set(event), {"mint", "posted_at", "sender_id", "id",
                                          "phrase_id", "forwarded"})
        posts = social._posts("Telegram", list(self.events.values()), MINT, NOW, "bot")
        data = social._source_fields("tg", social._Sample(NOW, tuple(posts)))
        self.assertEqual(data["tg_independent"], 1)
        self.assertIsNone(data["tg_at"])

    def test_withdrawal_covers_all_topics_even_after_delisting_and_blocks_replay(self):
        self.apply(update(**TOPIC))
        self.apply(update(mid=99))
        self.apply(update(uid=UID+1, **TOPIC))
        self.assertEqual(len(self.events), 3)
        self.apply(update(FORGET, mid=100, **(TOPIC | {"message_thread_id": 322})), allowed=set())
        self.apply(update(mid=101, **TOPIC))
        self.assertEqual([v["sender_id"] for v in self.events.values()],
                         [tg_stream._tag("author", str(UID+1))])
        self.apply(update(FORGET, mid=102, uid=UID+1))
        self.assertFalse(self.events)

    def test_topics_cannot_add_context_or_loosen_private_chat_checks(self):
        bad = [{"message_thread_id": 321}, {"is_topic_message": True}]
        bad += [TOPIC | {"is_topic_message": v} for v in (1, 0, None, "true", False)]
        bad += [TOPIC | {"message_thread_id": v} for v in (True, -1, 0, None, 3.0, "3", 2**31)]
        bad += [TOPIC | {field: {}} for field in ("direct_messages_topic", "sender_chat",
                                                "forward_origin", "reply_to_message",
                                                "guest_query_id", "business_connection_id")]
        bad += [TOPIC | {"chat": {"type": "private", "id": UID, "is_direct_messages": True}},
                TOPIC | {"chat": {"type": "private", "id": UID+1}},
                TOPIC | {"chat": {"type": "channel", "id": UID}},
                TOPIC | {"from": {"id": UID, "is_bot": True}}]
        self.apply(update())
        with patch.object(tg_direct, "_addressed", side_effect=AssertionError("parsed text")):
            for fields in bad:
                with self.subTest(fields=fields):
                    self.apply(update(mid=120, **fields))
                    self.apply(update(FORGET, mid=121, **fields))
        self.assertEqual(len(self.events), 1)

    def test_topic_still_requires_explicit_consent_exact_mint_and_original_comment(self):
        for text in (share().replace(CONSENT, ""), share().replace(CONSENT, "I disagree"),
                     share().replace(BOT, "another_bot"), share(mint=OTHER), share(""),
                     share("copied copied"), share("another address " + OTHER)):
            self.apply(update(text, **TOPIC))
        self.assertFalse(self.events)
        self.apply(update(**TOPIC))
        self.assertEqual(len(self.events), 1)
        self.apply(update(share("replacement text"), edit=True, **TOPIC))
        self.assertFalse(self.events)


class TopicWindow(unittest.IsolatedAsyncioTestCase):
    async def test_same_mint_two_periods_freshness_and_tenth_author_revocation(self):
        window = DirectWindow()
        first = NOW-660
        for tick in range(first, NOW+1, 60):
            token = Candidate(MINT, "OFFLINE", 1., tick, pair=OTHER)
            window.update([token], [], set(), tick, first)
        env = {"ENABLE_TELEGRAM_BOT": "true", "TELEGRAM_CONSENT_CONFIRMED": "true"}
        self.enterContext(patch.object(social, "getenv", env.get))
        self.enterContext(patch.object(social, "time", SimpleNamespace(time=lambda: NOW)))
        self.enterContext(patch.object(tg_guest, "enabled", return_value=True))
        self.enterContext(patch.object(tg_guest, "sample", side_effect=lambda m, t: window.sample(m, t, first, NOW)))

        async def check(wanted):
            observed = await social.enrich_social(None, token, allow_search=False)
            vote = await tg_scanner(Context(observed, Plan(.62, .1), NOW, 8., 7., 0, False, False))
            self.assertEqual(vote["vote"], wanted)
            self.assertEqual(await social.guest_can_contribute(MINT, NOW), wanted == "YES")

        def submit(i, age):
            envelope = update(share(f"synthetic observation {i}"), uid=UID+i, mid=i+1,
                              date=NOW-age, **TOPIC)
            window.ingest(envelope, BOT.lower(), first, NOW, {})

        for i in range(5):
            submit(i, 590-50*i)
        for i in range(5, 15):
            submit(i, 292-19*(i-5))
        await check("NO")  # Newest post 121 seconds old, despite sufficient authors.
        window.ingest(update(FORGET, uid=UID+14, mid=90, **TOPIC), BOT.lower(), first, NOW, {})
        submit(15, 120)
        await check("YES")
        window.ingest(update(FORGET, uid=UID+5, mid=91, **TOPIC), BOT.lower(), first, NOW, {})
        await check("NO")  # Latest post still fresh, but only nine current authors.


class ParticipationGuide(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.row = dict(source="live", roster="flip12-v1", cycle=81, at=NOW-10,
                        tg_source="Direct opt-ins", mint=MINT, symbol="untrusted",
                        sender="hidden", wallet="private id", bot="@OtherBot",
                        tg_window=dict(seconds=600, previous=0, current=0))
        self.status = dict(mode="live", paper=False, phase="watching", at=NOW-5,
                           cycle=81, scans=[self.row, self.row, self.row | {"mint": OTHER}])

    def test_prefixes_never_include_ready_to_send_consent(self):
        guide = setup._recent_mints(self.status, NOW, bot="@"+BOT)
        lines = [line for line in guide.splitlines() if line.startswith("/pipshare")]
        self.assertEqual(lines, [f"/pipshare@{BOT} <consent> {s} <comment>" for s in (MINT, OTHER)])
        for secret in (CONSENT, "hidden", "private id", "untrusted", "@OtherBot", "https://", "t.me/"):
            self.assertNotIn(secret, guide)
        for line in lines:
            for template in (line, line.replace("<consent>", CONSENT)):
                records = {}
                tg_direct.ingest_direct(records, update(template), {MINT, OTHER},
                                       BOT.lower(), NOW-700, NOW)
                self.assertFalse(records)

    def test_bot_and_direct_window_fail_closed(self):
        for bot in (123, None, "@Two", "@goodbot\n", "botname", "@example.com", "@"+"b"*33):
            self.assertFalse(setup._recent_mints(self.status, NOW, bot=bot))
        for row in (self.row | {"mint": MINT+"\n"}, self.row | {"at": NOW-61},
                    self.row | {"tg_source": "Verified group"},
                    self.row | {"tg_window": dict(seconds=300, previous=4, current=2)},
                    self.row | {"tg_window": self.row["tg_window"] | {"author": "private"}}):
            self.assertFalse(setup._recent_mints(self.status | {"scans": [row]}, NOW, bot="@"+BOT))

    async def test_console_uses_only_the_checked_bot_and_keeps_the_guide_local(self):
        from tests.test_tg_direct_setup import DIRECT, TOKEN

        def templates(name):
            return setup._recent_mints(self.status, NOW, bot=name)

        with (patch.object(setup.access, "_read", return_value=DIRECT),
              patch.object(tg_stream, "_transport", return_value=AsyncMock()),
              patch.object(tg_stream, "_api", side_effect=AssertionError("no network")),
              patch.object(setup, "_identity", return_value=BOT),
              patch.object(setup, "_dedicated", return_value=True),
              patch.object(setup, "_same", return_value=True) as unchanged,
              patch.object(setup, "_mint_guide", side_effect=templates) as builder):
            text = await setup.instructions()
            builder.assert_called_once_with("@"+BOT)
            self.assertIn(f"/pipshare@{BOT} <consent> {MINT} <comment>", text)
            self.assertLess(text.index("real money"), text.index(MINT))
            self.assertIn(FORGET, text)
            self.assertNotIn(TOKEN, text)
            unchanged.return_value = False
            self.assertEqual(await setup.instructions(), setup.NO_GUIDE)
            builder.assert_called_once()


@unittest.skipUnless(ui.NODE, "Node.js is needed for offline dashboard checks")
class ParticipationPanels(unittest.TestCase):
    run_js = ui.QuorumUITests.run_js

    def test_account_shortfall_and_freshness_never_make_a_vote(self):
        self.run_js(r"""
        const details=(previous,current,seconds=600,tg_status='')=>participationDetails({
          tg_source:'Direct opt-ins',tg_window:{previous,current,seconds},tg_status
        }).flat().join(' ');
        assert.match(details(0,0),/Earlier period needs at least 3 accounts/);
        assert.match(details(0,0),/Latest period needs at least 10 independent authors/);
        assert.match(details(9,10),/at least 12 independent authors for 25% growth/);
        assert.doesNotMatch(details(8,10),/Account shortfall|approved|YES/);
        assert.doesNotMatch(details(0,0,599),/Account shortfall/);
        assert.match(details(4,15,600,'no fresh original opt-ins'),/last 120 seconds/);
        assert.match(details(4,15,600,'needs two active 5m windows'),/5 original posts/);
        assert.doesNotMatch(details(4,15,600,'@untrusted'),/untrusted/);
        assert.equal(participationDetails({tg_source:'Direct opt-ins',
          tg_window:{previous:5,current:1,seconds:600,private:'leak'}}).length,0);
        """)

    def test_guide_stays_local_and_counts_stay_separate(self):
        self.run_js(r"""
        const sources={'Telegram direct':'2 tracked · 10 accepted in 10 min'};
        const row={...sample([],[tgRole]),tg_status:'No direct opt-ins for this mint',
          tg_source:'Direct opt-ins',tg_window:{seconds:600,previous:0,current:0}};
        statusData={sources,scans:[row],portfolio:{risk_mode:'fixed'},limits:fixed,paper:false};
        const before=JSON.stringify(statusData);
        openSource('tg');
        const html=nodes.modalBody.innerHTML;
        assert.match(html,/TG Scanner voted NO/);
        assert.match(html,/120 seconds/);
        assert.match(html,/Account shortfall/);
        assert.match(html,/private command format/);
        assert.match(html,/how to withdraw consent/);
        assert.match(html,/choose <strong>9<\/strong>/);
        assert.doesNotMatch(html,/TG Scanner voted YES|\/pipshare|t\.me\/|I consent/);
        assert.equal(JSON.stringify(statusData),before);
        """)
