"""Opt-in Telegram evidence for an authorized, dedicated polling bot.

The Bot API puts tokens in request URLs. Use its fixed HTTPS origin, no proxy,
no redirects, no high-level client request logging, and only static diagnostics.
Polling acknowledges the bot's queue. Never configure a personal or shared bot.
Only explicit /pipshare@ThisBot commands in approved public groups count.
Participants must be informed and individually opt in for this purpose.
/pipforget@ThisBot removes their observations from the rolling window.
Only keyed event, sender and wording tags, the submitted mint, timestamp
and forward flag survive the request, in RAM. No text goes to an AI service.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from weakref import WeakKeyDictionary, WeakValueDictionary

import httpx
from solders.pubkey import Pubkey

_TOKEN = re.compile(r"([1-9][0-9]{3,15}):[a-zA-Z0-9_-]{30,128}")
_CHAT = re.compile(r"-[1-9][0-9]{0,15}")
_MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
_KEY = os.urandom(32)
_MAX_BODY = 1_000_000
_MAX_CHATS = 5
_MAX_PAGES = 3
_MAX_EVENTS = 3000
_WINDOW = 600
_LAG = 30  # A scan's cutoff may precede the actual poll by a few seconds.
_CACHE = 15
_GAP = 120
_KINDS = ("message", "channel_post", "edited_message", "edited_channel_post", "my_chat_member")
_METHODS = frozenset(("getMe", "getWebhookInfo", "getChat", "getChatMember", "getChatMemberCount", "getUpdates"))
_SESSIONS = WeakKeyDictionary()
_COOLDOWNS = WeakKeyDictionary()
# Only an anonymous timestamp may bridge reader resets in the same process.
_RESET_CUTOFFS = WeakKeyDictionary()
# A contended asyncio.Lock retains its loop. Drop the lock after callers leave.
_LOCKS = WeakValueDictionary()
TELEGRAM_STATUSES = frozenset({
    "bot disabled", "choose bot or export", "bot consent unconfirmed",
    "bot settings missing or invalid", "bot access denied", "bot request failed",
    "bot rate limited", "dedicated bot needed", "bot access unverified",
    "bot identity unverified", "authorized public groups only", "bot visibility incomplete",
    "bot membership changed", "bot coverage gap", "bot queue overloaded", "bot queue backlog",
    "bot poll interrupted", "bot read incomplete", "bot sample time invalid", "bot warming up (10m)",
    "guest setting unavailable", "guest privacy check failed", "guest profile invalid",
    "guest poll unavailable", "guest configuration changed",
    "member mode unavailable", "member privacy check failed", "member profile invalid",
    "member poll unavailable", "member configuration changed",
})


class TelegramUnavailable(ValueError):
    """Only locally defined status strings may reach the dashboard."""

    def __init__(self, status: str, delay: int = _CACHE):
        self.status = status if type(status) is str and status in TELEGRAM_STATUSES else "bot read incomplete"
        self.delay = delay if type(delay) is int and 0 < delay <= 2**31 else _CACHE
        super().__init__(self.status)


class GuestUsernameRequired(ValueError):
    """A known setup refusal. Never pass Telegram's raw error to the caller."""


def _tag(domain: str, value: str) -> str:
    return hashlib.blake2b(value.encode(), digest_size=16, key=_KEY, person=domain.encode()).hexdigest()


def phrase_id(words: str) -> str:
    """Use the same keyed fingerprint for normalized X and Telegram wording."""
    return _tag("wording", words)


def _reset_cutoff() -> int:
    try:
        return _RESET_CUTOFFS.get(asyncio.get_running_loop(), (0, 0))[0]
    except RuntimeError:
        return 0


def _expire_reset_cutoff():
    """Use one timer per loop even if several resets extend the interval."""
    loop = asyncio.get_running_loop()
    _, expires = _RESET_CUTOFFS.get(loop, (0, 0))
    if expires > loop.time():
        loop.call_at(expires, _expire_reset_cutoff)
    else:
        _RESET_CUTOFFS.pop(loop, None)


