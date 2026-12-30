"""Windows opt-in for Pip's Telegram and Weir research readers.

Only the scanner calls refresh_social_access(). Each provider owns one
user-bound DPAPI blob. Only the explicit participation options contact Telegram.
"""
from __future__ import annotations

import asyncio
import getpass
import json
import os
from pathlib import Path
import stat
import sys
import warnings
from contextlib import nullcontext

from core.storage import exclusive
from data.local_access import _atomic, _dpapi


_TELEGRAM = "telegram"
_WEIR = "weir"
_MEMBER_DIRECT = "telegram-member-direct-v1"
_FIELDS = {
    _TELEGRAM: ("ENABLE_TELEGRAM_PUBLIC", "ENABLE_TELEGRAM_BOT", "ENABLE_TELEGRAM_GUEST",
                "ENABLE_TELEGRAM_MEMBER", "ENABLE_TELEGRAM_DIRECT", "PIP_GUEST_GENERATION",
                "TELEGRAM_BOT_TOKEN", "TELEGRAM_CONSENT_CONFIRMED", "TELEGRAM_CHAT_IDS"),
    _WEIR: ("ENABLE_WEIR", "WEIR_API_KEY"),
}
_CONFLICTS = {_TELEGRAM: ("ENABLE_TELEGRAM_EXPORT",),
              _WEIR: ("ENABLE_X_SOCIAL", "ENABLE_X_EXPORT")}
_MAX_BLOB = 16_384
# Only values installed by this process can be removed on disconnect.
_managed: dict[str, dict[str, str]] = {}


def _file(provider: str) -> Path:
    if os.name != "nt" or provider not in _FIELDS:
        raise ValueError("Windows profile required")
    base = Path(os.environ["LOCALAPPDATA"])
    if not base.is_absolute() or str(base).startswith(("\\\\", "//")) or ".." in base.parts:
        raise ValueError("Use a local Windows profile")
    if sys.platform == "win32":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(base.anchor) != 3:  # DRIVE_FIXED
            raise ValueError("Use a local Windows profile")
    f = base / "PipMarketLabSocial" / (provider + ".dpapi")
    for path in (*reversed(f.parents), f):
        try:
            entry = path.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(entry.st_mode)
                or getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or (path == f and (not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1))
                or (path != f and not stat.S_ISDIR(entry.st_mode))):
            raise ValueError("Unsafe settings location")
    return f


def _settings(provider: str, record: object) -> dict[str, str]:
    """Translate a narrowly typed, provider-bound record to known reader inputs."""
    if not isinstance(record, dict) or set(record) != {"mode", "access", "groups"}:
        raise ValueError("Invalid social settings")
    mode, key, groups = record["mode"], record["access"], record["groups"]
    if not all(type(s) is str and s.isascii() and s.isprintable() and len(s) <= 300
               for s in (mode, key, groups)):
        raise ValueError("Invalid social settings")
    if provider == _WEIR:
        from data.weir import valid_weir_key
        if mode != "weir-free-v1" or groups or not valid_weir_key(key):
            raise ValueError("Expected a dedicated Weir access key")
        return {"ENABLE_WEIR": "true", "WEIR_API_KEY": key}
    if provider != _TELEGRAM:
        raise ValueError("Unknown service")
    from data.tg_stream import _CHAT, _MAX_CHATS, _identity
    _identity(key)
    result = {"ENABLE_TELEGRAM_PUBLIC": "true", "TELEGRAM_BOT_TOKEN": key}
    if mode == "telegram-public-v1" and not groups:
        return result
    if mode in ("telegram-guest-v1", "telegram-member-v1", _MEMBER_DIRECT) and not groups:
        flag = "ENABLE_TELEGRAM_GUEST" if mode == "telegram-guest-v1" else "ENABLE_TELEGRAM_MEMBER"
        if mode == _MEMBER_DIRECT:
            result["ENABLE_TELEGRAM_DIRECT"] = "true"
        return {**result, "ENABLE_TELEGRAM_BOT": "true", flag: "true",
                "TELEGRAM_CONSENT_CONFIRMED": "true"}
    ids = [part.strip() for part in groups.split(",")]
    if (mode != "telegram-consent-v1" or not 1 <= len(ids) <= _MAX_CHATS
            or len(set(ids)) != len(ids)
            or not all(_CHAT.fullmatch(x) and abs(int(x)) < 2**52 for x in ids)):
        raise ValueError("Expected one to five unique public group IDs")
    return {**result, "ENABLE_TELEGRAM_BOT": "true",
            "TELEGRAM_CONSENT_CONFIRMED": "true", "TELEGRAM_CHAT_IDS": ",".join(ids)}


