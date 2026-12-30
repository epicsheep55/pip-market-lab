"""Local, owner-approved public group and optional direct bot contributions.

Activation checks bot identity and queue metadata. No method here reads the
queue, joins groups, posts, or changes any setting on Telegram. Deactivation
does not contact Telegram even when the connection or profile is in trouble.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Callable

from core.storage import Busy
from data import social_access as access
from data import tg_stream as tg
from data.tg_guest_setup import _dedicated, _manual, _same


ENABLED = ("Public group opt-ins enabled. Pip checks memberships next scan. A moderator "
           "must add the bot as a regular member before contributions can count.")
DISABLED = "Group and direct opt-ins stopped locally. Pip will use public counts only next scan."
ALREADY_ON = "Group opt-ins already enabled. Bot privacy and connection verified."
ALREADY_OFF = "Group opt-ins already off. Public counts remain available."
NO_PROFILE = "Save a dedicated bot for public counts with option 1 first."
CONFLICT = "Use the public counts profile only. Check other Telegram modes and manual settings."
CHANGED = "The saved Telegram settings changed. Check the active profile before retrying."
BUSY = "Another Telegram setup is active. Close it before retrying."
UNVERIFIED = ("Could not verify the bot. Check the connection and allow groups. Keep privacy "
              "on, and Guest Mode, business and the main web app off.")
QUEUE = "Use a dedicated bot without a webhook or pending updates. The queue was left untouched."
LOCAL_FAILED = "Could not confirm the saved settings. Check the profile and use 8 to stop opt-ins."
ROLLED_BACK = "Could not complete setup. Public counts only are verified."
NO_GUIDE = "Could not verify the saved group bot. Check its connection and privacy settings."
DIRECT_ENABLED = ("Direct opt-ins enabled alongside public groups. Pip can check this dedicated "
                  "inbox next scan. Use 9 to read the notice before inviting contributions.")
DIRECT_DISABLED = "Direct opt-ins stopped locally. Public group opt-ins continue under M."
DIRECT_ALREADY_ON = "Direct and group opt-ins already enabled. Bot privacy and connection verified."
DIRECT_ALREADY_OFF = "Direct opt-ins already off. Public group opt-ins continue under M."
DIRECT_CONFLICT = "Use a saved M profile with no manual Telegram overrides. Check options M and 8."
DIRECT_ACTIVE = "Both group and direct opt-ins are enabled. Use U for groups only or 8 to stop both."
DIRECT_ROLLBACK = "Could not complete setup. The saved group-only opt-in profile is verified."
DIRECT_QUEUE = "Could not verify this dedicated bot's queue. Check its webhook. No changes made."
DIRECT_CANCELLED = "Direct opt-in setup cancelled. The queue was left untouched."


def _record(token: str, enable: bool) -> dict:
    return {"mode": "telegram-member-v1" if enable else "telegram-public-v1",
            "access": token, "groups": ""}


def _direct_record(token: str) -> dict:
    return {"mode": access._MEMBER_DIRECT, "access": token, "groups": ""}


async def _identity(transport, token: str, uid: int) -> str:
    me = await tg._api(transport, token, "getMe")
    if (not isinstance(me, dict) or me.get("is_bot") is not True
            or type(me.get("id")) is not int or me["id"] != uid
            or not isinstance(me.get("username"), str)
            or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", me["username"])
            or me.get("can_join_groups") is not True
            or me.get("can_read_all_group_messages") is not False
            or me.get("has_main_web_app") is not False
            or me.get("can_connect_to_business") is not False
            or me.get("supports_guest_queries") is not False):
        raise ValueError("Unverified bot")
    return me["username"]


def _store(enable: bool, lower: dict, higher: dict, *, direct: bool) -> str:
    """Verify an atomic replacement. Never undo a withdrawal or another profile."""
    previous = access._settings("telegram", lower)
    expanded = access._settings("telegram", higher)
    activated = DIRECT_ENABLED if direct else ENABLED
    stopped = DIRECT_DISABLED if direct else DISABLED
    try:
        access._save("telegram", higher if enable else lower)
        if _same(expanded if enable else previous):
            return activated if enable else stopped
    except Exception:
        pass
    if enable:
        try:
            # A write can succeed before its caller sees an exception. Restore
            # only this same bot's expected opt-in, under the setup lock.
            if _same(expanded):
                access._save("telegram", lower)
            if _same(previous):
                return DIRECT_ROLLBACK if direct else ROLLED_BACK
        except Exception:
            pass
    elif _same(previous):
        return stopped
    return LOCAL_FAILED


async def configure(enable: bool) -> str:
    """Use only after explicit approval. Do not expose raw transport failures."""
    return await _configure(enable, direct=False)


async def configure_direct(enable: bool, *, on_pending: Callable[[int], bool | None] | None = None) -> str:
    """Expand an existing M profile or return to it, after explicit approval.

    A synchronous observer may warn about a positive queue count and cancel
    before the local write by returning False. It receives no other bot data.
    """
    return await _configure(enable, direct=True, on_pending=on_pending)


async def _configure(enable: bool, *, direct: bool, on_pending=None) -> str:
    # M can add group permission to a public profile. D can only expand
    # an existing M profile. Option 8 can always stop both at once.
    conflict = DIRECT_CONFLICT if direct else CONFLICT
    if type(enable) is not bool:
        return conflict
    try:
        saved = access._read("telegram")
        token = saved["TELEGRAM_BOT_TOKEN"]
        uid = tg._identity(token)
        group_record, combined_record = _record(token, True), _direct_record(token)
        lower, higher = ((group_record, combined_record) if direct else
                         (_record(token, False), group_record))
        previous = access._settings("telegram", lower)
        expanded = access._settings("telegram", higher)
        combined = expanded if direct else access._settings("telegram", combined_record)
        if saved not in (previous, expanded, combined) or (enable and _manual()):
            return conflict
    except Exception:
        return NO_PROFILE
    try:
        with access._guard("telegram"):
            if not _same(saved):
                return CHANGED
            if not enable:
                if saved == previous:
                    return DIRECT_ALREADY_OFF if direct else ALREADY_OFF
                return _store(False, lower, higher, direct=direct)
            if not direct and saved == combined:
                return DIRECT_ACTIVE
            pending = 0
            try:
                async with asyncio.timeout(12), tg._transport() as transport:
                    await _identity(transport, token, uid)
                    if direct:
                        # This bot is already configured for group polling. A
                        # pending update need not be read or cleared by setup.
                        hook = await tg._api(transport, token, "getWebhookInfo")
                        if (not isinstance(hook, dict) or hook.get("url") != ""
                                or type(hook.get("pending_update_count")) is not int
                                or hook["pending_update_count"] < 0):
                            return DIRECT_QUEUE
                        pending = hook["pending_update_count"]
                    elif not await _dedicated(transport, token, empty=saved == previous):
                        return QUEUE
            except Exception:
                return UNVERIFIED
            if (direct and saved == previous and pending and on_pending is not None
                    and on_pending(pending) is False):
                return DIRECT_CANCELLED
            if not _same(saved) or _manual():
                return CHANGED
            if saved == expanded:
                return DIRECT_ALREADY_ON if direct else ALREADY_ON
            return _store(True, lower, higher, direct=direct)
    except Busy:
        return BUSY
    except Exception:
        return LOCAL_FAILED


def _recent_mints(status, now: float, *, bot: str = "") -> str:
    """Owner-only guide from recent public mints. Never prefill a person's consent."""
    from agents.common import fresh
    from data.tg_direct_window import _valid

    if bot != "" and (type(bot) is not str or not re.fullmatch(r"@[A-Za-z0-9_]{5,32}", bot)):
        return ""
    if (not isinstance(status, dict) or status.get("mode") != "live" or status.get("paper") is not False
            or status.get("phase") != "watching" or not fresh(status.get("at"), now, 60)
            or type(status.get("cycle")) is not int or not isinstance(status.get("scans"), list)
            or not 1 <= len(status["scans"]) <= 6):
        return ""
    mints = []
    for row in status["scans"]:
        if (not isinstance(row, dict) or row.get("source") != "live" or row.get("roster") != "flip12-v1"
                or type(row.get("cycle")) is not int or row["cycle"] != status["cycle"]
                or not fresh(row.get("at"), now, 60) or row["at"] > status["at"]
                or row.get("tg_source") != "Direct opt-ins" or not _valid(row.get("mint"))):
            continue
        sample = row.get("tg_window")
        if (type(sample) is dict and set(sample) == {"seconds", "previous", "current"}
                and all(type(n) is int and n >= 0 for n in sample.values())
                and 0 < sample["seconds"] <= 600 and sample["previous"] + sample["current"] <= 1000
                and (sample["seconds"] > 300 or sample["previous"] == 0)
                and row["mint"] not in mints):
            mints.append(row["mint"])
    if not mints:
        return ""
    header = ("\nMost recent public token addresses eligible for direct opt-ins"
              "\nTracking can change. Verify the token independently. Never send funds to these addresses.\n")
    if not bot:
        return header + "\n".join(mints[:3]) + "\n"
    # Each example is deliberately invalid until the participant personally
    # opts in and adds an original comment. No URL, clipboard or bot action.
    return (header + "\nPrivate command formats only. Read the notice first. A participant must\n"
            "choose whether to type the consent words and add their own observation.\n"
            "Remove both placeholders including the angle brackets.\n"
            + "\n".join(f"/pipshare{bot} <consent> {mint} <comment>" for mint in mints[:3]) + "\n")


