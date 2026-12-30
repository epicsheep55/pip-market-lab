"""Accept deliberate guest or member contributions in verified public token groups.

No outbound operations or persistent state. Only the submitting account can
withdraw its contributions. The poller verifies group bindings, bot identity
and update continuity before the resulting sample may reach the voters.
"""
from __future__ import annotations

import re
import unicodedata

from solders.pubkey import Pubkey

from data import tg_stream as tg
from data.social import normalize_words
from data.tg_public import _handle

_NAME = re.compile(r"[a-z0-9_]{5,32}")
_SHARE = re.compile(r"(?ai:PIPSHARE I consent to live trading analysis) "
                    r"([1-9A-HJ-NP-Za-km-z]{32,44}) (.+)")
# Exclude account promotions and addresses even if Telegram supplied no entity.
_UNRELATED = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,}|@|://|(?i:\b(?:www\.|tg:|mailto:))"
                        r"|[\w-]\.[^\W\d_]{2,}")
_DISALLOWED = frozenset({
    "sender_chat", "sender_business_bot", "business_connection_id", "via_bot",
    "guest_bot_caller_user", "guest_bot_caller_chat", "direct_messages_topic",
    "forwarded", "forwarded_from", "forwarded_from_id", "is_automatic_forward",
    "is_from_offline", "author_signature",
    "paid_star_count", "paid_media", "is_paid_post", "suggested_post_info",
    "sponsored", "is_sponsored", "sponsored_message", "is_sponsored_message",
    "caption", "caption_entities",
    "reply_markup", "poll", "photo", "video", "audio", "document", "animation",
})
_QUOTED = frozenset({"quote", "external_reply", "reply_to_message", "reply_to_story",
                     "reply_to_checklist_task_id", "reply_to_poll_option_id"})
_PLAIN_MESSAGE = frozenset({
    "message_id", "date", "chat", "from", "text", "entities", "has_protected_content",
    "is_topic_message", "message_thread_id", "sender_boost_count", "sender_tag",
})


def _addressed(message: dict, username: str, *, member: bool = False) -> str | None:
    text, entities = message.get("text"), message.get("entities")
    if (not isinstance(text, str) or len(text) > 4096
            or not text.replace("\u200d", "").isprintable()
            or not isinstance(username, str) or not _NAME.fullmatch(username)
            or not isinstance(entities, list) or not 1 <= len(entities) <= 100):
        return None
    target, _, command = text.partition(" ")
    tag = entities[0]
    kind = "bot_command" if member else "mention"
    if (not target.isascii() or not isinstance(tag, dict) or tag.get("type") != kind
            or type(tag.get("offset")) is not int or tag["offset"] != 0
            or type(tag.get("length")) is not int or tag["length"] != len(target)):
        return None
    if member:
        if set(tag) != {"type", "offset", "length"}:
            return None
        if target.lower() == "/pipforget@" + username:
            return "PIPFORGET" if text == target and len(entities) == 1 else None
        if target.lower() != "/pipshare@" + username:
            return None
        command = "PIPSHARE " + command
    else:
        if target.lower() != "@" + username:
            return None
        command = command.strip()
    if len(entities) == 1:
        return command
    match = _SHARE.fullmatch(command)
    if not match:
        return None
    # Telegram offsets count UTF-16 code units, including two for most emoji.
    # The prefix through the mint is ASCII and has the same length either way.
    start = text.index(" " + match[1] + " ") + 1
    mint_end = start + len(match[1])
    encoded = text.encode("utf-16-le")
    previous = len(target)
    for tag in entities[1:]:
        if (not isinstance(tag, dict) or type(tag.get("offset")) is not int
                or type(tag.get("length")) is not int or tag["length"] < 1):
            return None
        left, right = tag["offset"], tag["offset"] + tag["length"]
        if member:
            if (left < previous or set(tag) - {"type", "offset", "length", "custom_emoji_id"}
                    or ("custom_emoji_id" in tag and tag.get("type") != "custom_emoji")):
                return None
            if tag.get("type") == "custom_emoji":
                emoji_id = tag.get("custom_emoji_id")
                if (not isinstance(emoji_id, str) or not 1 <= len(emoji_id) <= 128
                        or not emoji_id.isprintable() or any(c.isspace() for c in emoji_id)):
                    return None
            previous = right
        if (left == start and right == mint_end
                and tag.get("type") in ("bot_command", "cashtag", "hashtag", "code")):
            continue
        if tag.get("type") != "custom_emoji" or not mint_end < left < right <= len(encoded) // 2:
            return None
        try:
            glyph = encoded[2 * left:2 * right].decode("utf-16-le")
        except UnicodeDecodeError:
            return None
        if any(c.isalnum() for c in glyph):
            return None
    return command