@dataclass(slots=True)
class Withdrawals:
    """In-memory replay protection for one dedicated bot's rolling window."""

    cutoffs: dict[str, int] = field(default_factory=dict, repr=False)
    overflow: int = field(default=0, repr=False)
    earliest: int = field(default=0, repr=False)
    replay_floor: int = field(default_factory=_reset_cutoff, repr=False)
    revision: object = field(default_factory=object, repr=False)

    def clear(self):
        # No account tag survives a reset. A same-second reactivation can
        # still receive queued shares from before the withdrawal.
        self.revision = object()
        latest = max(self.overflow, max(self.cutoffs.values(), default=0))
        self.replay_floor = max(self.replay_floor, latest)
        if latest:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                pass
            else:
                prior = _reset_cutoff()
                if latest > prior:
                    # Account for the inclusive lower bound and allowed clock skew.
                    expires = loop.time() + _WINDOW + _LAG + 8
                    _RESET_CUTOFFS[loop] = latest, expires
                    if not prior:
                        loop.call_at(expires, _expire_reset_cutoff)
        self.cutoffs.clear()
        self.overflow = 0
        self.earliest = 0

    def prune(self, earliest: int):
        # The first second is inclusive. A submission in the same second
        # as a withdrawal cannot establish that consent came afterwards.
        self.earliest = earliest
        self.cutoffs = {k: t for k, t in self.cutoffs.items() if t >= earliest}
        if self.overflow < earliest:
            self.overflow = 0
        if self.replay_floor < earliest:
            self.replay_floor = 0

    def record(self, author: str, stamp: int, end: int):
        # An implausible future clock invalidates coverage. Never retain
        # a pseudonym indefinitely because of a malformed timestamp.
        self.revision = object()
        if stamp > end + 7:
            raise TelegramUnavailable("bot sample time invalid")
        if stamp < max(self.earliest, end - _WINDOW - _LAG):
            return
        if author in self.cutoffs or len(self.cutoffs) < _MAX_EVENTS:
            self.cutoffs[author] = max(stamp, self.cutoffs.get(author, 0))
        else:
            # Do not evict an unexpired withdrawal. Block scoring until the
            # entire ambiguous interval leaves the window, without storing IDs.
            self.overflow = max(stamp, self.overflow)

    def blocks(self, author: str, stamp: int, event: str) -> bool:
        # Event and author tags have separate domains. An edit revokes
        # only its corresponding event, even if another post shares its time.
        return event in self.cutoffs or stamp <= max(self.replay_floor, self.overflow,
                                                      self.cutoffs.get(author, 0))


def retract_event(events: dict, event: str, end: int, withdrawals: Withdrawals | None):
    original = events.pop(event, None)
    if original is not None and withdrawals is not None:
        withdrawals.record(event, original["posted_at"], end)


def withdraw(author: str, stamp: int, end: int, withdrawals: Withdrawals | None, *stores):
    """A late withdrawal still erases earlier receipts, even with a stale date."""
    for store in stores:
        if isinstance(store, dict):
            for key in [k for k, row in store.items() if row.get("sender_id") == author]:
                # Suppress redelivery of every erased contribution, including
                # those dated after an out-of-order withdrawal.
                stamp = max(stamp, store.pop(key)["posted_at"])
    if withdrawals is not None:
        withdrawals.record(author, stamp, end)


def _identity(token):
    match = _TOKEN.fullmatch(token)
    if not match or int(match[1]) >= 2**52:
        raise TelegramUnavailable("bot settings missing or invalid")
    return int(match[1])


