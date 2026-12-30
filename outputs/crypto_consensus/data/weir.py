"""Occasional public X samples through Weir, disabled unless explicitly selected.

A dedicated free workspace is essential. Weir cannot bind a request to a single
credit type atomically. Never purchase or share credits on a connected account.
The free check precedes each search, and the response must reconcile. Weir is
an independent provider, not licensed by X. Search coverage is provider-level,
never a census of the network. No raw posts or IDs persist here.

WEIR_DAILY_CREDITS defaults to zero. A deciding search allows two pages of up
to 20 posts, plus a conditional final page for a viable, affordable window.
An early search allows three pages of up to nine posts. Each
page costs one credit plus one per result, with a fixed page size. A page may be
empty even if its predecessor offered a cursor. Unresolved pagination and
missing receipts never provide a partial positive signal.

https://docs.weirapp.io/reference/account/getUsage
https://docs.weirapp.io/reference/x/searchX
https://weirapp.io/blog/twitter-search-api
https://docs.weirapp.io/billing
"""
from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from os import getenv
from time import monotonic, time
from weakref import WeakKeyDictionary

import httpx
from solders.pubkey import Pubkey
from data import weir_quota as quota
from data.social import x_page_possible

_API = "https://api.weirapp.io/v1"
_LIMIT = 25
_MIN_WAIT = quota.MIN_WAIT
_MAX_BYTES = 1_000_000
_CREDITS = "Weir free-only check failed"
_LOW = "Weir free credits low"
_COOL = "Weir free sample cooling down"
_BAD = "Weir result incomplete"
_UNAVAILABLE = "Weir unavailable"
_DISABLED = "Weir daily limit off"
_DAILY = f"Weir daily allowance too low for a {quota.MIN_POSTS}-post sample"
_SPARSE = "Weir result incomplete · too few eligible posts to finish"
_LEDGER = "Weir quota unavailable"
_SAVED = "Search saved · remaining credits for a deciding vote"
WEIR_STATUSES = frozenset({
    _CREDITS, _LOW, _COOL, _BAD, _SPARSE, _UNAVAILABLE, "Weir key rejected",
    "Weir rate limited", "Weir off", "Weir needs a free key", _DISABLED, _DAILY, _LEDGER, _SAVED,
})


class WeirUnavailable(ValueError):
    """Never propagate input, provider, or request details into the agent channel."""

    def __init__(self, status: str):
        self.status = status if status in WEIR_STATUSES else _UNAVAILABLE
        super().__init__(self.status)


@dataclass
class _Gate:
    until: float = 0
    status: str = _COOL

    def reserve(self, delay: float = _MIN_WAIT) -> None:
        self.until = monotonic() + max(_MIN_WAIT, delay)
        self.status = _COOL


# The market client spans all candidates and scans in this process.
_gates: WeakKeyDictionary[httpx.AsyncClient, _Gate] = WeakKeyDictionary()


def _check(condition: object, status: str = _BAD) -> None:
    if not condition:
        raise WeirUnavailable(status)


def _unique(items):
    doc = dict(items)
    _check(len(doc) == len(items))
    return doc


def _stamp(value) -> float:
    _check(isinstance(value, str) and len(value) <= 40)
    dt = datetime.fromisoformat(value)
    _check(dt.tzinfo is not None)
    return dt.timestamp()


def _next_month(now: float) -> float:
    first = datetime.fromtimestamp(now, UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0)
    return (first + timedelta(days=32)).replace(day=1).timestamp()


def _allowance(data, now: float) -> tuple[int, float]:
    """Reject ambiguous, promotional, mixed, paid, paused or reserved balances."""
    _check(isinstance(data, dict) and set(data) == {
        "tier", "balance", "reserved", "available", "freeGrant",
        "referralCredits", "spendingPaused",
    }, _CREDITS)
    grant = data["freeGrant"]
    _check(isinstance(grant, dict) and set(grant) == {"granted", "remaining", "resetsAt"}
           and data["tier"] == "free" and data["spendingPaused"] is False
           and data["referralCredits"] is None, _CREDITS)
    left = grant["remaining"]
    _check(all(type(n) is int and n >= 0 for n in (
        left, grant["granted"], data["balance"], data["reserved"], data["available"]))
        and data["balance"] == data["available"] == left <= grant["granted"] <= 5000
        and data["reserved"] == 0, _CREDITS)
    reset = _next_month(now)
    _check(_stamp(grant["resetsAt"]) == reset and reset - now >= 30, _CREDITS)
    _check(left >= _LIMIT + 1, _LOW)
    return left, reset


