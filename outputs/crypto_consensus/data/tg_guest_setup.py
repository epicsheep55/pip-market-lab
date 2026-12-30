"""Reversible Guest Mode setup for a dedicated, saved public Telegram bot.

Only the owner-approved setup command calls this module. The scanner's API
allowlist stays read-only. Neither activation nor deactivation polls updates.
"""
from __future__ import annotations

import asyncio
import os
import re

from core.storage import Busy
from data import social_access as access
from data import tg_stream as tg


ENABLED = "Guest Mode verified and saved. Pip can check voluntary public contributions next scan."
DISABLED = "Guest Mode is off on Telegram. Pip will use public counts only from the next scan."
ALREADY_ON = "Guest Mode was already saved and is verified on Telegram."
ALREADY_OFF = "Pip already uses public counts only. Telegram settings were left unchanged."
LOCAL_ONLY = ("Pip will use public counts only from the next scan. Telegram could not confirm "
              "Guest Mode is off. Check it in BotFather and turn it off there if needed.")
NO_PROFILE = "Save a dedicated bot for public counts before setting up Guest Mode."
CONFLICT = "Use only the saved public bot. Check for manual Telegram settings, exports or group mode."
CHANGED = "Telegram settings changed during setup. Check the saved profile and BotFather before retrying."
BUSY = "Another Telegram setup is active. Close it before retrying."
UNVERIFIED = "Could not verify the dedicated bot, privacy mode or Telegram connection. No changes made."
QUEUE = "Use a dedicated bot without a webhook or pending updates. Pip left its queue untouched."
PREEXISTING = "Guest Mode was already on outside Pip. No settings changed. Check the bot in BotFather."
FRAGMENT_REQUIRED = ("Telegram requires a Fragment username for Guest Mode on this bot. "
                     "No changes made. M offers free group opt-ins with a moderator's permission.")
LOCAL_FAILED = "Could not confirm the local change. Check Pip and disable Guest Mode in BotFather."
ROLLED_BACK = "Could not complete setup. Guest Mode is verified off again. Public counts are unchanged."
CHECK_REMOTE = "Could not confirm setup. Check Pip and Guest Mode in BotFather before trying again."


def _record(token: str, guest: bool) -> dict:
    return {"mode": "telegram-guest-v1" if guest else "telegram-public-v1",
            "access": token, "groups": ""}


def _same(profile: dict) -> bool:
    try:
        return access._read("telegram") == profile
    except Exception:
        return False


def _manual() -> bool:
    return (os.getenv("ENABLE_TELEGRAM_EXPORT", "").strip().lower() == "true"
            or any(os.getenv(k, "").strip() for k in access._FIELDS["telegram"]))


async def _identity(transport, token: str, uid: int) -> tuple[str, bool]:
    me = await tg._api(transport, token, "getMe")
    if (not isinstance(me, dict) or me.get("is_bot") is not True
            or type(me.get("id")) is not int or me["id"] != uid
            or not isinstance(me.get("username"), str)
            or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", me["username"])
            or me.get("can_read_all_group_messages") is not False
            or me.get("has_main_web_app") is not False
            or me.get("can_connect_to_business") is not False
            or type(me.get("supports_guest_queries")) is not bool):
        raise ValueError("Unverified bot")
    return me["username"].lower(), me["supports_guest_queries"]


async def _dedicated(transport, token: str, *, empty: bool) -> bool:
    hook = await tg._api(transport, token, "getWebhookInfo")
    return (isinstance(hook, dict) and hook.get("url") == ""
            and (not empty or (type(hook.get("pending_update_count")) is int
                               and hook["pending_update_count"] == 0)))


async def _set_guest(transport, token: str, enable: bool) -> bool:
    # This is deliberately the sole write method. Never change privacy,
    # webhook, chat permissions or the bot's other settings.
    return await tg._request(transport, token, "setMySettings",
                             {"supports_guest_queries": enable}) is True