def _settings():
    if any(os.getenv(option, "").strip().lower() == "true"
           for option in ("ENABLE_TELEGRAM_GUEST", "ENABLE_TELEGRAM_MEMBER", "ENABLE_TELEGRAM_DIRECT")):
        raise TelegramUnavailable("choose bot or export")
    if os.getenv("ENABLE_TELEGRAM_BOT", "").strip().lower() != "true":
        raise TelegramUnavailable("bot disabled")
    if os.getenv("ENABLE_TELEGRAM_EXPORT", "").strip().lower() == "true":
        raise TelegramUnavailable("choose bot or export")
    if os.getenv("TELEGRAM_CONSENT_CONFIRMED", "").strip().lower() != "true":
        raise TelegramUnavailable("bot consent unconfirmed")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    user = _identity(token)
    raw = os.getenv("TELEGRAM_CHAT_IDS", "")
    parts = [piece.strip() for piece in raw.split(",")]
    if (not 1 <= len(parts) <= _MAX_CHATS
            or len(set(parts)) != len(parts)
            or not all(_CHAT.fullmatch(s) and abs(int(s)) < 2**52 for s in parts)):
        raise TelegramUnavailable("bot settings missing or invalid")
    return token, user, tuple(sorted(int(s) for s in parts))


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _transport():
    return httpx.AsyncHTTPTransport(trust_env=False, retries=0, http2=False)


async def _api(transport, token, method, **params):
    if method not in _METHODS:
        raise TelegramUnavailable("bot request failed")
    # Both metadata and contribution readers must respect a token-wide 429.
    cooldowns = _COOLDOWNS.setdefault(asyncio.get_running_loop(), {})
    key = _tag("cooldown", token)
    remaining = cooldowns.get(key, 0) - time.monotonic()
    if remaining > 0:
        raise TelegramUnavailable("bot rate limited", int(remaining) + 1)
    cooldowns.pop(key, None)
    try:
        return await _request(transport, token, method, params)
    except TelegramUnavailable as exc:
        if exc.status == "bot rate limited":
            cooldowns[key] = max(cooldowns.get(key, 0), time.monotonic() + exc.delay)
        raise


async def _request(transport, token, method, params):
    # Direct transport avoids httpx's INFO log, which would include the token.
    request = httpx.Request("POST", f"https://api.telegram.org/bot{token}/{method}",
                             json=params, headers={"Accept-Encoding": "identity", "Cache-Control": "no-store"},
                             extensions={"timeout": httpx.Timeout(4.0).as_dict()})
    response = await transport.handle_async_request(request)
    try:
        if response.status_code == 409:
            raise TelegramUnavailable("dedicated bot needed", 300)
        if response.status_code in (401, 403):
            raise TelegramUnavailable("bot access denied", 300)
        setup_denied = (response.status_code == 400 and method == "setMySettings"
                        and params == {"supports_guest_queries": True})
        if response.status_code not in (200, 429) and not setup_denied:
            raise TelegramUnavailable("bot request failed")
        if (response.headers.get("content-encoding", "identity").lower() != "identity"
                or not 0 <= int(response.headers.get("content-length", "0")) <= _MAX_BODY
                or int(response.headers.get("age", 0)) != 0):
            raise ValueError
        if response.is_stream_consumed:  # An in-memory transport may pre-read.
            raw = response.content
        else:
            raw = bytearray()
            async for chunk in response.aiter_raw(32768):
                if len(raw) + len(chunk) > _MAX_BODY:
                    raise ValueError
                raw.extend(chunk)
        if len(raw) > _MAX_BODY:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(data, dict):
            raise ValueError
        if setup_denied:
            if (data.get("ok") is False and data.get("error_code") == 400 and
                    data.get("description") == "Bad Request: BOT_GUESTCHAT_FRAGMENT_USERNAME_REQUIRED"):
                raise GuestUsernameRequired()
            raise TelegramUnavailable("bot request failed")
        if response.status_code == 429 or data.get("error_code") == 429:
            details = data.get("parameters")
            retry = details.get("retry_after") if isinstance(details, dict) else None
            delay = retry if type(retry) is int and 0 < retry < 2**31 else 300
            raise TelegramUnavailable("bot rate limited", max(30, delay))
        if data.get("ok") is not True or "result" not in data:
            raise ValueError
        return data["result"]
    except TelegramUnavailable:
        raise
    except Exception:
        if response.status_code == 429:
            raise TelegramUnavailable("bot rate limited", 300) from None
        raise
    finally:
        await response.aclose()


