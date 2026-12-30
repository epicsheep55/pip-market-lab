"""Offline fixtures only. No access to bot queues or wallet sessions."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from solders.pubkey import Pubkey

from data import social, tg_guest_event, tg_stream

NOW = 1798050000
MINT = str(Pubkey.from_bytes(bytes([37]) * 32))
OTHER = str(Pubkey.from_bytes(bytes([38]) * 32))
BOT = "TestOnlyBot"  # Fictional local fixture. No Telegram lookup.
GROUP = -1001234567890
HANDLE = "public_group"
TARGET = "@" + BOT
PHRASE = "PIPSHARE I consent to live trading analysis"
COMMENT = "Slight increase after recent sales"
PERSON = 900_000_009  # Synthetic sender ID.
MEMBERS = {MINT: SimpleNamespace(chat_id=GROUP, handle=HANDLE,
                                 listing_id=GROUP, listing=HANDLE)}


def share(comment=COMMENT, mint=MINT, phrase=PHRASE):
    return f"{TARGET} {phrase} {mint} {comment}"


def update(uid=PERSON, mid=12, text=None, **extra):
    message = {
        "guest_query_id": "temporary-query",
        "message_id": mid, "date": NOW - 1,
        "chat": {"id": GROUP, "type": "supergroup", "username": HANDLE.upper()},
        "from": {"id": uid, "is_bot": False, "first_name": "discard_this"},
        "text": share() if text is None else text,
        "entities": [{"type": "mention", "offset": 0, "length": len(TARGET)}],
        **extra,
    }
    return {"update_id": mid + 33 if type(mid) is int else 33, "guest_message": message}


class TestGuestEvents(unittest.TestCase):
    def setUp(self):
        self.events = {}

    def apply(self, obj, allowed=MEMBERS, bot=BOT.lower(), first=NOW-700, end=NOW):
        result = tg_guest_event.ingest(self.events, obj, allowed, bot, first, end)
        self.assertIsNone(result)

    def test_minimal_keyed_record_only(self):
        self.apply(update())
        key = tg_stream._tag("guest", f"{GROUP}/12")
        expected = {
            "id": key, "posted_at": NOW - 1, "group_id": GROUP, "group_handle": HANDLE,
            "forwarded": False, "mint": MINT, "sender_id": tg_stream._tag("author", str(PERSON)),
            "phrase_id": tg_stream.phrase_id(social.normalize_words(COMMENT, MINT)),
        }
        self.assertEqual(self.events, {key: expected})
        for field in (TARGET, COMMENT, "discard_this", str(PERSON), "temporary-query"):
            self.assertNotIn(field, repr(self.events))
        self.apply(update(text=share("Conflicting new wording")))
        self.apply(update(uid=PERSON+23))
        self.assertEqual(self.events, {key: expected})

    def test_emoji_mint_entities_and_case_insensitive_command(self):
        for kind in ("bot_command", "cashtag", "hashtag", "code"):
            for comment in ("Liquidity rising 🚀", "Pools contracting 👩‍💻", "עלייה בכמות"):
                with self.subTest(kind=kind, comment=comment):
                    self.events.clear()
                    text = share(comment, phrase=PHRASE.swapcase()).replace(TARGET, TARGET.lower())
                    obj = update(text=text)
                    obj["guest_message"]["entities"].append(dict(
                        type=kind, offset=text.index(MINT), length=len(MINT)))
                    self.apply(obj)
                    self.assertEqual(len(self.events), 1)
        self.events.clear()
        text = share("🚀 Observed four buyers 🐳")
        item = update(text=text)
        index = len(text[:-1].encode("utf-16-le"))//2
        item["guest_message"]["entities"].append({"type": "custom_emoji", "offset": index,
                                                 "length": 2, "custom_emoji_id": "321"})
        self.apply(item)
        self.assertEqual(len(self.events), 1)
        self.events.clear()
        item["guest_message"]["entities"][1]["offset"] = index - 1
        self.apply(item)
        self.assertFalse(self.events)

    def test_wrong_chat_private_anonymous_or_unverified(self):
        for change in ({"type": "private"}, {"type": "group"}, {"type": "channel"}, {"id": 75},
                       {"id": False}, {"id": GROUP-1}, {"id": -(2**52)}, {"username": "private"},
                       {"username": None}, {"username": HANDLE+"/"}, {"username": "login"},
                       {"is_direct_messages": True}, {"is_scam": True}, {"is_fake": True},
                       {"has_protected_content": True}, {"has_protected_content": 0},
                       {"is_direct_messages": None}):
            obj = update()
            obj["guest_message"]["chat"].update(change)
            self.apply(obj)
            self.assertFalse(self.events, change)
        for sender in (None, [], {}, {"id": PERSON}, {"id": PERSON, "is_bot": True},
                       {"id": PERSON, "is_bot": 0}, {"id": False, "is_bot": False},
                       {"id": -1, "is_bot": False}, {"id": 2**52, "is_bot": False}):
            self.apply(update(**{"from": sender}))
            self.assertFalse(self.events)
        for ref in (None, {}, SimpleNamespace(chat_id=float(GROUP), handle=HANDLE),
                    SimpleNamespace(chat_id=GROUP, handle="othergroup")):
            self.apply(update(), allowed={MINT: ref})
            self.assertFalse(self.events)

    def test_edited_quoted_ads_and_non_original_text(self):
        for key in ("forward_origin", "forward_date", "forward_from_chat", "is_automatic_forward",
                    "forwarded", "via_bot", "sender_chat", "sender_business_bot",
                    "business_connection_id", "guest_bot_caller_user", "guest_bot_caller_chat",
                    "direct_messages_topic", "reply_to_message", "quote", "external_reply",
                    "reply_to_story", "sponsored", "sponsored_message", "paid_star_count",
                    "is_paid_post", "suggested_post_info", "edit_date", "is_from_offline",
                    "author_signature", "paid_media", "has_protected_content", "caption"):
            self.apply(update(**{key: True}))
            self.assertFalse(self.events, key)
        self.apply(update())
        self.apply(update(edit_date=NOW, uid=PERSON+1))
        self.assertEqual(len(self.events), 1)
        self.apply(update(edit_date=NOW, text="Changed to unrelated words"))
        self.assertFalse(self.events)

    def test_consent_must_be_explicit_correct_and_not_a_mention_elsewhere(self):
        for text in (f"{TARGET} PIPSHARE {MINT} {COMMENT}", "  "+share(), "hey "+share(),
                     share().replace(TARGET, "@OtherBot"),
                     share().replace(TARGET, TARGET+"Name"),
                     share().replace("consent", "decline"), share().replace("live ", ""),
                     share().replace("PIPSHARE", "PIPFORGET"),
                     share().replace("analysis", "analyſis"), share().replace(" ", "\n"),
                     share().replace("consent", "c\u200donsent"), share("\ud800broken text"),
                     share("too long" * 600)):
            self.apply(update(text=text))
            self.assertFalse(self.events)
        self.apply(update(), bot="anotherbot")
        self.assertFalse(self.events)

    def test_reject_malformed_entity_and_hidden_links(self):
        valid = update()["guest_message"]["entities"][0]
        for item in (None, "invalid", {}, [], [None], [valid, valid],
                     [dict(valid, type="bot_command")], [dict(valid, offset=False)],
                     [dict(valid, offset=1)], [dict(valid, length=True)],
                     [dict(valid, length=len(TARGET)-1)], [valid, None],
                     [valid, {"type": "text_link", "offset": share().index(COMMENT), "length": 7}],
                     [valid, {"type": "cashtag", "offset": share().index(MINT)+1,
                              "length": len(MINT)}]):
            self.apply(update(entities=item))
            self.assertFalse(self.events)

    def test_canonical_single_mint_and_meaningful_words_only(self):
        for mint in (OTHER, MINT.lower(), MINT + "x", "0" * 44, "Z" * 32, "z"*44, ""):
            self.apply(update(text=share(mint=mint)))
            if mint in ("Z" * 32, "z" * 44):
                self.apply(update(text=share(mint=mint)), allowed={mint: MEMBERS[MINT]})
            self.assertFalse(self.events)
        for comment in ("hi", "!!!", "🚀🚀 🚀", "12 123", "a b", "BUY buy", "moon 100",
                        "buy now " + OTHER, "same address " + MINT, "buy now @user",
                        "pay attention example.org", "link here https://example.org",
                        "buy now t.me/link", "links here https：//example.com",
                        "join private tg://resolve?domain=test", "go there b\u200dot.org"):
            self.apply(update(text=share(comment)))
            self.assertFalse(self.events, comment)

    def test_bad_update_types_and_window_boundaries(self):
        for obj in (None, [], False, {}, {"message": update()["guest_message"]},
                    {"guest_message": None}, {**update(), "message": {}},
                    {**update(), "update_id": True}, {**update(), "update_id": -1}):
            self.apply(obj)
            self.assertFalse(self.events)
        for change in ({"guest_query_id": ""}, {"guest_query_id": " "}, {"guest_query_id": None},
                       {"guest_query_id": 6}, {"message_id": 0}, {"message_id": True}, {"date": True},
                       {"date": NOW - 601}, {"date": NOW + 1}, {"date": float(NOW)}):
            self.apply(update(**change))
            self.assertFalse(self.events, change)
        self.apply(update(date=NOW - 6), first=NOW - 5)
        self.assertFalse(self.events)
        self.apply(update(date=NOW), first=NOW)
        self.apply(update(mid=13, date=NOW - 600))
        self.assertEqual(len(self.events), 2)

    def test_forget_requires_sender_and_bot_but_not_current_mint_or_reply_context(self):
        self.apply(update())
        self.apply(update(mid=13))
        self.apply(update(mid=14, uid=PERSON+1))
        self.assertEqual(len(self.events), 3)
        text = f"{TARGET} PIPFORGET"
        for change in (dict(text=text, forward_origin={}), dict(text=text, via_bot={}),
                       dict(text=text, uid=PERSON+2), dict(text=text, sender_chat={}),
                       dict(text=text, is_automatic_forward=True), dict(text=text + " extra"),
                       dict(text=text.replace(TARGET, "@OtherNameBot")), dict(text=text, edit_date=NOW)):
            self.apply(update(mid=20, **change), allowed={})
            self.assertEqual(len(self.events), 3)
        self.apply(update(mid=21, text=text.lower(), quote={"text": "ignore"},
                          reply_to_message={"message_id": 1}), allowed={})
        self.assertEqual(len(self.events), 1)
        self.assertEqual(next(iter(self.events.values()))["sender_id"],
                         tg_stream._tag("author", str(PERSON+1)))

    def test_two_windows_use_existing_independent_author_and_copy_checks(self):
        observations = ("Depth is down", "Reserve levels have fallen", "Pool opened recently",
                        "Activity slowed overnight", "Wallets appear concentrated",
                        "Transfers are increasing", "There are new participants",
                        "Supply appears stable", "Many small sales", "Buyers have returned",
                        "Transaction costs increased", "More swaps appeared",
                        "Trading is uneven", "Unclear exit liquidity", "Selling pressure persists")
        for i, comment in enumerate(observations):
            self.apply(update(uid=PERSON + i, mid=i+1, date=NOW-(400 if i < 5 else 10),
                              text=share(comment)))
        self.assertEqual(len(self.events), 15)
        with patch.object(social, "time", SimpleNamespace(time=lambda: NOW)):
            posts = social._posts("Telegram", list(self.events.values()), MINT, NOW, "bot")
            sample = social._Sample(NOW, tuple(posts))
            fields = social._source_fields("tg", sample)
            self.assertEqual((fields["tg_status"], fields["tg_independent"], fields["tg_velocity_pct"]),
                             ("activity observed", 10, 100.0))
            xpost = social._Post("X", "testevent", "testauthor", NOW - 14,
                                 tg_stream.phrase_id(social.normalize_words(observations[-1], MINT)))
            _, unique, counts = social._compare(social._Sample(NOW, (xpost,)), sample)
            self.assertEqual(counts["tg_x_copies"], 1)
            self.assertEqual(social._source_fields("tg", unique)["tg_independent"], 9)
            self.apply(update(mid=16, uid=PERSON+15, date=NOW - 2,
                              text=share(observations[-1].upper()+"!!!")))
            posts = social._posts("Telegram", list(self.events.values()), MINT, NOW, "bot")
            sample = social._Sample(NOW, tuple(posts))
            self.assertEqual(social._source_fields("tg", sample)["tg_independent"], 9)