async def _undo(transport, token: str, uid: int, name: str, public: dict) -> str:
    """Undo only our confirmed update, never a changed or reassigned setup."""
    try:
        async with asyncio.timeout(12):
            if not _same(public):
                return CHANGED
            current, guest = await _identity(transport, token, uid)
            if (name != current or not await _dedicated(transport, token, empty=False)
                    or not _same(public)):
                return CHECK_REMOTE
            if guest and (not await _set_guest(transport, token, False)
                          or await _identity(transport, token, uid) != (name, False)):
                return CHECK_REMOTE
            return ROLLED_BACK if _same(public) else CHANGED
    except Exception:
        return CHECK_REMOTE


async def _enable(token: str, uid: int, saved: dict, guest: dict) -> str:
    attempted = confirmed = False
    async with tg._transport() as transport:
        try:
            async with asyncio.timeout(22):
                name, active = await _identity(transport, token, uid)
                if not await _dedicated(transport, token, empty=not active):
                    return QUEUE
                if not _same(saved) or _manual():
                    return CHANGED
                if saved == guest:
                    return ALREADY_ON if active else CHECK_REMOTE
                if active:
                    return PREEXISTING
                attempted = True
                confirmed = await _set_guest(transport, token, True)
                if not confirmed:
                    return CHECK_REMOTE
                if (await _identity(transport, token, uid) != (name, True)
                        or not await _dedicated(transport, token, empty=True)
                        or _manual()):
                    raise ValueError("Could not verify activation")
                if not _same(saved):
                    return CHANGED
                access._save("telegram", _record(token, True))
                if not _same(guest):
                    # A storage failure can leave the original profile intact.
                    # Revert only if it still matches under the setup lock.
                    return await _undo(transport, token, uid, name, saved)
                return ENABLED
        except tg.GuestUsernameRequired:
            return FRAGMENT_REQUIRED
        except asyncio.CancelledError:
            if confirmed:
                await _undo(transport, token, uid, name, saved)
            raise
        except Exception:
            if confirmed:
                return await _undo(transport, token, uid, name, saved)
            # A timeout after the write began is not proof that it failed.
            return CHECK_REMOTE if attempted else UNVERIFIED


async def _disable(token: str, uid: int, saved: dict, public: dict) -> str:
    if saved == public:
        return ALREADY_OFF
    # Stop the reader locally first, including during outages. Never require
    # a queue read or an empty queue to withdraw permission.
    if not _same(saved):
        return CHANGED
    try:
        access._save("telegram", _record(token, False))
        if not _same(public):
            return CHANGED
    except Exception:
        return LOCAL_FAILED
    try:
        async with asyncio.timeout(15), tg._transport() as transport:
            name, active = await _identity(transport, token, uid)
            if not _same(public):
                return CHANGED
            if active and (not await _set_guest(transport, token, False)
                           or await _identity(transport, token, uid) != (name, False)):
                return LOCAL_ONLY
    except Exception:
        return LOCAL_ONLY
    return DISABLED if _same(public) else CHANGED


async def configure(enable: bool) -> str:
    """Call only after owner approval in the private console. No raw diagnostics."""
    if type(enable) is not bool:
        return CONFLICT
    try:
        saved = access._read("telegram")
        token = saved["TELEGRAM_BOT_TOKEN"]
        uid = tg._identity(token)
        public = access._settings("telegram", _record(token, False))
        guest = access._settings("telegram", _record(token, True))
        if saved not in (public, guest) or (enable and _manual()):
            return CONFLICT
    except Exception:
        return NO_PROFILE
    try:
        with access._guard("telegram"):
            if not _same(saved):
                return CHANGED
            if enable:
                return await _enable(token, uid, saved, guest)
            return await _disable(token, uid, saved, public)
    except Busy:
        return BUSY
    except Exception:
        # A transport close or filesystem failure must not expose URLs,
        # credentials, profile names or arbitrary provider messages.
        return CHECK_REMOTE if enable else LOCAL_FAILED