async def _checked(transport, token, user, chats):
    """No queue reads until the bot, visibility and all public groups are verified."""
    calls = [_api(transport, token, "getMe"), _api(transport, token, "getWebhookInfo")]
    for chat in chats:
        calls.extend((_api(transport, token, "getChat", chat_id=chat),
                      _api(transport, token, "getChatMember", chat_id=chat, user_id=user)))
    results = await asyncio.gather(*calls, return_exceptions=True)
    errors = [x for x in results if isinstance(x, TelegramUnavailable)]
    if errors:
        raise max(errors, key=lambda x: x.delay)
    if not all(isinstance(x, dict) for x in results):
        raise TelegramUnavailable("bot access unverified")
    me, hook = results[:2]
    if hook.get("url") != "":
        raise TelegramUnavailable("dedicated bot needed", 300)
    username = me.get("username")
    if (me.get("is_bot") is not True or type(me.get("id")) is not int or me["id"] != user
            or not isinstance(username, str) or not re.fullmatch(r"[a-zA-Z0-9_]{5,32}", username)):
        raise TelegramUnavailable("bot identity unverified")
    allowed = {}
    for chat, info, member in zip(chats, results[2::2], results[3::2], strict=True):
        kind = info.get("type")
        if (type(info.get("id")) is not int or info["id"] != chat or kind not in ("supergroup", "channel")
                or not isinstance(info.get("username"), str)
                or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{3,30}[a-zA-Z0-9]", info["username"])
                or info.get("is_direct_messages") or info.get("has_protected_content")):
            raise TelegramUnavailable("authorized public groups only")
        account = member.get("user")
        status = member.get("status")
        # Addressed commands work with privacy mode enabled. Never request
        # full group visibility, admin privileges or permission changes.
        if (not isinstance(account, dict) or type(account.get("id")) is not int
                or account["id"] != user or account.get("is_bot") is not True
                or status not in ("administrator", "member")):
            raise TelegramUnavailable("bot visibility incomplete")
        allowed[chat] = kind, info["username"].lower()
    return allowed, username.lower()


def _command(msg, username):
    """Require Telegram's actual command entity, explicitly addressed to us."""
    text, entities = (("text", "entities") if "text" in msg else ("caption", "caption_entities"))
    content = msg.get(text, "")
    tags = msg.get(entities, [])
    if not isinstance(content, str) or len(content) > 8192 or not isinstance(tags, list):
        raise ValueError
    if not content.startswith("/") or "via_bot" in msg:
        return None
    parts = content.split(None, 1)
    cmd = parts[0]
    if not cmd.isascii() or cmd.lower() not in (f"/pipshare@{username}", f"/pipforget@{username}"):
        return None
    if not any(isinstance(tag, dict) and tag.get("type") == "bot_command"
               and type(tag.get("offset")) is int and tag["offset"] == 0
               and type(tag.get("length")) is int and tag["length"] == len(cmd) for tag in tags):
        return None
    return cmd.lower().split("@")[0], parts[1] if len(parts) > 1 else ""


