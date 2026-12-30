"""Display-only token profile discovery. No requests, permissions or ballots."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_X = re.compile(r"/(?:[a-zA-Z0-9_]{1,15}(?:/status/[0-9]{1,20})?|i/communities/[0-9]{1,20})")
_TG = re.compile(r"/[a-zA-Z][a-zA-Z0-9_]{3,31}")
_RESERVED = frozenset({"login", "logout", "settings", "intent", "search", "explore", "compose",
                       "home", "share", "joinchat", "addstickers", "proxy", "socks", "iv", "bot",
                       "addlist", "contact", "privacy", "hashtag", "signup", "messages", "admin",
                       "addemoji", "addstyle", "addtheme", "auction", "auth", "boost", "call",
                       "confirmphone", "giftcode", "invoice", "nft", "setlanguage", "web",
                       "resolve", "privatepost", "publicpost"})


def token_links(rows: object) -> dict[str, str]:
    """Allow canonical public profiles only. Discard invitations and redirects."""
    found: dict[str, set[str]] = {"x_link": set(), "tg_link": set()}
    handles = {}
    for item in rows[:20] if isinstance(rows, list) else ():
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if (not isinstance(url, str) or not 1 <= len(url) <= 350 or not url.isascii()
                or not url.isprintable() or not url.startswith("https://") or "\\" in url):
            continue
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        host, path = parts.netloc.lower(), parts.path.removesuffix("/")
        if path.lstrip("/").partition("/")[0].lower() in _RESERVED:
            continue
        if (item.get("type") in ("twitter", "x") and _X.fullmatch(path)
                and host in {"twitter.com", "www.twitter.com", "x.com", "www.x.com"}):
            found["x_link"].add("https://x.com" + path)
        if (item.get("type") == "telegram" and _TG.fullmatch(path)
                and host in {"t.me", "telegram.me"} and not path.lower().endswith("bot")):
            # Telegram handles are case insensitive. Preserve display spelling.
            handles.setdefault(path.lower(), "https://t.me" + path)
    found["tg_link"].update(handles.values())
    return {key: next(iter(values)) if len(values) == 1 else "" for key, values in found.items()}