def _encode(record: dict) -> bytes:
    return json.dumps(record, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii")


def _sealed(provider: str, record: dict) -> bytes:
    _settings(provider, record)
    plain = _encode(record)
    sealed = _dpapi(plain)
    if (not isinstance(sealed, bytes) or not 0 < len(sealed) <= _MAX_BLOB
            or sealed == plain or _dpapi(sealed, decrypt=True) != plain):
        raise ValueError("Protected data failed verification")
    return sealed


def _save(provider: str, record: dict):
    _atomic(_file(provider), _sealed(provider, record))


def _read(provider: str, *, generation: bool = False) -> dict[str, str]:
    f = _file(provider)
    with f.open("rb") as handle:
        sealed = handle.read(_MAX_BLOB + 1)
    if not 0 < len(sealed) <= _MAX_BLOB:
        raise ValueError("Invalid protected data")
    plain = _dpapi(sealed, decrypt=True)
    record = json.loads(plain.decode("ascii"))
    if _encode(record) != plain:
        raise ValueError("Unexpected settings format")
    settings = _settings(provider, record)
    if generation and any(settings.get(k) == "true" for k in
                          ("ENABLE_TELEGRAM_GUEST", "ENABLE_TELEGRAM_MEMBER")):
        # Windows creates fresh ciphertext for each opt-in, including when
        # the same bot is disabled then restored between consecutive scans.
        from data.tg_stream import _tag
        settings["PIP_GUEST_GENERATION"] = _tag("guest-saved", sealed.hex())
    return settings


def _refresh(provider: str):
    env = os.environ
    old = _managed.get(provider, {})
    changed = any(env.get(field) != value for field, value in old.items())
    external = any(field not in old and env.get(field, "").strip() for field in _FIELDS[provider])
    conflict = any(env.get(field, "").strip().lower() == "true" for field in _CONFLICTS[provider])
    new = {}
    if not (changed or external or conflict):
        try:
            new = _read(provider, generation=True)
        except Exception:
            # Missing, tampered or unavailable storage disables this reader.
            # Diagnostics must not contain paths, parser details or secrets.
            pass
    if old == new:
        return
    for field, value in old.items():
        if env.get(field) == value:
            env.pop(field, None)
    _managed.pop(provider, None)
    if new:
        env.update(new)
        _managed[provider] = new


def refresh_social_access() -> None:
    """Run once per scanner cycle. Explicit configuration always has priority."""
    if os.name == "nt":
        for provider in _FIELDS:
            _refresh(provider)


def _ask(label: str) -> str:
    # Hide all fields, even the menu, so a misdirected paste is never echoed.
    if (os.name != "nt" or sys.stdin is not sys.__stdin__
            or not all(s and s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr))):
        raise ValueError("A private local console is required")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(label + "  > ")


def _guard(provider: str):
    if provider != _TELEGRAM:
        return nullcontext()
    return exclusive(_file(provider).with_suffix(".setup.lock"))


def _guest_active(provider: str) -> bool:
    if provider != _TELEGRAM:
        return False
    try:
        return _read(provider).get("ENABLE_TELEGRAM_GUEST") == "true"
    except FileNotFoundError:
        return False
    except Exception:
        print("Could not check the old settings. Check Guest Mode in BotFather.")
        return False


