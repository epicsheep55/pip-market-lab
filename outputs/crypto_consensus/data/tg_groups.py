"""Resolve a listed public Telegram handle to its public discussion group.

The only request is getChat. Do not retain descriptions, pinned messages or
invite links. This identifies the group, never ownership of the mint or
permission to count a person's message.
"""
from __future__ import annotations

from dataclasses import dataclass

from data import tg_public, tg_stream as tg
from data.public_links import token_links


@dataclass(frozen=True, slots=True)
class GroupRef:
    chat_id: int
    handle: str
    listing_id: int
    listing: str


def _canonical(name: object) -> bool:
    """Require a plain public name, with both DEX and Bot API link checks."""
    if type(name) is not str or not 5 <= len(name) <= 32:
        return False
    url = "https://t.me/" + name
    return (tg_public._handle(url) == name
            and token_links([{"type": "telegram", "url": url}])["tg_link"] == url)


def _id(info: object, name: str) -> int | None:
    # Reject malformed flags too. A plain public forum handle identifies a
    # whole supergroup. A topic link is not a group identifier.
    if not isinstance(info, dict) or any(info.get(flag, False) is not False for flag in (
            "has_protected_content", "is_direct_messages", "is_scam", "is_fake")):
        return None
    return tg_public._public_id(info, name)


async def resolve(transport, token: str, handle: str) -> GroupRef | None:
    """Resolve a bare, lowercase listing. Callers recheck it for each ballot."""
    if not _canonical(handle):
        return None
    try:
        tg._identity(token)
        info = await tg._api(transport, token, "getChat", chat_id="@" + handle)
        listing = _id(info, handle)
        if listing is None:
            return None
        if info["type"] == "supergroup":
            return GroupRef(listing, handle, listing, handle)

        # A channel is only a pointer. Follow exactly one linked ID and
        # require the public group to point back to the same channel.
        linked = info.get("linked_chat_id")
        del info
        if type(linked) is not int or not -(2**52) < linked < 0 or linked == listing:
            return None
        group = await tg._api(transport, token, "getChat", chat_id=linked)
        if not isinstance(group, dict) or group.get("type") != "supergroup":
            return None
        name = group.get("username")
        if type(name) is not str or not name.isascii():
            return None
        name = name.lower()
        back = group.get("linked_chat_id")
        if (name == handle or not _canonical(name) or _id(group, name) != linked
                or type(back) is not int or back != listing):
            return None
        return GroupRef(linked, name, listing, handle)
    except tg.TelegramUnavailable:
        raise
    except Exception:
        # Transport failures can contain the token in the request URL.
        return None