def _message(events, update, allowed, username, first, end, withdrawals):
    """Apply a message, suppressing edits and duplicated updates."""
    kinds = [key for key in _KINDS if key in update]
    if not kinds:
        return  # Other updates might be queued from before allowed_updates.
    if len(kinds) != 1 or not isinstance(msg := update[kinds[0]], dict):
        raise ValueError
    chat = msg.get("chat")
    if not isinstance(chat, dict) or type(chat.get("id")) is not int:
        raise ValueError
    cid = chat["id"]
    if cid not in allowed:
        return
    kind, public_name = allowed[cid]
    if (chat.get("type") != kind or chat.get("is_direct_messages") or msg.get("direct_messages_topic")
            or msg.get("has_protected_content")):
        raise TelegramUnavailable("bot visibility incomplete")
    if kinds[0] == "my_chat_member":
        # A membership change after the start invalidates the comparison.
        if type(msg.get("date")) is not int or msg["date"] >= first:
            raise TelegramUnavailable("bot membership changed")
        return
    if ("channel_post" in kinds[0]) != (kind == "channel"):
        raise ValueError
    mid, stamp = msg.get("message_id"), msg.get("date")
    if (type(mid) is not int or mid <= 0 or type(stamp) is not int or stamp <= 0 or stamp > end + 5):
        raise ValueError
    event = _tag("event", f"{cid}/{mid}")
    editing = kinds[0].startswith("edited_")
    if editing:
        retract_event(events, event, end, withdrawals)
    command = _command(msg, username)
    if command is None:
        return
    if not isinstance(chat.get("username"), str) or chat["username"].lower() != public_name:
        raise TelegramUnavailable("authorized public groups only")
    action, text = command
    forwarded = any(k in msg for k in ("forward_origin", "forward_from", "forward_from_chat",
                    "forward_date", "forward_sender_name", "is_automatic_forward"))
    if kind == "channel":
        # Signatures or the identities of channel admins cannot create diversity.
        if ("from" in msg and (not isinstance(msg["from"], dict)
                               or msg["from"].get("is_bot") is not False)):
            return
        author = _tag("channel", str(cid))
    elif "sender_chat" in msg:
        return  # Anonymous group sender, not a verifiable individual.
    else:
        sender = msg.get("from")
        if not isinstance(sender, dict) or sender.get("is_bot") is not False:
            return
        uid = sender.get("id")
        if type(uid) is not int or not 0 < uid < 2**52:
            raise ValueError
        author = _tag("author", str(uid))  # One human across multiple groups.
    if action == "/pipforget":
        if not forwarded:
            withdraw(author, stamp, end, withdrawals, events)
        return
    if (editing or stamp < max(first, end - _WINDOW - _LAG) or event in events
            or withdrawals.blocks(author, stamp, event)):
        return
    # Only count the explicitly submitted mint, regardless of other addresses
    # in the comment. Forwarded wording never enters the comparison.
    parts = text.split(None, 1)
    if not parts or not _MINT.fullmatch(address := parts[0]):
        return
    try:
        if str(Pubkey.from_string(address)) != address:
            return
    except ValueError:
        return
    from data.social import normalize_words
    words = normalize_words(parts[1], address) if not forwarded and len(parts) == 2 else ""
    events[event] = {"mint": address, "posted_at": stamp, "sender_id": author, "id": event,
                     "phrase_id": phrase_id(words), "forwarded": forwarded}