def _participation_menu(choice: str) -> None:
    from data import tg_guest_setup, tg_member_setup
    # Choose the correct stop or guide without changing Telegram settings.
    # Each configuration function checks the saved profile again under lock.
    guest = choice in ("8", "9") and _guest_active(_TELEGRAM)
    if choice == "9":
        if guest:
            from data.tg_guest import instructions
            print(asyncio.run(instructions()))
        else:
            print(asyncio.run(tg_member_setup.instructions()))
        return
    if choice == "M":
        print("Check token-linked public groups using your dedicated privacy-enabled bot.")
        print("A moderator must add the bot as a regular member. No admin rights.")
        print("Only after verification can Pip acknowledge the bot's queue. Telegram may")
        print("deliver private or unrelated messages. Pip discards them. Only voluntary")
        print("public commands can contribute to signals used in real trades.")
        print("Use no webhook or other reader. Pip never joins or posts. Use 9 for details.")
        confirm = "MEMBER"
    elif choice == "D":
        print("Add direct opt-ins to the saved M profile. Use a dedicated bot only.")
        print("Pip can check its private inbox even when no groups have added the bot.")
        print("Polling can clear the entire queue, including pending and private updates.")
        print("Pip discards unrelated messages immediately. It never sends or joins.")
        print("Only explicit original submissions can affect real trades. Use option 9")
        print("for the consent notice and withdrawal command. Use U to undo D.")
        confirm = "DIRECT"
    elif choice == "U":
        print("Stop direct opt-ins. Public group opt-ins will continue under M.")
        print("An active group reader can still clear updates and discards private messages.")
        print("Use 8 instead to stop both. Requests in progress may finish.")
        confirm = "UNDO"
    elif choice == "7":
        print("This uses the saved dedicated Telegram bot and enables Guest Mode on Telegram.")
        print("Telegram may require a Fragment username. Pip never buys one or switches modes.")
        print("Anyone can mention the bot, including in private chats. Pip discards private")
        print("and unrelated messages and counts explicit opt-ins in public discussions only.")
        print("Polling acknowledges the bot's queue. Use no other poller or webhook.")
        print("These aggregate signals can affect real trades. Nothing is posted or joined.")
        print("Use 9 for the participant notice and withdrawal instructions.")
        confirm = "GUEST"
    elif choice == "8":
        if guest:
            print("Stop local guest checks and ask Telegram to disable Guest Mode on this bot.")
        else:
            print("Stop public group and direct opt-ins locally. Telegram settings stay unchanged.")
        print("Public counts remain available. Requests in progress may finish.")
        confirm = "OFF"
    else:
        return
    if _ask("Type " + confirm + " to confirm") != confirm:
        print("Cancelled. No changes made.")
        return
    if choice == "D":
        def warn(count):
            print("Pending bot updates before activation", count)
            print("The scanner can clear these on its next poll. Old messages cannot count.")
        print(asyncio.run(tg_member_setup.configure_direct(True, on_pending=warn)))
        return
    if choice == "U":
        print(asyncio.run(tg_member_setup.configure_direct(False)))
        return
    target = tg_guest_setup if choice == "7" or guest else tg_member_setup
    print(asyncio.run(target.configure(choice != "8")))


def _connect(choice: str):
    groups = ""
    if choice in ("1", "2"):
        provider = _TELEGRAM
        mode = "telegram-public-v1"
        print("\nUse a new, dedicated Telegram bot created through @BotFather.")
        print("Keep privacy mode on. Never grant admin rights. Public lookup checks")
        print("Telegram channel details for token links. It cannot read post history.")
        if choice == "2":
            mode = "telegram-consent-v1"
            print("\nThis also polls and acknowledges the bot's update queue.")
            print("Use a dedicated bot with no webhook or other polling app.")
            print("Only use public groups with permission and informed participants.")
            print("Only /pipshare@YourBot commands contribute to the rolling sample.")
            print("Members can opt out with /pipforget@YourBot. See docs/FREE_SOCIAL.md.")
            if _ask("Type CONSENT to confirm permission and informed opt-in") != "CONSENT":
                return False
            print("If you don't know any groups, press Enter now. Choose 1 at the menu instead.")
            groups = _ask("Enter 1 to 5 negative numeric group IDs, separated by commas")
            if not groups:
                return False
        key = _ask("Enter only the dedicated BotFather token")
    elif choice == "3":
        provider, mode = _WEIR, "weir-free-v1"
        print("\nWeir is an independent provider at https://weirapp.io, unlicensed by X.")
        print("Coverage may be incomplete. Both live and test keys use credits.")
        print("Use a personal, unshared workspace with free credits only, no card,")
        print("billing, purchased packs or referral credits. Never add funds.")
        print("Pip checks usage before searches. Billing can change between requests.")
        if _ask("Type FREE to confirm these conditions and read:x scope only") != "FREE":
            return False
        key = _ask("Enter only the dedicated Weir read:x key")
    else:
        return False
    if not key:
        return False
    record = {"mode": mode, "access": key, "groups": groups}
    try:
        _settings(provider, record)
    except ValueError:
        if provider == _TELEGRAM:
            print("Check the dedicated bot token and any group IDs. Use numeric IDs only.")
        else:
            print("Check the Weir key format. Keep all other credentials private.")
        return False
    print("Saving replaces this provider's local settings. Scans may use them")
    print("starting next cycle. No account or online permissions are checked here.")
    if _ask("Type SAVE to confirm") != "SAVE":
        return False
    # Failed protection must leave no local profile or lock on first setup.
    sealed = _sealed(provider, record)
    with _guard(provider):
        if _guest_active(provider):
            print("Use option 8 to turn off Guest Mode before replacing this bot.")
            return False
        _atomic(_file(provider), sealed)
    print("Saved for this Windows user. Check the scanner after its next cycle.")
    return True


