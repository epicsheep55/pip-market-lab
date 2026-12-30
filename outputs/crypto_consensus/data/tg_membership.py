"""Read only a dedicated bot's role in a verified public group.

A public listing and a group role are independent checks. A group can
remove the bot or grant it excessive rights between consecutive polls.
"""
from __future__ import annotations

import asyncio
from collections.abc import Iterable

from data import tg_stream as tg
from data.tg_groups import GroupRef, resolve


def _role(info: object, uid: int) -> str:
    invalid = "Group membership unverified"
    if not isinstance(info, dict) or not isinstance(user := info.get("user"), dict):
        return invalid
    if (type(uid) is not int or type(user.get("id")) is not int
            or user["id"] != uid or user.get("is_bot") is not True):
        return invalid
    status = info.get("status")
    if status in ("left", "kicked"):
        return "Bot not a group member"
    if status != "member" or info.get("is_member", True) is not True:
        return invalid
    return ""


async def membership_status(transport, key: str, uid: int, groups: Iterable[GroupRef],
                            resolved: set[GroupRef]) -> dict[GroupRef, str]:
    """Do not look up senders. Deduplicate roles and cap parallel group reads."""
    if uid != tg._identity(key):
        raise tg.TelegramUnavailable("bot identity unverified")
    pending = list(dict.fromkeys(groups))
    if len(pending) > 24:
        raise tg.TelegramUnavailable("bot read incomplete")
    slots = asyncio.Semaphore(5)
    invalid = "Group membership unverified"

    async def validate(ref):
        if ref in resolved:
            return True
        try:
            async with slots, asyncio.timeout(2.6):
                return await resolve(transport, key, ref.listing) == ref
        except Exception:
            return False

    async def own_role(cid):
        try:
            async with slots, asyncio.timeout(2.6):
                info = await tg._api(transport, key, "getChatMember", chat_id=cid, user_id=uid)
                return _role(info, uid)
        except Exception:
            return invalid

    verified = dict(zip(pending, await asyncio.gather(*(validate(ref) for ref in pending))))
    chats = list(dict.fromkeys(ref.chat_id for ref in pending if verified[ref]))
    roles = dict(zip(chats, await asyncio.gather(*(own_role(cid) for cid in chats))))
    return {ref: (roles[ref.chat_id] if verified[ref] else invalid) for ref in pending}