@dataclass
class _Window:
    fingerprint: str
    offset: int = 0
    first: int = 0
    through: int = 0
    observed: float = 0.0
    next_poll: float = 0.0
    error: str = ""
    events: dict = field(default_factory=dict, repr=False)
    withdrawals: Withdrawals = field(default_factory=Withdrawals, repr=False)

    def clear(self):
        self.first = self.through = 0
        self.events.clear()
        self.withdrawals.clear()

    def expire(self, through):
        # No more scans, e.g. an empty candidate feed or a stopped reader.
        if self.through == through:
            self.clear()

    async def read(self, token, user, chats, now):
        async with _transport() as transport:
            allowed, username = await _checked(transport, token, user, chats)
            if not self.first:
                self.first = now
            self.withdrawals.prune(now - _WINDOW - _LAG)
            self.events = {key: value for key, value in self.events.items()
                           if value["posted_at"] >= now - _WINDOW - _LAG}
            for _ in range(_MAX_PAGES):
                batch = await _api(transport, token, "getUpdates", offset=self.offset,
                                   limit=100, timeout=0, allowed_updates=list(_KINDS))
                if not isinstance(batch, list) or len(batch) > 100:
                    raise ValueError
                for update in batch:
                    uid = update.get("update_id") if isinstance(update, dict) else None
                    if type(uid) is not int or not 0 <= uid < 2**63 or uid < self.offset:
                        raise ValueError
                    expected, self.offset = self.offset, uid + 1
                    if expected and uid != expected:
                        raise TelegramUnavailable("bot coverage gap")
                    _message(self.events, update, allowed, username, self.first, now, self.withdrawals)
                    if len(self.events) > _MAX_EVENTS:
                        raise TelegramUnavailable("bot queue overloaded")
                    del update
                complete = len(batch) < 100
                del batch
                if complete:
                    self.through = now
                    asyncio.get_running_loop().call_later(_GAP + 1, self.expire, now)
                    return
            raise TelegramUnavailable("bot queue backlog")

    async def refresh(self, token, user, chats):
        tick, now = time.monotonic(), int(time.time())
        if self.through and (not 0 <= now - self.through <= _GAP
                             or not 0 <= tick - self.observed <= _GAP
                             or abs((now - self.through) - (tick - self.observed)) > 5):
            self.clear()
            self.error = "bot coverage gap"
        if tick < self.next_poll:
            return
        self.next_poll = tick + _CACHE
        self.observed = tick
        try:
            async with asyncio.timeout(3.4):
                await self.read(token, user, chats, now)
            self.error = ""
        except asyncio.CancelledError:
            self.clear()
            self.error = "bot poll interrupted"
            raise
        except TelegramUnavailable as exc:
            self.clear()
            self.error = exc.status
            self.next_poll = tick + exc.delay
        except Exception:
            # A transport exception may contain a full Bot API URL.
            self.clear()
            self.error = "bot read incomplete"


def forget_window():
    """A disabled reader may no longer be called. Drop its old observations now."""
    state = _SESSIONS.pop(asyncio.get_running_loop(), None)
    if state is not None:
        state.clear()


def telegram_revision() -> object | None:
    """An opaque, local invalidation marker. Never refresh the queue here."""
    state = _SESSIONS.get(asyncio.get_running_loop())
    if state is None or state.error or state.withdrawals.overflow:
        return None
    return state.withdrawals.revision


async def telegram_rows(end: int) -> tuple[list[dict], int]:
    """Coalesce per-token requests and return independent 5m + 5m coverage."""
    loop = asyncio.get_running_loop()
    async with _LOCKS.setdefault(loop, asyncio.Lock()):
        state = _SESSIONS.get(loop)
        try:
            token, user, chats = _settings()
        except TelegramUnavailable:
            if state is not None:
                state.clear()
                _SESSIONS.pop(loop, None)
            raise
        if type(end) is not int or not 0 <= int(time.time()) - end <= _LAG:
            raise TelegramUnavailable("bot sample time invalid")
        fingerprint = _tag("config", f"{token}/{chats}")
        if state is None or state.fingerprint != fingerprint:
            if state is not None:
                state.clear()
            _SESSIONS[loop] = state = _Window(fingerprint)
        await state.refresh(token, user, chats)
        if state.error:
            raise TelegramUnavailable(state.error)
        if state.withdrawals.overflow:
            raise TelegramUnavailable("bot queue overloaded")
        through = min(state.through, end)
        if not state.first or through - state.first < _WINDOW:
            raise TelegramUnavailable("bot warming up (10m)")
        return [dict(record) for record in state.events.values()
                if through - _WINDOW <= record["posted_at"] < through], through
