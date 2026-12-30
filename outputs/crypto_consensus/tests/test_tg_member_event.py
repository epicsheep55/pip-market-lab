"""Synthetic public command fixtures. Nothing connects to Telegram or a wallet."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from data import social, tg_guest_event as parser, tg_stream
from data.tg_groups import GroupRef
from tests import test_tg_guest_event as guest


NOW, BOT, MINT, OTHER = guest.NOW, guest.BOT, guest.MINT, guest.OTHER
GROUP, HANDLE, PERSON = guest.GROUP, guest.HANDLE, guest.PERSON
MEMBERS = {MINT: GroupRef(GROUP, HANDLE, GROUP - 9, "public_channel")}
TARGET = "/pipshare@" + BOT
FORGET = "/pipforget@" + BOT
CONSENT = "I consent to live trading analysis"


def share(comment=guest.COMMENT, mint=MINT):
    return f"{TARGET} {CONSENT} {mint} {comment}"


def update(text=None, *, uid=PERSON, mid=12, edited=False, **extra):
    text = share() if text is None else text
    length = len(text.partition(" ")[0]) if isinstance(text, str) else 0
    msg = {
        "message_id": mid, "date": NOW - 1, "text": text,
        "chat": {"id": GROUP, "type": "supergroup", "username": HANDLE.upper()},
        "from": {"id": uid, "is_bot": False, "first_name": "not-for-storage"},
        "entities": [{"type": "bot_command", "offset": 0, "length": length}],
        **extra,
    }
    return {"update_id": 100, "edited_message" if edited else "message": msg}


class MemberEvents(unittest.TestCase):
    def setUp(self):
        self.events = {}

    def apply(self, obj, allowed=MEMBERS, username=BOT.lower(), first=NOW-700):
        self.assertIsNone(parser.ingest_member(self.events, obj, allowed, username, first, NOW))

    def test_contribution_is_keyed_and_non_replayable(self):
        self.apply(update())
        key = tg_stream._tag("member", f"{GROUP}/12")
        expected = {
            "id": key, "posted_at": NOW-1, "group_id": GROUP, "group_handle": HANDLE,
            "forwarded": False, "mint": MINT, "sender_id": tg_stream._tag("author", str(PERSON)),
            "phrase_id": tg_stream.phrase_id(social.normalize_words(guest.COMMENT, MINT)),
        }
        self.assertEqual(self.events, {key: expected})
        self.apply(update(share("new words"), uid=PERSON + 1))
        self.assertEqual(self.events, {key: expected})
        for word in (BOT, guest.COMMENT, str(PERSON), "not-for-storage", CONSENT):
            self.assertNotIn(word, repr(self.events))

    def test_private_chats_and_non_enrolled_groups_never_parse_text(self):
        with patch.object(parser, "_addressed", side_effect=AssertionError("unexpected text read")):
            for change in ({"type": "private"}, {"type": "channel"}, {"type": "group"},
                           {"id": GROUP - 9}, {"id": 1}, {"id": False}, {"id": -(2**52)},
                           {"username": "othergroup"}, {"username": HANDLE + "/"},
                           {"username": None}, {"is_direct_messages": True}, {"is_fake": True},
                           {"is_scam": True}, {"has_protected_content": True}):
                obj = update()
                obj["message"]["chat"].update(change)
                self.apply(obj)
            for allowed in ({}, None, [], {MINT: None}, {MINT: GroupRef(
                    float(GROUP), HANDLE, GROUP, HANDLE)}):
                self.apply(update(), allowed=allowed)
        self.assertFalse(self.events)

    def test_wrong_or_multiple_update_kinds_and_malformed_ids(self):
        row = update()
        for obj in (None, 2, [], {}, {"message": row["message"]}, {"update_id": 5},
                    guest.update(), {**row, "edited_message": row["message"]},
                    {**row, "guest_message": {}}, {**row, "my_chat_member": {}},
                    {**row, "update_id": -1}, {**row, "update_id": True},
                    {**row, "update_id": 2**63}, {**row, "message": None}):
            self.apply(obj)
            self.assertFalse(self.events)
        for mid in (True, 0, -1, 2**63, 2.5, "53"):
            self.apply(update(mid=mid))
        for sender in ({}, None, [], {"id": PERSON}, {"id": PERSON, "is_bot": True},
                       {"id": PERSON, "is_bot": 0}, {"id": True, "is_bot": False},
                       {"id": PERSON, "is_bot": False, "is_fake": True},
                       {"id": 2**52, "is_bot": False}):
            self.apply(update(**{"from": sender}))
        self.assertFalse(self.events)

    def test_explicit_consent_and_target_are_mandatory(self):
        for text in (FORGET, "", " " + share(), "hey " + share(), guest.share(),
                     share().replace(TARGET, "/pipshare"), share().replace(TARGET, FORGET),
                     share().replace(BOT, "DifferentBot"), share().replace(BOT, BOT+"More"),
                     share().replace(CONSENT+" ", ""), share().replace("consent", "decline"),
                     share().replace("analysis", "analyſis"), share().replace("I ", "I\n"),
                     share().replace("consent", "con\u200dsent"), share("\ud800broken text"),
                     share("too long " * 500), 55, [], {}):
            self.apply(update(text))
            self.assertFalse(self.events)
        self.apply(update(), username="otherbot")
        self.assertFalse(self.events)

    def test_entity_spoofing_or_hidden_links_do_not_count(self):
        valid = update()["message"]["entities"][0]
        code = dict(type="code", offset=share().index(MINT), length=len(MINT))
        for tags in (None, [], [None], [[]], [valid, valid], [dict(valid, offset=1)],
                     [dict(valid, offset=False)], [dict(valid, length=True)],
                     [dict(valid, length=len(TARGET)-1)], [dict(valid, type="mention")],
                     [dict(valid, url="hidden")], [valid, dict(code, type="text_link")],
                     [valid, dict(code, offset=1)], [valid, code, code], [valid, None],
                     [valid, dict(code, type="custom_emoji")]):
            self.apply(update(entities=tags))
            self.assertFalse(self.events)

    def test_unicode_and_utf16_offsets(self):
        text = share("🚀 עלייה בכמות 🐳").replace(TARGET, TARGET.lower())
        obj = update(text, is_topic_message=True, message_thread_id=10)
        index = len(text[:-1].encode("utf-16-le")) // 2
        tags = obj["message"]["entities"]
        tags.append(dict(type="code", offset=text.index(MINT), length=len(MINT)))
        tags.append(dict(type="custom_emoji", offset=index, length=2, custom_emoji_id="32"))
        self.apply(obj)
        self.assertEqual(len(self.events), 1)
        self.events.clear()
        for invalid in (True, [], "", "two words"):
            tags[-1]["custom_emoji_id"] = invalid
            self.apply(obj)
            self.assertFalse(self.events)
        tags[-1]["custom_emoji_id"] = "32"
        tags[-1]["offset"] -= 1
        self.apply(obj)
        self.assertFalse(self.events)

    def test_no_forwards_replies_ads_media_or_other_message_payloads(self):
        for key in ("guest_query_id", "guest_bot_caller_user", "sender_chat", "via_bot",
                    "sender_business_bot", "business_connection_id", "is_automatic_forward",
                    "forward_origin", "forward_from", "forward_date", "reply_to_message",
                    "quote", "reply_to_story", "external_reply", "reply_to_poll_option_id",
                    "is_from_offline", "author_signature", "paid_star_count", "is_paid_post",
                    "sponsored", "suggested_post_info", "caption", "location", "sticker",
                    "animation", "voice", "reply_markup", "poll", "video", "photo",
                    "has_protected_content", "edit_date", "edited", "pinned_message",
                    "new_chat_members", "direct_messages_topic", "message_thread_id"):
            self.apply(update(**{key: True}))
            self.assertFalse(self.events, key)

    def test_only_enrolled_mint_and_original_words(self):
        allowed = {**MEMBERS, OTHER: GroupRef(GROUP-1, "othergroup", GROUP-1, "othergroup")}
        self.apply(update(share(mint=OTHER)), allowed)
        for value in (MINT.lower(), MINT + "x", "0" * 44, "Z" * 32, "z"*44, ""):
            self.apply(update(share(mint=value)))
        for value in ("Z"*32, "z"*44):
            self.apply(update(share(mint=value)), {value: MEMBERS[MINT]})
        for comment in ("", "🙃", "buy buy", "hi 35", "🚀🚀", "a b", "go to example.org",
                        "go to https：//t.me/test", "see this @user", "check mint " + OTHER,
                        "same mint " + MINT, "see this tg://a", "look at examp\u200dle.org"):
            self.apply(update(share(comment)))
            self.assertFalse(self.events, comment)

    def test_enrollment_time_and_window_boundaries(self):
        for stamp in (True, 0, NOW-601, NOW+1, float(NOW)):
            self.apply(update(date=stamp))
        self.apply(update(date=NOW-7), first=NOW-5)
        self.assertFalse(self.events)
        self.apply(update(date=NOW-600))
        self.apply(update(mid=13, date=NOW), first=NOW)
        self.assertEqual(len(self.events), 2)

    def test_edits_only_remove_the_senders_own_original_message(self):
        self.apply(update(edited=True, edit_date=NOW))
        self.assertFalse(self.events)
        self.apply(update())
        self.apply(update(mid=13))
        self.apply(update(edited=True, uid=PERSON+1, edit_date=NOW))
        self.apply(update(edited=True, sender_chat={}, edit_date=NOW))
        self.apply(update(edited=True, guest_query_id="wrong kind", edit_date=NOW))
        self.apply(update(edited=True, quote={}, edit_date=NOW))
        self.assertEqual(len(self.events), 2)
        self.apply(update(FORGET, edited=True, edit_date=NOW))
        self.assertEqual(set(self.events), {tg_stream._tag("member", f"{GROUP}/13")})
        self.apply(update("no longer a command", mid=13, edited=True, edit_date=NOW, entities=[]))
        self.assertFalse(self.events)

    def test_only_standalone_addressed_forget_clears_matching_author(self):
        self.apply(update())
        self.apply(update(mid=13))
        self.apply(update(mid=14, uid=PERSON+1))
        for obj in (update(FORGET, forward_origin={}), update(FORGET, via_bot={}),
                    update(FORGET, reply_to_message={}), update(FORGET, uid=PERSON+3),
                    update(FORGET + " extra"), update("/pipforget"), update("/pipforget@OtherBot"),
                    update(FORGET, entities=[]), update(FORGET, mid=15, edited=True)):
            self.apply(obj)
            self.assertEqual(len(self.events), 3)
        self.apply(update(FORGET, mid=15), allowed={})
        self.assertEqual(len(self.events), 3)
        self.apply(update(FORGET.lower(), mid=16, date=NOW + 1))
        self.assertEqual(len(self.events), 1)
        self.assertEqual(next(iter(self.events.values()))["sender_id"],
                         tg_stream._tag("author", str(PERSON+1)))

    def test_copied_comments_match_x_and_never_add_independent_accounts(self):
        self.apply(update())
        self.apply(update(share(guest.COMMENT.upper()+"!!"), mid=13, uid=PERSON+1))
        rows = list(self.events.values())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["phrase_id"], rows[1]["phrase_id"])
        with patch.object(social, "time", SimpleNamespace(time=lambda: NOW)):
            tg = social._Sample(NOW, tuple(social._posts("Telegram", rows, MINT, NOW, "bot")))
            x = social._Sample(NOW, (social._Post("X", "event", "author", NOW-2, rows[0]["phrase_id"]),))
            _, filtered, info = social._compare(x, tg)
            self.assertFalse(filtered.posts)
            self.assertEqual(info["tg_x_copies"], 2)