def _retry(headers: httpx.Headers) -> float:
    value = headers.get("Retry-After", "")
    if re.fullmatch("[0-9]{1,10}", value):
        return int(value)
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is not None:
            return dt.timestamp() - time()
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return _MIN_WAIT


async def _fetch(client: httpx.AsyncClient, gate: _Gate, key: str, body=None):
    """Only the fixed usage and search endpoints. No retries or redirects."""
    search = body is not None
    headers = {
        "Authorization": f"Bearer {key}", "Accept-Encoding": "identity",
        "Accept": "application/json", "Cache-Control": "no-cache, no-store",
    }
    # A cold free balance lookup can take more than two seconds. No retries.
    # All pages share one deadline. A lost receipt holds the reservation.
    slow_search = search and quota.seconds() > quota.DEFAULT_SECONDS
    timeout = httpx.Timeout(2 if search else 3, read=8 if slow_search else 4)
    async with client.stream(
        "POST" if search else "GET", _API + ("/x/search" if search else "/usage"),
        headers=headers, json=body, auth=None, timeout=timeout, follow_redirects=False,
    ) as response:
        h = response.headers
        if response.status_code == 429:
            gate.reserve(max(_retry(h), gate.until - monotonic()))
            raise WeirUnavailable("Weir rate limited")
        if response.status_code == 402:
            raise WeirUnavailable(_LOW)
        if response.status_code in (401, 403):
            raise WeirUnavailable("Weir key rejected")
        _check(response.status_code == 200, _UNAVAILABLE)
        # Do not use a cached snapshot as evidence of today's credit mix.
        date = parsedate_to_datetime(h.get("Date", ""))
        _check(date.tzinfo is not None and -5 <= time() - date.timestamp() <= 30
               and h.get("Age", "0") == "0" and
               h.get("Content-Type", "").split(";")[0].strip().lower() == "application/json"
               and h.get("Content-Encoding", "identity").lower() == "identity"
               and 0 <= int(h.get("Content-Length", "0")) <= _MAX_BYTES)
        buf = bytearray()
        async for chunk in response.aiter_bytes(65536):
            buf.extend(chunk)
            _check(len(buf) <= _MAX_BYTES)
    doc = json.loads(buf, object_pairs_hook=_unique)
    _check(isinstance(doc, dict) and set(doc) == {"data", "meta"})
    meta = doc["meta"]
    _check(isinstance(meta, dict) and isinstance(meta.get("requestId"), str)
           and 0 < len(meta["requestId"]) <= 256)
    return doc["data"], meta, h


def _rows(posts: list, mint: str, end: int) -> list[dict]:
    exact = re.compile(rf"(?<![a-zA-Z0-9]){re.escape(mint)}(?![a-zA-Z0-9])")
    seen = set()
    rows = []
    for post in posts:
        ident, sender, text = post["id"], post["author"]["id"], post["text"]
        _check(all(isinstance(s, str) and re.fullmatch("[1-9][0-9]{0,18}", s)
                   for s in (ident, sender)) and ident not in seen
               and isinstance(text, str) and 0 < len(text) <= 32768)
        seen.add(ident)
        stamp = _stamp(post["createdAt"])
        _check(end - 600 <= stamp < end)
        if (post["inReplyToId"] is not None or post["quotedPost"] is not None
                or post["retweetedPost"] is not None or text.lstrip().startswith("RT @")
                or not exact.search(text)):
            continue
        rows.append({"id": ident, "sender_id": sender, "posted_at": stamp, "text": text})
    return rows


def _daily_limit() -> int:
    raw = getenv("WEIR_DAILY_CREDITS", "").strip()
    if not re.fullmatch("[1-9][0-9]?", raw) or int(raw) > quota.MAX_DAILY:
        raise WeirUnavailable(_DISABLED)
    return int(raw)


