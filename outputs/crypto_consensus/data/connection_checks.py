"""No-charge, read-only authentication checks. No post searches or update polling."""
from __future__ import annotations

import asyncio
import json
import os
import time
from weakref import WeakKeyDictionary

import httpx

from data import tg_stream, weir

_cache = WeakKeyDictionary()


def _on(key):
    return os.getenv(key, "").strip().lower() == "true"


async def _telegram() -> str:
    key = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    try:
        expected = tg_stream._identity(key)
        async with asyncio.timeout(5), tg_stream._transport() as transport:
            info = await tg_stream._api(transport, key, "getMe")
        if (not isinstance(info, dict) or info.get("is_bot") is not True
                or type(info.get("id")) is not int or info["id"] != expected):
            return "Bot identity not verified"
        if _on("ENABLE_TELEGRAM_DIRECT") and not _on("ENABLE_TELEGRAM_MEMBER"):
            return "Member mode or privacy unverified"
        if _on("ENABLE_TELEGRAM_MEMBER"):
            if (_on("ENABLE_TELEGRAM_GUEST") or info.get("supports_guest_queries") is not False
                    or info.get("can_join_groups") is not True
                    or info.get("can_read_all_group_messages") is not False
                    or info.get("has_main_web_app") is not False
                    or info.get("can_connect_to_business") is not False):
                return "Member mode or privacy unverified"
            return "Bot verified · public sizes and member opt-ins"
        if _on("ENABLE_TELEGRAM_GUEST"):
            if (info.get("supports_guest_queries") is not True
                    or info.get("can_read_all_group_messages") is not False
                    or info.get("has_main_web_app") is not False
                    or info.get("can_connect_to_business") is not False):
                return "Guest Mode or privacy unverified"
            return "Bot verified · public sizes and guest opt-ins"
        return ("Bot verified · public sizes and opt-in groups" if _on("ENABLE_TELEGRAM_BOT")
                else "Bot verified · public channel sizes only")
    except tg_stream.TelegramUnavailable as exc:
        return exc.status
    except Exception:
        return "Bot check unavailable"


async def _weir(client: httpx.AsyncClient) -> str:
    try:
        key = weir._configuration()
        async with asyncio.timeout(5):
            # Inspect the key with its issuer only. Never report IDs or arbitrary scopes.
            async with client.stream("GET", "https://api.weirapp.io/v1/whoami", timeout=3.5,
                                     headers={"Authorization": "Bearer " + key,
                                              "Cache-Control": "no-store", "Accept-Encoding": "identity"},
                                     follow_redirects=False, auth=None) as r:
                if r.status_code in (401, 403):
                    return "Weir key rejected"
                if r.status_code == 429:
                    return "Weir rate limited"
                if r.status_code != 200 or r.headers.get("content-encoding", "identity").lower() != "identity":
                    return "Weir identity unavailable"
                # Both read-only endpoints may omit billing headers. Reject
                # any reported debit before making another request.
                if r.headers.get("x-credits-charged", "0") != "0":
                    return "Free identity check unavailable"
                identity_left = r.headers.get("x-credits-remaining")
                buf = bytearray()
                async for chunk in r.aiter_bytes(8192):
                    buf.extend(chunk)
                    if len(buf) > 32_768:
                        return "Weir identity unavailable"
                scopes = json.loads(buf, object_pairs_hook=weir._unique)["data"]["scopes"]
                if not isinstance(scopes, list) or not ("read:x" in scopes or "read:social" in scopes):
                    return "Weir needs X read permission"
            data, _, headers = await weir._fetch(client, weir._Gate(), key)
            if headers.get("x-credits-charged", "0") != "0":
                return "Free usage check unavailable"
            left, _ = weir._allowance(data, time.time())
            if (headers.get("x-credits-remaining", str(left)) != str(left)
                    or identity_left not in (None, str(left))):
                return "Free usage check unavailable"
            message = f"Weir verified · {left:,} free credits at last check"
            if set(scopes) - {"read:x", "usage:read"}:
                message += " · narrower read:x key recommended"
            return message
    except weir.WeirUnavailable as exc:
        return exc.status
    except Exception:
        return "Weir identity unavailable"


async def connection_checks(client: httpx.AsyncClient) -> dict[str, str]:
    """Recheck at most every ten minutes unless the selected key or mode changes."""
    fields = ("ENABLE_WEIR", "WEIR_API_KEY", "ENABLE_X_SOCIAL", "ENABLE_X_EXPORT",
              "TELEGRAM_BOT_TOKEN", "ENABLE_TELEGRAM_PUBLIC", "ENABLE_TELEGRAM_BOT",
              "ENABLE_TELEGRAM_GUEST", "ENABLE_TELEGRAM_MEMBER", "ENABLE_TELEGRAM_DIRECT")
    if not any(_on(k) for k in ("ENABLE_WEIR", "ENABLE_TELEGRAM_PUBLIC", "ENABLE_TELEGRAM_BOT")):
        return {}
    identity = tg_stream._tag("readers", "\0".join(os.getenv(k, "") for k in fields))
    previous = _cache.get(client)
    if previous and previous[0] == identity and time.monotonic() < previous[1]:
        return dict(previous[2])
    jobs = {}
    if _on("ENABLE_TELEGRAM_PUBLIC") or _on("ENABLE_TELEGRAM_BOT"):
        jobs["Channel sizes"] = _telegram()
    if _on("ENABLE_WEIR"):
        jobs["X connection"] = _weir(client)
    status = dict(zip(jobs, await asyncio.gather(*jobs.values())))
    _cache[client] = identity, time.monotonic() + 600, dict(status)
    return status


async def check_local():
    from data.social_access import refresh_social_access
    refresh_social_access()
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        rows = await connection_checks(client)
    if not rows:
        print("No protected social connections found. Run Connect Social first.")
    for label, status in rows.items():
        print(label, "·", status)
    print("No searches or trades requested.")


if __name__ == "__main__":
    try:
        asyncio.run(check_local())
    except Exception:
        print("Connection checks unavailable. No credentials printed.")
        raise SystemExit(1) from None