def _forget(provider: str) -> bool:
    label = "Telegram" if provider == _TELEGRAM else "Weir"
    if _ask("Type REMOVE to forget the saved " + label + " settings") != "REMOVE":
        return False
    with _guard(provider):
        if _guest_active(provider):
            print("Use option 8 to turn off Guest Mode before forgetting this bot.")
            return False
        _file(provider).unlink(missing_ok=True)
    print("Local settings removed. Existing requests may finish. Manual settings")
    print("remain independent. Revoke the key at the provider to end access there.")
    return True


def _local_status(provider: str) -> str:
    try:
        return "saved" if _file(provider).is_file() else "none"
    except (KeyError, ValueError, OSError):
        return "unavailable"


def _limit() -> bool:
    from data.free_limit import cap, set_cap
    print("Current free Weir credit limit per UTC day", cap())
    print("Choose 0 to pause new X searches. 25 or 50 allows occasional searches.")
    print("These settings apply to this installation. Paid and mixed balances are rejected.")
    value = _ask("Free credits per UTC day (0, 25, 50)")
    if value not in ("0", "25", "50") or _ask("Type SAVE to confirm") != "SAVE":
        return False
    set_cap(int(value))
    print("Saved. The next scanner cycle will use this limit.")
    return True


def setup_console() -> int:
    """Manual interactive setup only. Avoid printing exception details or secrets."""
    if os.name != "nt":
        print("This setup requires a private Windows console.")
        return 1
    print("Pip  /  Optional social research")
    print("Use a private screen. Every answer stays hidden, including menu choices.")
    print("Press Enter with no text to cancel. Keep secrets out of chat and logs.")
    print("Never enter wallet words, a personal login or an exchange key.")
    print("The Windows profile protects saved keys. Other apps under this user")
    print("can still read them. Explicit provider settings can override this setup.")
    try:
        while True:
            print("\nSaved locally   Telegram", _local_status(_TELEGRAM),
                  "  /  Weir", _local_status(_WEIR))
            print("1   Telegram public channel sizes (no groups needed)")
            print("2   Advanced Telegram posts (only if you manage consenting groups)")
            print("3   Weir occasional public X samples on free credits only")
            print("4   Forget Telegram settings")
            print("5   Forget Weir settings")
            print("6   Set the daily limit for free Weir searches")
            print("M   Free opt-ins in public groups that add this bot (online check)")
            print("D   Add direct opt-ins to M without a group invite (online check)")
            print("U   Undo D and keep M")
            print("7   Enable Telegram Guest Mode (may require a Fragment username)")
            print("8   Stop M, D or 7 and return to public counts (Guest Mode also changes online)")
            print("9   Show the participation guide and bot name privately (online)")
            print("X   Close")
            choice = _ask("Choose M, D, U, 1 to 9 or X, then press Enter").upper()
            if not choice or choice == "X":
                return 0
            if choice in ("M", "D", "U", "7", "8", "9"):
                _participation_menu(choice)
                continue
            if choice == "6":
                changed = _limit()
            elif choice in ("4", "5"):
                changed = _forget(_TELEGRAM if choice == "4" else _WEIR)
            elif choice in ("1", "2", "3"):
                changed = _connect(choice)
            else:
                print("Unknown option. Choose a listed number or letter.")
                continue
            if not changed:
                print("Cancelled. No change made.")
    except (KeyboardInterrupt, EOFError):
        print("\nSetup closed.")
        return 0
    except Exception:
        print("Could not complete this action. Check the private console, format")
        print("and Windows profile. No secret values were printed.")
        return 1


if __name__ == "__main__":
    raise SystemExit(setup_console())