def _phrase(comment: str, mint: str) -> str | None:
    normalized = unicodedata.normalize("NFKC", comment.replace("\u200d", ""))
    if _UNRELATED.search(normalized):
        return None
    words = normalize_words(normalized, mint)
    distinct = {w for w in words.split() if any(c.isalpha() for c in w)}
    if len(distinct) < 2 or sum(c.isalpha() for c in words) < 4:
        return None
    return tg.phrase_id(words)


def _within_window(stamp: int, first: int, end: int, coverage_end: int | None) -> bool:
    # Poll start fixes the baseline. Receipt time only limits future posts,
    # which are held for the next sample if they arrived after poll start.
    through = end if coverage_end is None else coverage_end
    return (type(first) is int and type(end) is int and type(through) is int
            and 0 < first <= through <= end and end - through <= 7
            and max(first, through - tg._WINDOW) <= stamp <= end)


def ingest(events: dict, update: dict, allowed: dict, username: str,
           first: int, end: int, *, coverage_end: int | None = None,
           withdrawals: tg.Withdrawals | None = None) -> None:
    """Apply one guest update. Ignore other traffic without logging any content."""
    if (not isinstance(update, dict) or set(update) - {"update_id", "guest_message"}
            or "update_id" in update and (type(update["update_id"]) is not int
                                          or not 0 <= update["update_id"] < 2**63)
            or not isinstance(msg := update.get("guest_message"), dict)
            or _DISALLOWED.intersection(msg)
            or any(not isinstance(k, str) or k.startswith("forward_") for k in msg)):
        return
    query = msg.get("guest_query_id")
    if (not isinstance(query, str) or not 1 <= len(query) <= 256 or not query.isprintable()
            or any(c.isspace() for c in query)):
        return
    _apply(events, msg, allowed, username, first, end, member=False,
           editing="edit_date" in msg or "edited" in msg,
           coverage_end=coverage_end, withdrawals=withdrawals)


def ingest_member(events: dict, update: dict, allowed: dict, username: str,
                  first: int, end: int, *, revoke_also: dict | None = None,
                  coverage_end: int | None = None,
                  withdrawals: tg.Withdrawals | None = None) -> None:
    """Accept only addressed commands from a currently enrolled public discussion.

    A Bot API message update can also be private or unrelated. Check the chat
    binding before inspecting text. An edit can erase a record, never create one.
    """
    if (not isinstance(update, dict) or type(update.get("update_id")) is not int
            or not 0 <= update["update_id"] < 2**63):
        return
    editing = "edited_message" in update
    field = "edited_message" if editing else "message"
    if (set(update) != {"update_id", field} or not isinstance(msg := update[field], dict)
            or not isinstance(allowed, dict) or not allowed):
        return
    if editing:
        if ("guest_query_id" in msg or _DISALLOWED.intersection(msg) or _QUOTED.intersection(msg)
                or any(not isinstance(k, str) or k.startswith("forward_") for k in msg)):
            return
    elif (set(msg) - _PLAIN_MESSAGE or type(msg.get("is_topic_message", False)) is not bool
          or any(type(msg[k]) is not int or msg[k] <= 0
                 for k in ("message_thread_id", "sender_boost_count") if k in msg)):
        return
    _apply(events, msg, allowed, username, first, end, member=True, editing=editing,
           revoke_also=revoke_also, coverage_end=coverage_end, withdrawals=withdrawals)