def _telegram_comparison() -> bool:
    """A sparse complete X sample can still expose copied Telegram wording."""
    consent, bot, export = (getenv(key, "").strip().lower() == "true" for key in (
        "TELEGRAM_CONSENT_CONFIRMED", "ENABLE_TELEGRAM_BOT", "ENABLE_TELEGRAM_EXPORT"))
    return consent and bot != export


async def _sample(client, gate, key, mint, end, limit, needs_comparison, *, early=False):
    sample = await asyncio.to_thread(quota.start, limit, time(), early=early)

    async def fetch(payload=None):
        try:
            return await _fetch(client, gate, key, payload)
        except WeirUnavailable as exc:
            if exc.status == "Weir rate limited":
                # A provider delay can exceed the local cooldown. Never
                # turn a rejection or an absent receipt into free credits.
                await asyncio.to_thread(quota.extend_wait, sample, time(),
                                        max(0, gate.until - monotonic()))
            raise

    body = {
        # Weir onlyOriginal excludes replies. Ask separately to exclude
        # reposts and quotes before billing, retaining all exact-mint checks in _rows.
        "phrase": mint, "query": "-filter:nativeretweets -filter:quote", "onlyOriginal": True,
        "sort": "latest", "limit": sample.size,
        "since": datetime.fromtimestamp(end - 600, UTC).isoformat(),
        "until": datetime.fromtimestamp(end, UTC).isoformat(),
    }
    posts, spent, expected_left = [], 0, None
    requests = set()
    cursors = set()
    seconds_per_credit = (86400 - time() % 86400) / (limit if early else sample.remaining)
    for page in range(1, 4):
        _check(page <= sample.pages)
        _check(_configuration() == key and _daily_limit() == limit, "Weir off")
        data, _, headers = await fetch()
        left, reset = _allowance(data, time())
        _check((expected_left is None or left == expected_left)
               and headers.get("x-credits-charged", "0") == "0"
               and headers.get("x-credits-remaining", str(left)) == str(left), _CREDITS)
        seconds_per_credit = max(seconds_per_credit, (reset - time()) / left)
        # Keep each reservation on disk through cancellation, crashes or an
        # uncertain receipt. The free usage lookup is never a debit.
        _check(_configuration() == key and _daily_limit() == limit, "Weir off")
        delay = seconds_per_credit * (spent + sample.size + 1)
        gate.reserve(delay)
        await asyncio.to_thread(quota.reserve, sample, page, time(), delay)
        _check(_configuration() == key and _daily_limit() == limit, "Weir off")
        current, meta, headers = await fetch(body)
        _check(isinstance(current, list) and len(current) <= sample.size)
        charged = len(current) + 1
        expected_left = left - charged
        _check(headers.get("x-credits-charged") == str(charged)
               and headers.get("x-credits-remaining") == str(expected_left)
               and meta["requestId"] not in requests, _CREDITS)
        requests.add(meta["requestId"])
        spent += charged
        gate.reserve(seconds_per_credit * spent)
        await asyncio.to_thread(quota.settle, sample, page, charged, time(),
                                seconds_per_credit * spent)
        _check(_configuration() == key and _daily_limit() == limit, "Weir off")
        _check(set(meta) <= {"requestId", "nextCursor"} and 0 <= time() - end <= 120)
        if posts and current:
            _check(max(_stamp(p["createdAt"]) for p in current)
                   <= min(_stamp(p["createdAt"]) for p in posts))
        posts.extend(current)
        rows = _rows(posts, mint, end)  # Includes duplicate checks across pages.
        # https://docs.weirapp.io/pagination specifies explicit null as
        # completion. Neither a short page nor a full one establishes it.
        _check("nextCursor" in meta)
        cursor = meta["nextCursor"]
        if cursor is None:
            return {"type": "coverage", "from": end - 600, "through": end,
                    "events": len(rows)}, rows
        # Cursor requests must carry the exact original filters and limit.
        # A pending or repeated cursor never proves coverage.
        _check(isinstance(cursor, str) and cursor not in cursors
               and 1 <= len(cursor) <= 4096
               and cursor.isascii() and cursor.isprintable() and not re.search(r"\s", cursor))
        cursors.add(cursor)
        # A fully populated page can carry an explicit terminal cursor.
        # Skip a useless debit unless a complete sample has a second use.
        # Never report a partial sample as coverage.
        cutoff = min((_stamp(p["createdAt"]) for p in posts), default=end)
        if page == sample.pages:
            # A short second page may still require a terminal page. Finish
            # only a potentially qualifying, fully billed deciding sample.
            # Never shrink the original limit, and reserve the whole page
            # even if the actual response turns out to be empty.
            _check(not early and page == 2 and sample.limit == quota.MAX_DAILY
                   and sample.size == quota.MAX_PAGE and len(rows) >= quota.MIN_POSTS
                   and spent + sample.size + 1 <= sample.remaining)
            _check(await asyncio.to_thread(x_page_possible, rows, mint, end, cutoff, 0, time()))
            sample = replace(sample, pages=3, completion=True)
        possible = await asyncio.to_thread(x_page_possible, rows, mint, end, cutoff,
                                           (sample.pages - page) * sample.size, time())
        _check(possible or needs_comparison(), _SPARSE)
        body = {**body, "cursor": cursor}
    raise WeirUnavailable(_BAD)