def _mint_guide(bot: str) -> str:
    from pathlib import Path
    from time import time
    from core.storage import read

    file = Path(__file__).resolve().parents[1] / "runtime" / "mainnet" / "status.json"
    try:
        if file.resolve() == file and file.is_file() and file.stat().st_size <= 2_000_000:
            return _recent_mints(read(file), time(), bot=bot)
    except (OSError, ValueError, RuntimeError):
        pass
    return ""


async def instructions() -> str:
    """Display just the checked public bot name on the local owner's console."""
    try:
        saved = access._read("telegram")
        token = saved["TELEGRAM_BOT_TOKEN"]
        uid = tg._identity(token)
        direct = saved == access._settings("telegram", _direct_record(token))
        if not direct and saved not in [access._settings("telegram", _record(token, flag))
                                        for flag in (False, True)]:
            return NO_GUIDE
        async with asyncio.timeout(6), tg._transport() as transport:
            name = "@" + await _identity(transport, token, uid)
            if direct and not await _dedicated(transport, token, empty=False):
                return NO_GUIDE
        if not _same(saved):
            return NO_GUIDE
    except Exception:
        return NO_GUIDE
    status = "Enabled locally" if saved.get("ENABLE_TELEGRAM_MEMBER") == "true" else "Off"
    if direct:
        guide = _mint_guide(name) or (
            "\nNo fresh direct token list is available. Check that Pip has finished\n"
            "a live review, then choose 9 again. Never send funds to token addresses.\n")
        return f"""
Public group and direct opt-ins   {status}

For the owner
Polling can clear this dedicated bot's entire queue. Pip immediately
discards unrelated messages. It never joins groups or sends replies.
Share this notice with willing participants before they opt in.

For voluntary contributors
Each submission gives permission for that one message to influence
automated trades with real money. Pip checks original authors and activity
for a tracked Solana token over ten minutes. In memory it keeps the token
address, timestamp and temporary keyed fingerprints to check repeated words
and withdrawals. Public group submissions also have a group reference.
Pip does not save message text. Aggregate votes remain. Telegram and groups
may retain messages. Never include private details, keys or passwords.

To contribute voluntarily, send a new message privately to {name} or in
an enrolled public group. The group sample takes priority when enrolled.
Pip never combines the two samples. Only submissions for currently tracked
tokens are eligible. A positive Telegram vote requires ten independent
contributors plus growth and spam checks. Do not forward, reply or send
a test. Use the exact Solana token address and your own original comment.
Use one line of plain text with at least two different words and four
letters in the comment. Leave out links, usernames and other addresses.
Use the consent words below only if you freely agree to this use.
/pipshare{name} I consent to live trading analysis <mint> <comment>

To withdraw all your current contributions from both samples, send this
separate command privately to {name} or in an enrolled public group.
/pipforget{name}
This excludes submissions from the same second. To opt back in, send a
new contribution later.
Withdrawal cannot reverse trades, stored decisions or Telegram posts.
Edits can only remove a submission. The bot does not send confirmations.
{guide}
"""
    return f"""
Public group opt-ins   {status}

For group moderators
Only a moderator who wants to participate should add {name} to a public
discussion linked to a token. Add it as a regular member without admin
rights. Keep privacy mode on. Pip verifies the link and membership. The bot
never joins on its own or replies. Share this notice before anyone opts in.

For voluntary contributors
Your public submission can influence automated trades with real money.
Pip compares original authors and activity for this token over ten minutes.
It holds timestamps, the token address, a group reference and temporary
fingerprints in memory to check repeated wording and withdrawals. Pip does
not save message text. Aggregate votes remain. Telegram and the public
group may keep your posts. Do not include personal information.

If you choose to contribute, send one new standalone public group message.
Use the exact Solana token address and a comment in your own words.
Do not send test posts. Replace both placeholders before sending.
/pipshare{name} I consent to live trading analysis <mint> <comment>

To withdraw your active contributions, send a separate command in the group.
/pipforget{name}
This excludes submissions from the same second. To opt back in, send a
new contribution later.
Withdrawal cannot reverse trades, saved decisions or posts on Telegram.
"""
