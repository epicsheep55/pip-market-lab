"""Voluntary, addressed submissions to a dedicated Telegram bot in private.

The poller owns the bot identity, update ordering, continuity, expiry and
the allow-list of mints from fresh market data. Use a dedicated, in-memory
event dictionary. These are direct submissions from Telegram accounts.
They establish neither public group activity nor one human per account.
"""
from __future__ import annotations

from solders.pubkey import Pubkey

from data import tg_stream as tg
from data.tg_guest_event import _SHARE, _addressed, _forget, _phrase, _within_window


_TOPIC = frozenset({"is_topic_message", "message_thread_id"})
_MESSAGE = frozenset({"message_id", "date", "chat", "from", "text", "entities",
                      "has_protected_content"}) | _TOPIC
_CHAT_FLAGS = frozenset({"is_direct_messages", "is_forum", "has_protected_content",
                         "is_fake", "is_scam"})
_USER_FLAGS = frozenset({"is_fake", "is_scam", "is_deleted"})
_PROFILE = frozenset({"id", "first_name", "last_name", "username"})
_CHAT = _PROFILE | _CHAT_FLAGS | {"type"}
_USER = _PROFILE | _USER_FLAGS | {"is_bot", "language_code", "is_premium",
                                  "added_to_attachment_menu"}


def ingest_direct(events: dict, update: dict, allowed: set[str], username: str,
                  first: int, end: int, *, revoke_also: dict | None = None,
                  coverage_end: int | None = None,
                  withdrawals: tg.Withdrawals | None = None) -> None:
    """Accept one original /pipshare@Bot or revoke previously submitted data.

    Only the submitting account can retract its own records. An edit erases
    a single submission. A standalone /pipforget@Bot clears all its direct
    submissions and any in the optional member store, even for delisted mints.
    """
    if (not isinstance(events, dict) or not isinstance(update, dict)
            or type(update.get("update_id")) is not int or not 0 <= update["update_id"] < 2**63):
        return
    editing = "edited_message" in update
    field = "edited_message" if editing else "message"
    if set(update) != {"update_id", field} or not isinstance(msg := update[field], dict):
        return
    chat, sender = msg.get("chat"), msg.get("from")
    if (not isinstance(chat, dict) or chat.get("type") != "private"
            or not isinstance(sender, dict) or sender.get("is_bot") is not False
            or chat.get("is_direct_messages", False) is not False):
        return
    uid, mid, stamp = sender.get("id"), msg.get("message_id"), msg.get("date")
    if (type(uid) is not int or not 0 < uid < 2**52
            or type(chat.get("id")) is not int or chat["id"] != uid
            or type(mid) is not int or not 0 < mid < 2**63
            or type(stamp) is not int or stamp <= 0):
        return
    if editing:
        # Never inspect replacement text. Even an edit that no longer looks
        # like a command must invalidate the source's earlier consent.
        event = tg._tag("direct", f"{uid}/{mid}")
        if events.get(event, {}).get("sender_id") == tg._tag("author", str(uid)):
            tg.retract_event(events, event, end, withdrawals)
        return

    # Reject other contexts and non-command traffic before reading any text.
    # https://core.telegram.org/bots/api#message allows topics inside a bot's
    # private chat. Require both markers on the same authenticated private
    # message. Channel DMs, quoted messages and forwards remain ineligible.
    # An account is still counted once across topics. Never retain the topic.
    if not _TOPIC.isdisjoint(msg):
        thread = msg.get("message_thread_id")
        if (msg.get("is_topic_message") is not True
                or type(thread) is not int or not 0 < thread < 2**31):
            return
    tags = msg.get("entities")
    if (set(msg) - _MESSAGE or set(chat) - _CHAT or set(sender) - _USER
            or msg.get("has_protected_content", False) is not False
            or any(chat.get(k, False) is not False for k in _CHAT_FLAGS)
            or any(sender.get(k, False) is not False for k in _USER_FLAGS)
            or not isinstance(tags, list) or not tags or not isinstance(tags[0], dict)
            or tags[0].get("type") != "bot_command" or tags[0].get("offset") != 0):
        return
    command = _addressed(msg, username, member=True)
    if command is None:
        return
    if command == "PIPFORGET":
        _forget(uid, events, revoke_also, withdrawals, stamp, end)
        return
    if (not _within_window(stamp, first, end, coverage_end)
            or not isinstance(allowed, (set, frozenset))):
        return
    match = _SHARE.fullmatch(command)
    if not match:
        return
    mint, comment = match.groups()
    if mint not in allowed or mint == "1" * 32:
        return
    try:
        if str(Pubkey.from_string(mint)) != mint:
            return
    except ValueError:
        return
    event = tg._tag("direct", f"{uid}/{mid}")
    author = tg._tag("author", str(uid))
    if (event in events or (withdrawals is not None and withdrawals.blocks(author, stamp, event))
            or not (phrase := _phrase(comment, mint))):
        return
    events[event] = {
        "mint": mint, "posted_at": stamp, "sender_id": author,
        "id": event, "phrase_id": phrase, "forwarded": False,
    }