def _forget(uid: int, events: dict, revoke_also: dict | None,
            withdrawals: tg.Withdrawals | None, stamp: int, end: int) -> None:
    """A verified withdrawal covers this account across all its opt-in sources."""
    tg.withdraw(tg._tag("author", str(uid)), stamp, end, withdrawals, events, revoke_also)


def _apply(events: dict, msg: dict, allowed: dict, username: str,
           first: int, end: int, *, member: bool, editing: bool,
           coverage_end: int | None, withdrawals: tg.Withdrawals | None,
           revoke_also: dict | None = None) -> None:
    chat, sender = msg.get("chat"), msg.get("from")
    if (not isinstance(chat, dict) or chat.get("type") != "supergroup"
            or chat.get("is_direct_messages", False) is not False
            or not isinstance(chat.get("username"), str)
            or not isinstance(sender, dict) or sender.get("is_bot") is not False):
        return
    cid, mid, uid = chat.get("id"), msg.get("message_id"), sender.get("id")
    stamp = msg.get("date")
    if (type(cid) is not int or not -(2**52) < cid < 0
            or type(mid) is not int or not 0 < mid < 2**63
            or type(uid) is not int or not 0 < uid < 2**52
            or type(stamp) is not int or type(first) is not int or type(end) is not int
            or not 0 < first <= end or stamp <= 0):
        return
    name = _handle("https://t.me/" + chat["username"])
    if not name or name != chat["username"].lower():
        return
    if member:
        if (msg.get("has_protected_content", False) is not False
                or any(chat.get(k, False) is not False for k in ("has_protected_content", "is_fake", "is_scam"))
                or any(sender.get(k, False) is not False for k in ("is_fake", "is_scam", "is_deleted"))
                or not any(type(getattr(ref, "chat_id", None)) is int and ref.chat_id == cid
                           and getattr(ref, "handle", None) == name for ref in allowed.values())):
            return
    event = tg._tag("member" if member else "guest", f"{cid}/{mid}")
    if editing:
        if events.get(event, {}).get("sender_id") == tg._tag("author", str(uid)):
            tg.retract_event(events, event, end, withdrawals)
        return
    command = _addressed(msg, username, member=member)
    if not command:
        return
    if command.isascii() and command.lower() == "pipforget":
        _forget(uid, events, revoke_also, withdrawals, stamp, end)
        return
    # A late or slightly future-dated withdrawal must still erase the
    # contributor's sample. Only positive contributions have a time cutoff.
    if not _within_window(stamp, first, end, coverage_end):
        return
    if (_QUOTED.intersection(msg) or msg.get("has_protected_content", False) is not False
            or any(chat.get(k, False) is not False for k in ("has_protected_content", "is_fake", "is_scam"))):
        return
    match = _SHARE.fullmatch(command)
    if not match or not isinstance(allowed, dict):
        return
    mint, comment = match.groups()
    group = allowed.get(mint)
    if (type(getattr(group, "chat_id", None)) is not int or group.chat_id != cid
            or getattr(group, "handle", None) != name):
        return
    try:
        if str(Pubkey.from_string(mint)) != mint:
            return
    except ValueError:
        return
    author = tg._tag("author", str(uid))
    if (event in events or (withdrawals is not None and withdrawals.blocks(author, stamp, event))
            or not (phrase := _phrase(comment, mint))):
        return
    events[event] = {
        "mint": mint, "posted_at": stamp, "sender_id": author,
        "id": event, "phrase_id": phrase, "forwarded": False,
        "group_id": cid, "group_handle": name,
    }
