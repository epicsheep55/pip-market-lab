"""Synthetic Telegram direct events. No polling, account access or order flow."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from solders.pubkey import Pubkey

from data import social, tg_direct, tg_guest_event, tg_stream

NOW = 1798050000
BOT = "TestOnlyBot"  # Fictional local fixture. No Telegram lookup.
UID = 900_000_000_009  # Synthetic sender ID.
MINT = str(Pubkey.from_bytes(bytes([63]) * 32))
OTHER = str(Pubkey.from_bytes(bytes([64]) * 32))
TARGET = "/pipshare@" + BOT
CONSENT = "I consent to live trading analysis"
COMMENT = "Rising volume after the early peak"
FORGET = "/pipforget@" + BOT


def share(comment=COMMENT, mint=MINT):
    return f"{TARGET} {CONSENT} {mint} {comment}"


def update(text=None, *, uid=UID, mid=98, edit=False, **fields):
    text = share() if text is None else text
    command = text.partition(" ")[0] if isinstance(text, str) else ""
    msg = {
        "message_id": mid, "date": NOW - 1, "text": text,
        "from": {"id": uid, "is_bot": False, "first_name": "discard name",
                 "username": "discard_handle", "language_code": "he", "is_premium": True},
        "chat": {"id": uid, "type": "private", "first_name": "discard name"},
        "entities": [{"type": "bot_command", "offset": 0, "length": len(command)}],
        **fields,
    }
    return {"update_id": 12, "edited_message" if edit else "message": msg}


class DirectEvents(unittest.TestCase):
    def setUp(self):
        self.events = {}

    def apply(self, envelope, allowed=frozenset({MINT}), *, first=NOW-700,
              end=NOW, username=BOT.lower()):
        self.assertIsNone(tg_direct.ingest_direct(
            self.events, envelope, allowed, username, first, end))

    def test_six_fields_no_text_or_personal_data(self):
        self.apply(update(), {MINT})
        key = tg_stream._tag("direct", f"{UID}/98")
        expected = {
            "mint": MINT, "posted_at": NOW-1, "id": key, "forwarded": False,
            "sender_id": tg_stream._tag("author", str(UID)),
            "phrase_id": tg_stream.phrase_id(social.normalize_words(COMMENT, MINT)),
        }
        self.assertEqual(self.events, {key: expected})
        self.apply(update(share("completely different wording"), date=NOW))
        self.assertEqual(self.events, {key: expected})
        for value in (str(UID), BOT, CONSENT, COMMENT, "discard name", "discard_handle"):
            self.assertNotIn(value, repr(self.events))
        self.assertNotEqual(key, tg_stream._tag("member", f"{UID}/98"))
        self.apply(update(uid=UID+1))
        self.assertEqual(len(self.events), 2)

    def test_malformed_or_multiple_updates_and_id_types(self):
        valid = update()
        for obj in (None, 5, [], {}, {"message": valid["message"]}, {"update_id": 1},
                    {**valid, "edited_message": valid["message"]},
                    {**valid, "channel_post": {}}, {**valid, "guest_message": {}},
                    {**valid, "update_id": -1}, {**valid, "update_id": 2**63},
                    {**valid, "update_id": True}, {**valid, "message": 5},
                    update(chat=None), update(**{"from": None})):
            self.apply(obj)
        for bad in (True, 0, -1, 3.0, "4", None, 2**63):
            self.apply(update(mid=bad))
            self.apply(update(uid=bad))
        self.apply(update(uid=2**52))
        self.assertFalse(self.events)

    def test_ignore_unrelated_messages_before_parsing_text(self):
        with patch.object(tg_direct, "_addressed", side_effect=AssertionError("text read")):
            for change in ({"id": UID+1}, {"id": float(UID)}, {"type": "group"},
                           {"type": "supergroup"}, {"type": "channel"},
                           {"is_direct_messages": True}, {"is_forum": True},
                           {"type": None}, {"has_protected_content": True}, {"is_scam": True},
                           {"is_fake": True}, {"direct_messages_topic": {}}):
                envelope = update()
                envelope["message"]["chat"].update(change)
                self.apply(envelope)
            for change in ({"is_bot": True}, {"is_bot": 0}, {"is_deleted": True},
                           {"is_fake": True}, {"is_scam": True}, {"id": UID+1},
                           {"sender_chat": {}}, {"id": False}):
                envelope = update()
                envelope["message"]["from"].update(change)
                self.apply(envelope)
            for obj in (update(entities=[]), update(entities=None),
                        update(entities=[{"type": "mention", "offset": 0}]),
                        update(entities=[{"type": "bot_command", "offset": 1}])):
                self.apply(obj)
            for field in ("caption", "photo", "paid_star_count", "is_paid_post", "sender_chat",
                          "is_from_offline", "sender_business_bot", "business_connection_id",
                          "via_bot", "reply_to_message", "external_reply", "reply_markup",
                          "quote", "forward_origin", "forward_from", "forward_date",
                          "is_automatic_forward", "guest_query_id", "guest_bot_caller_user",
                          "direct_messages_topic", "suggested_post_info", "is_topic_message",
                          "message_thread_id", "edit_date", "edited", "has_protected_content",
                          "media_group_id", "document", "story", "voice", "unknown_new_kind"):
                self.apply(update(**{field: True}))
        self.assertFalse(self.events)

    def test_explicit_consent_target_and_original_comment(self):
        for text in ("", {}, [], 9, " " + share(), share().replace(TARGET, "/pipshare"),
                     share().replace(TARGET, "/pipshare@AnotherBot"),
                     share().replace(CONSENT+" ", ""), share().replace("consent", "disagree"),
                     share().replace("consent", "con\u200dsent"),
                     share().replace("analysis", "analyſis"), share().replace("I ", "I\n"),
                     share(""), share("go go"), share("🚀 🌕"), share("one 3"),
                     share("a b"), share("two words " + OTHER), share("two words " + MINT),
                     share("visit https：//example.com"), share("ask @fake"),
                     share("\ud800invalid text"), share("too long " * 600)):
            self.apply(update(text))
        self.apply(update(), username="notthisbot")
        self.assertFalse(self.events)

    def test_require_valid_visible_command_entities(self):
        tag = update()["message"]["entities"][0]
        code = {"type": "code", "offset": share().index(MINT), "length": len(MINT)}
        for tags in ([], [None], [[]], [tag, tag], [dict(tag, length=True)],
                     [dict(tag, offset=False)], [dict(tag, length=len(TARGET)-1)],
                     [dict(tag, url="hidden")], [tag, None], [tag, dict(code, offset=1)],
                     [tag, code, code], [tag, dict(code, type="text_link")],
                     [tag, dict(code, type="custom_emoji")]):
            self.apply(update(entities=tags))
        self.assertFalse(self.events)
        self.apply(update(share("בדיקה של נזילות 🐳"), entities=[tag, code]))
        self.assertEqual(len(self.events), 1)

    def test_only_current_exact_canonical_mints(self):
        for allow in (set(), {OTHER}, {MINT: True}, [MINT], MINT, None):
            self.apply(update(), allow)
        for mint in ("", OTHER, MINT.lower(), MINT+"a", "I"*44, "0"*32):
            self.apply(update(share(mint=mint)))
        for invalid in ("Z"*32, "z"*44, "1"*32):
            self.apply(update(share(mint=invalid)), {invalid})
        self.assertFalse(self.events)
        self.apply(update(share(mint=OTHER)), {MINT, OTHER})
        self.assertEqual(next(iter(self.events.values()))["mint"], OTHER)

    def test_collection_boundary_and_valid_timestamps(self):
        for stamp in (True, 0, -1, NOW-601, NOW+1, float(NOW), str(NOW)):
            self.apply(update(date=stamp))
        for first in (True, 0, -1, NOW, NOW+1, 3.4):
            self.apply(update(), first=first)
        self.apply(update(), end=float(NOW))
        self.assertFalse(self.events)
        self.apply(update(date=NOW-600))
        self.apply(update(mid=99, date=NOW), first=NOW)
        self.assertEqual(len(self.events), 2)

    def test_edit_revokes_only_matching_message_never_creates_or_replaces(self):
        self.apply(update(edit=True, edit_date=NOW))
        self.assertFalse(self.events)
        self.apply(update())
        self.apply(update(mid=99))
        self.apply(update(edit=True, uid=UID+1, edit_date=NOW))
        self.apply(update(edit=True, edit_date=NOW, chat={"id": UID+1, "type": "private"}))
        self.assertEqual(len(self.events), 2)
        with patch.object(tg_direct, "_addressed", side_effect=AssertionError("edit read")):
            self.apply(update(FORGET, edit=True, edit_date=NOW))
            self.assertEqual(set(self.events), {tg_stream._tag("direct", f"{UID}/99")})
            self.apply(update("removed", edit=True, mid=99, entities=[], edit_date=NOW), set())
        self.assertFalse(self.events)

    def test_withdrawal_is_author_bound_and_survives_window_and_allowlist_change(self):
        self.apply(update())
        self.apply(update(share(mint=OTHER), mid=99), {OTHER})
        self.apply(update(uid=UID+1))
        for bad in (update(FORGET, uid=UID+2), update("/pipforget"),
                    update("/pipforget@AnotherBot"), update(FORGET+" extra"),
                    update(FORGET, reply_to_message={}), update(FORGET, forward_origin={}),
                    update(FORGET, entities=[]), update(FORGET, via_bot={})):
            self.apply(bad)
            self.assertEqual(len(self.events), 3)
        self.apply(update(FORGET.lower(), date=NOW-1000, mid=100), set())
        self.assertEqual(set(self.events), {tg_stream._tag("direct", f"{UID+1}/98")})
        self.apply(update(FORGET, date=NOW+1, uid=UID+1, mid=101))
        self.assertFalse(self.events)

    def test_copy_detection_across_direct_and_x(self):
        self.apply(update())
        self.apply(update(share(COMMENT.upper()+"!!"), uid=UID+1))
        rows = list(self.events.values())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["phrase_id"], rows[1]["phrase_id"])
        with patch.object(social, "time", SimpleNamespace(time=lambda: NOW)):
            sample = social._Sample(NOW, tuple(social._posts("Telegram", rows, MINT, NOW, "bot")))
            self.assertEqual(social._source_fields("tg", sample)["tg_independent"], 0)
            x = social._Sample(NOW, (social._Post("X", "event", "author", NOW-2, rows[0]["phrase_id"]),))
            _, filtered, info = social._compare(x, sample)
            self.assertFalse(filtered.posts)
            self.assertEqual(info["tg_x_copies"], 2)


class CrossSourceWithdrawal(unittest.TestCase):
    def setUp(self):
        self.direct, self.member = {}, {}
        self.withdrawals = tg_stream.Withdrawals()
        self.group = {"id": -1_000_000_000_101, "type": "supergroup", "username": "token_group"}
        self.ref = SimpleNamespace(chat_id=self.group["id"], handle=self.group["username"])
        for uid in (UID, UID+1):
            self.submit_direct(update(uid=uid))
            self.submit_group(update(uid=uid, mid=uid))
        self.assertEqual((len(self.member), len(self.direct)), (2, 2))

    def submit_direct(self, envelope):
        tg_direct.ingest_direct(self.direct, envelope, {MINT}, BOT.lower(), NOW-700, NOW,
                                revoke_also=self.member, withdrawals=self.withdrawals)

    def submit_group(self, envelope, allowed=True):
        msg = envelope.get("message") or envelope["edited_message"]
        msg["chat"] = self.group
        tg_guest_event.ingest_member(self.member, envelope, {MINT: self.ref} if allowed else {},
                                     BOT.lower(), NOW-700, NOW, revoke_also=self.direct,
                                     withdrawals=self.withdrawals)

    def assert_other_only(self):
        for store in (self.direct, self.member):
            self.assertEqual([r["sender_id"] for r in store.values()],
                             [tg_stream._tag("author", str(UID+1))])

    def test_private_withdrawal_also_clears_public_submissions(self):
        self.submit_direct(update(FORGET, mid=891))
        self.assert_other_only()

    def test_verified_group_withdrawal_also_clears_direct_submissions(self):
        self.submit_group(update(FORGET, mid=892))
        self.submit_direct(update(mid=893, date=NOW-2) | {"update_id": 13})
        self.submit_direct(update(mid=894, date=NOW-1) | {"update_id": 14})
        self.assert_other_only()
        self.assertEqual(self.withdrawals.cutoffs, {tg_stream._tag("author", str(UID)): NOW-1})
        self.submit_direct(update(mid=895, date=NOW) | {"update_id": 15})
        self.assertEqual((len(self.member), len(self.direct)), (1, 2))

    def test_unverified_withdrawals_never_cross_sources(self):
        self.submit_group(update(FORGET, mid=893), allowed=False)
        for bad in (update(FORGET, mid=893, quote={}), update("/pipforget@WrongBot", mid=894),
                    update(FORGET, mid=895, forward_origin={}), update(FORGET, mid=896, edit=True)):
            self.submit_direct(bad)
            self.submit_group(bad)
        self.assertEqual((len(self.member), len(self.direct)), (2, 2))
        self.assertFalse(self.withdrawals.cutoffs)

    def test_edit_is_source_local_and_fresh_withdrawal_still_works(self):
        self.submit_group(update(FORGET, mid=UID, edit=True, edit_date=NOW))
        self.assertEqual((len(self.member), len(self.direct)), (1, 2))
        self.submit_direct(update(FORGET, uid=UID+1, edit=True, edit_date=NOW))
        self.assertEqual((len(self.member), len(self.direct)), (1, 1))
        self.submit_group(update(FORGET, mid=897))
        self.assertFalse(self.direct)
        self.submit_direct(update(FORGET, uid=UID+1, mid=898))
        self.assertFalse(self.member)

    def test_replaying_an_edited_message_cannot_restore_it_or_block_a_new_message(self):
        self.submit_direct(update(edit=True, edit_date=NOW))
        self.submit_group(update(mid=UID, edit=True, edit_date=NOW))
        self.submit_direct(update() | {"update_id": 13})
        self.submit_group(update(mid=UID) | {"update_id": 14})
        self.assert_other_only()
        self.submit_direct(update(mid=954))
        self.submit_group(update(mid=955))
        self.assertEqual((len(self.direct), len(self.member)), (2, 2))