def valid_weir_key(key: object) -> bool:
    return isinstance(key, str) and bool(re.fullmatch(
        r"weir_(?:live|test)_[A-Za-z0-9_.-]{16,256}", key))


def _configuration() -> str:
    if (getenv("ENABLE_WEIR", "").strip().lower() != "true"
            or any(getenv(k, "").strip().lower() == "true"
                   for k in ("ENABLE_X_EXPORT", "ENABLE_X_SOCIAL"))):
        raise WeirUnavailable("Weir off")
    key = getenv("WEIR_API_KEY", "").strip()
    _check(valid_weir_key(key), "Weir needs a free key")
    return key


async def weir_reader(client: httpx.AsyncClient, mint: str, end: int, *,
                      needs_comparison: Callable[[], bool] = _telegram_comparison,
                      early: bool = False
                      ) -> tuple[dict, list[dict]]:
    """Provide a single original-post sample for the existing X evidence checks."""
    key = _configuration()
    limit = _daily_limit()
    _check(type(end) is int and end >= 600 and 0 <= time() - end <= 120
           and isinstance(mint, str) and re.fullmatch("[1-9A-HJ-NP-Za-km-z]{32,44}", mint))
    try:
        Pubkey.from_string(mint)
    except ValueError:
        raise WeirUnavailable(_BAD) from None

    gate = _gates.setdefault(client, _Gate())
    if monotonic() < gate.until:
        raise WeirUnavailable(gate.status)
    # No await before reservation, so concurrent candidates cannot race.
    gate.reserve()
    try:
        async with asyncio.timeout(quota.seconds()):
            return await _sample(client, gate, key, mint, end, limit, needs_comparison, early=early)
    except quota.ReservedForDecision:
        # No request or reservation. Leave the next live opportunity alone.
        gate.until = 0
        gate.status = _COOL
        raise WeirUnavailable(_SAVED) from None
    except quota.Cooling as exc:
        gate.until = monotonic() + exc.seconds
        gate.status = _COOL
    except quota.Exhausted:
        gate.until = monotonic() + min(_MIN_WAIT, 86400 - time() % 86400)
        gate.status = _DAILY
    except quota.QuotaError:
        gate.status = _LEDGER
    except WeirUnavailable as exc:
        # An incomplete sample describes only this mint. Other candidates on
        # the same client were never searched during its cooldown.
        gate.status = _COOL if exc.status in (_SPARSE, _BAD) else exc.status
        if exc.status == _LOW:
            gate.until = max(gate.until, monotonic() + _next_month(time()) - time())
        raise
    except (httpx.HTTPError, TimeoutError):
        gate.status = _UNAVAILABLE
    except Exception:
        gate.status = _COOL
        raise WeirUnavailable(_BAD) from None
    raise WeirUnavailable(gate.status)
