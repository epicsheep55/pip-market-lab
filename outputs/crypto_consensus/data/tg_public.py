"""Display-only public Telegram audience size for a DEX-listed link.

The link is untrusted input, never a request URL. Only the official Bot API
is contacted. getChat can return optional descriptions or a pinned message.
Discard these fields immediately. Never fetch history, join, post, poll the
bot's update queue, infer ownership or turn a headcount into trading evidence.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from weakref import WeakKeyDictionary, WeakValueDictionary

import httpx

from data import tg_stream as tg

_LINK = re.compile(r"https://(?:t\.me|telegram\.me)/([a-z][a-z0-9_]{3,30}[a-z0-9])/?",
                   re.IGNORECASE | re.ASCII)
_RESERVED = frozenset("""
    addemoji addlist addstickers addstyle addtheme auction auth boost call confirmphone
    contact giftcode invoice joinchat login m nft proxy setlanguage share socks web
    resolve settings privatepost publicpost
""".split())
_CACHE = WeakKeyDictionary()
_LOCKS = WeakValueDictionary()
_LIMIT = 128


@dataclass(frozen=True, slots=True)
class Audience:
    """One successful observation, including its original time on cache hits."""
    count: int
    tick: float
    identity: str
    kind: str


def _handle(link: object) -> str | None:
    match = _LINK.fullmatch(link) if isinstance(link, str) else None
    if not match or (name := match[1].lower()) in _RESERVED:
        return None
    return name


def _public_id(info, name):
    if not isinstance(info, dict):
        return None
    cid, username = info.get("id"), info.get("username")
    if (info.get("type") not in ("channel", "supergroup") or type(cid) is not int or not -(2**52) < cid < 0
            or not isinstance(username, str) or not username.isascii() or username.lower() != name
            or any(info.get(flag, False) is not False for flag in (
                "is_direct_messages", "has_protected_content", "is_scam", "is_fake"))):
        return None
    return cid


async def _fetch(token, name):
    try:
        async with asyncio.timeout(6.0), tg._transport() as transport:
            info = await tg._api(transport, token, "getChat", chat_id="@" + name)
            cid = _public_id(info, name)
            if cid is None:
                return None, "public chat unverified"
            kind = "Group" if info["type"] == "supergroup" else "Channel"
            del info
            # Pin to the resolved ID so a reassigned handle cannot redirect this lookup.
            count = await tg._api(transport, token, "getChatMemberCount", chat_id=cid)
            if type(count) is not int or not 0 <= count < 2**31:
                return None, "public count unverified"
            # Link changes and username reassignments must not splice histories.
            return Audience(count, time.monotonic(), tg._tag("tg-count-id", str(cid)), kind), "public member count only"
    except tg.TelegramUnavailable as exc:
        return None, exc.status
    except Exception:
        # No response content or Bot API token in an error or a log.
        return None, "public lookup unavailable"


async def observation(tg_link: str) -> tuple[Audience | None, str]:
    """Public metadata only. Same cache, deduplication and rate limit for both readers."""
    if os.getenv("ENABLE_TELEGRAM_PUBLIC", "").strip().lower() != "true":
        return None, "public lookup off"
    name = _handle(tg_link)
    if name is None:
        return None, "plain public Telegram link needed"
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    try:
        tg._identity(token)
    except tg.TelegramUnavailable:
        return None, "public bot token missing or invalid"
    loop = asyncio.get_running_loop()
    generation = os.getenv("PIP_GUEST_GENERATION", "")
    key = tg._tag("public", f"{token}/{generation}/{name}")
    cache = _CACHE.setdefault(loop, OrderedDict())
    async with _LOCKS.setdefault((loop, key), asyncio.Lock()):
        now = time.monotonic()
        if key in cache and cache[key][0] <= now < cache[key][1]:
            return cache[key][2]
        result = await _fetch(token, name)
        cache[key] = (now, now + (60 if result[0] is not None else 15), result)
        cache.move_to_end(key)
        if len(cache) > _LIMIT:
            cache.popitem(last=False)
        return result


async def public_channel(client: httpx.AsyncClient, tg_link: str) -> tuple[int | None, str]:
    """Return one optional public count. This independent opt-in never polls messages."""
    # Never pass a Bot API URL to a shared client, hooks, proxies or URL loggers.
    del client
    reading, status = await observation(tg_link)
    return reading.count if reading else None, status
