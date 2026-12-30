"""Opt-in, read-only social activity. Keep post text and identities out of logs.

Each source can read an authorized local export or its own official API.
Activity is a repetition/velocity signal. It cannot verify a post's claims.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import sqlite3
import time
import unicodedata
from collections import Counter
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import partial
from os import getenv
from pathlib import Path
from weakref import WeakKeyDictionary

import httpx

from core.models import MAX_AGE, Candidate

_EXPORT = Path(__file__).with_name("telegram.jsonl")
_PRIVATE = Path(__file__).resolve().parents[1] / "runtime" / "evidence"
_X_EXPORT = _PRIVATE / "x.jsonl"
_X_LEDGER = _PRIVATE / "x-usage.sqlite3"
_X_URL = "https://api.x.com/2/tweets/search/recent"
_MAX_BYTES = 1_000_000
_PAGE = 100
_SOURCE_TIMEOUT = 4.0
_MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
_x_locks: WeakKeyDictionary[httpx.AsyncClient, asyncio.Lock] = WeakKeyDictionary()
_x_resume = 0.0
XReader = Callable[[httpx.AsyncClient, str, int], Awaitable[tuple[dict, list[dict]]]]


class _Incomplete(Exception):
    """Only static, application-defined status messages may reach the dashboard."""


def normalize_words(text: str, mint: str) -> str:
    """Compare wording without retaining the address, URLs, or tagged users."""
    # Strip whole URLs before the address so tracking parameters after a mint
    # cannot make a copied post look like original wording.
    body = re.sub(r"https?://\S+|@\w+", " ", unicodedata.normalize("NFKC", text), flags=re.I)
    body = body.replace(mint, " ").casefold()
    return " ".join(re.findall(r"\w+", body))


def _classification(words: str, question: bool) -> str:
    """Conservative English labels for observed wording, never fact verification."""
    if question or re.search(r"\b(?:not|fake|unconfirmed|uncertain|no|denied)\b", words):
        return "unclear"
    if re.search(r"\b(?:i think|imo|imho|looks|hope|expect|believe|probably|maybe|"
                 r"rumou?r|might|could|should|will|soon|bullish|bearish|moon|"
                 r"buy|sell|gem|pump|dump|[0-9]+x)\b", words):
        return "opinion"
    if re.search(r"\b(?:launched|listed|migrated|graduated|deployed|rugged|burned|"
                 r"migration completed|authority revoked|liquidity (?:locked|added|removed)|"
                 r"lp (?:locked|burned)|pool opened|transaction confirmed|"
                 r"just (?:bought|sold)|announced)\b", words):
        return "claim"
    return "unclear"


def _limit() -> int:
    value = getenv("X_DAILY_POST_LIMIT", "").strip()
    if not re.fullmatch(r"[0-9]{1,5}", value):
        return 0
    number = int(value)
    return number if _PAGE <= number <= 10_000 and not number % _PAGE else 0


def _reserve(limit: int) -> None:
    """Commit a full page before I/O, even for an eventual timeout or a crash.

    This caps requested resources across local processes. It does not estimate
    the provider's bill. The provider-side spending limit remains essential.
    """
    if not limit:
        raise _Incomplete("disabled until X_DAILY_POST_LIMIT is set")
    day = int(time.time() // 86400)
    try:
        _X_LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(_X_LEDGER, timeout=.25, isolation_level=None)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS pages (id INTEGER PRIMARY KEY CHECK (id=1),"
                       "utc_day INTEGER NOT NULL, reserved INTEGER NOT NULL)")
            row = db.execute("SELECT utc_day, reserved FROM pages WHERE id=1").fetchone()
            old, used = row or (day, 0)
            if (type(old) is not int or old < 0 or old > day or type(used) is not int or
                    not 0 <= used <= 10_000 or used % _PAGE):
                raise _Incomplete("X usage ledger or UTC clock invalid")
            if old < day:
                used = 0
            if used + _PAGE > limit:
                raise _Incomplete("daily X request budget exhausted")
            db.execute("INSERT OR REPLACE INTO pages VALUES (1,?,?)", (day, used + _PAGE))
            db.commit()
    except (sqlite3.Error, OSError) as exc:
        raise _Incomplete("X usage ledger unavailable") from exc


@dataclass(frozen=True, slots=True)
class _Post:
    source: str
    event: str
    author: str
    at: float
    words: str | None
    forwarded: bool = False
    category: str = "unclear"


def _utc(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _unique(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate social fields")
    return record


def _cooldown(headers: httpx.Headers) -> None:
    """Honor both X reset headers, including account-wide daily quotas."""
    global _x_resume
    delay = headers.get("retry-after", "")
    reset = headers.get("x-rate-limit-reset", "")
    waits = []
    if re.fullmatch(r"[0-9]{1,10}", delay):
        waits.append(int(delay))
    elif delay:
        try:
            dt = parsedate_to_datetime(delay)
            if dt.tzinfo:
                waits.append(dt.timestamp() - time.time())
        except (OSError, ValueError, TypeError, OverflowError):
            pass
    if re.fullmatch(r"[0-9]{1,12}", reset):
        waits.append(int(reset) - time.time())
    _x_resume = max(_x_resume, time.monotonic() + max(30, max(waits, default=900)))


async def _recent(client: httpx.AsyncClient, mint: str, end: int) -> list[dict]:
    token = getenv("X_BEARER_TOKEN", "").strip()
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise _Incomplete("X token missing or invalid")
    params = {
        "query": f'"{mint}" -is:retweet',
        "tweet.fields": "created_at,author_id",
        "max_results": _PAGE,
        "start_time": _utc(end - 600),
        "end_time": _utc(end),
    }
    # One market client serves all concurrent candidates. Re-check cooldown
    # inside the lock so a 429 stops queued requests as well as later scans.
    async with _x_locks.setdefault(client, asyncio.Lock()):
        if time.monotonic() < _x_resume:
            raise _Incomplete("rate limited or in cooldown")
        await asyncio.to_thread(_reserve, _limit())
        async with client.stream(
            "GET", _X_URL, params=params, auth=None, headers={"Authorization": f"Bearer {token}",
                                                             "Accept-Encoding": "identity",
                                                             "Cache-Control": "no-cache, no-store"},
            timeout=3.0, follow_redirects=False,
        ) as response:
            if (response.status_code in (401, 402, 403, 429)
                    or response.headers.get("x-rate-limit-remaining") == "0"):
                _cooldown(response.headers)
            if response.status_code in (401, 402, 403, 429):
                raise _Incomplete({401: "check bearer token", 402: "X credits unavailable",
                                   403: "check X read access", 429: "rate limited"}[response.status_code])
            if response.status_code != 200:
                raise ValueError("X unavailable")
            if (response.headers.get("content-encoding", "identity").lower() != "identity"
                    or not 0 <= int(response.headers.get("content-length", "0")) <= _MAX_BYTES):
                raise ValueError("X response too large")
            buf = bytearray()
            async for chunk in response.aiter_bytes(65536):
                buf.extend(chunk)
                if len(buf) > _MAX_BYTES:
                    raise ValueError("X response too large")
    data = json.loads(buf, object_pairs_hook=_unique)
    if not isinstance(data, dict) or data.get("errors"):
        raise ValueError("Incomplete X data")
    rows, meta = data.get("data", []), data.get("meta")
    if (not isinstance(rows, list) or len(rows) >= _PAGE or not isinstance(meta, dict)
            or meta.get("next_token") or type(meta.get("result_count")) is not int
            or meta.get("result_count") != len(rows)):
        raise ValueError("Truncated X sample")
    return rows


def _public_telegram(record: dict) -> bool:
    """A local attestation is necessary. Reject conflicting privacy metadata."""
    return (record.get("public", True) is True and record.get("consented", True) is True
            and record.get("private", False) is False
            and record.get("type") in (None, "coverage", "message", "post")
            and record.get("chat_type", "public") in ("public", "public_supergroup", "public_channel"))


def _covered(source: str, header: dict, rows: list[dict], end: int) -> tuple[list[dict], int]:
    """Validate the same rolling coverage contract for exports and external readers."""
    if (not isinstance(header, dict) or header.get("type") != "coverage"
            or not isinstance(rows, list)):
        raise _Incomplete("coverage header required")
    now = time.time()
    low, high = header.get("from"), header.get("through")
    if (type(low) is not int or type(high) is not int or not 0 <= low <= high - 600
            or not 0 <= now - high <= MAX_AGE or high > end or type(header.get("events")) is not int
            or header["events"] != len(rows)):
        raise _Incomplete("coverage incomplete or stale")
    if source == "Telegram" and (not _public_telegram(header) or header.get("public") is not True
                                  or header.get("consented") is not True):
        raise _Incomplete("public consented coverage only")
    for item in rows:
        at = item.get("posted_at") if isinstance(item, dict) else None
        if type(at) not in (int, float) or not low <= at <= high or not math.isfinite(at):
            raise _Incomplete("timestamp outside supplied range")
        if source == "Telegram" and not _public_telegram(item):
            raise _Incomplete("public consented coverage only")
    return rows, high


def _export(source: str, end: int) -> tuple[list[dict], int]:
    # Desktop chat exports are intentionally unsupported. Only a rolling public
    # feed whose operator confirms authorization and consent can be imported.
    path = _X_EXPORT if source == "X" else _EXPORT
    if not path.is_file():
        raise _Incomplete("export missing")
    with path.open("rb") as f:
        raw = f.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise _Incomplete("export exceeds 1 MB")
    rows = [json.loads(line, object_pairs_hook=_unique) for line in raw.splitlines() if line.strip()]
    if not rows:
        raise _Incomplete("coverage header required")
    return _covered(source, rows[0], rows[1:], end)


def _posts(source: str, rows: list, mint: str, end: int, mode: str) -> list[_Post]:
    from data.tg_stream import phrase_id

    exact = re.compile(rf"(?<![a-zA-Z0-9]){re.escape(mint)}(?![a-zA-Z0-9])")
    events: dict[str, _Post] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid post")
        if mode == "api":
            dt = datetime.fromisoformat(row["created_at"])
            if dt.tzinfo is None:
                raise ValueError("Missing timezone")
            at, author = dt.timestamp(), row["author_id"]
        else:
            at, author = row["posted_at"], row["sender_id"]
        if type(at) not in (int, float) or not math.isfinite(at):
            raise ValueError("Invalid timestamp")
        if not end - 600 <= at < end:
            continue
        uid, text = row["id"], row.get("text")
        if not all(isinstance(k, str) and 0 < len(k) <= 160 and k.isprintable()
                   and not re.search(r"\s", k) for k in (uid, author)):
            raise ValueError("Missing identity")
        if mode != "api" and "mint" in row and row["mint"] != mint:
            continue
        category = "unclear"
        if mode == "bot":
            # Only trust process-keyed fingerprints from our own Telegram reader.
            words = row["phrase_id"]
            if (row.get("mint") != mint or not isinstance(words, str)
                    or not re.fullmatch("[0-9a-f]{32}", words)):
                raise ValueError("Invalid bot observation")
        elif mode == "export" and text is None and row.get("mint") == mint:
            words = None  # Can count senders for display, cannot check copied wording.
        elif not isinstance(text, str):
            raise ValueError("Missing text")
        elif not exact.search(text):
            continue
        else:
            normalized = normalize_words(text, mint)
            words = phrase_id(normalized)
            if source == "X":
                category = _classification(normalized, "?" in text or "？" in text)
        forwarded = row.get("forwarded", False)
        automatic = row.get("is_automatic_forward", False)
        if type(forwarded) is not bool or type(automatic) is not bool:
            raise ValueError("Invalid forward marker")
        if automatic or any(key in row for key in (
                "forward_origin", "forwarded_from", "forwarded_from_id", "forward_sender_name",
                "forward_from", "forward_from_chat", "forward_date")):
            forwarded = True
        if source == "X" and isinstance(text, str) and re.match(r"\s*RT\s+@", text, flags=re.I):
            forwarded = True
        post = _Post(source, uid, author, at, words, forwarded, category)
        if events.setdefault(uid, post) != post:
            raise ValueError("Conflicting event IDs")
    return list(events.values())


@dataclass(frozen=True, slots=True)
class _Sample:
    end: int
    posts: tuple[_Post, ...] = ()
    error: str = ""
    # For every Telegram source, removing matching X wording must never
    # shrink the earlier activity benchmark and manufacture acceleration.
    prior_authors: int = 0
    # Preserve only the aggregate risk of the untrimmed sample. A copied
    # claim cannot add authors or freshness, or clean up the spam estimate.
    comparison_risk_pct: float = 0.
    # Legacy readers may share a poll across candidates while X is in flight.
    telegram_revision: object | None = field(default=None, repr=False, compare=False)


def _mode(api: str, export: str) -> str:
    enabled = getenv(api, "").strip().lower() == "true"
    local = getenv(export, "").strip().lower() == "true"
    if enabled and local:
        return "conflict"
    if local:
        return "export"
    if enabled:
        return "bot" if api == "ENABLE_TELEGRAM_BOT" else "api"
    return "off"


async def _collect(client: httpx.AsyncClient, source: str, mint: str, mode: str, end: int,
                   x_reader: XReader | None = None) -> _Sample:
    """One source's error or timeout must leave the other source usable."""
    if mode == "off":
        return _Sample(end, error="off")
    if mode == "held":
        return _Sample(end, error="search skipped · no verified two-way quote")
    if mode == "conflict":
        return _Sample(end, error="choose one source")
    if source == "Telegram" and getenv("TELEGRAM_CONSENT_CONFIRMED", "").strip().lower() != "true":
        return _Sample(end, error="confirm Telegram source consent")
    try:
        from data.weir_quota import seconds
        total = seconds() + .6 if source == "X" and mode == "reader" else (
            9 if mode == "reader" else _SOURCE_TIMEOUT)
        async with asyncio.timeout(total):
            revision = None
            if mode == "export":
                rows, end = await asyncio.to_thread(_export, source, end)
            elif mode == "api":
                end -= 15  # Allow recent search time to index.
                rows = await _recent(client, mint, end)
            elif mode == "reader" and x_reader is not None:
                end -= 15
                try:
                    header, rows = await x_reader(client, mint, end)
                except ValueError as exc:
                    from data.weir import WEIR_STATUSES, WeirUnavailable

                    if isinstance(exc, WeirUnavailable) and exc.status in WEIR_STATUSES:
                        return _Sample(end, error=exc.status)
                    raise
                rows, end = _covered(source, header, rows, end)
            elif mode == "bot":
                from data.tg_stream import TelegramUnavailable, telegram_revision, telegram_rows
                from data import tg_guest

                try:
                    if tg_guest.enabled():
                        rows, end, issue = tg_guest.sample(mint, end)
                        if issue:
                            return _Sample(end, error=issue)
                    else:
                        rows, end = await telegram_rows(end)
                        revision = telegram_revision()
                except TelegramUnavailable as exc:
                    return _Sample(end, error=exc.status)
            else:
                raise _Incomplete("reader unavailable")
            if type(end) is not int or not 0 <= time.time() - end <= MAX_AGE:
                raise _Incomplete("stale coverage")
            posts = await asyncio.to_thread(_posts, source, rows, mint, end, mode)
            return _Sample(end, tuple(posts), telegram_revision=revision)
    except _Incomplete as exc:
        return _Sample(end, error=str(exc))
    except (TimeoutError, httpx.TimeoutException):
        return _Sample(end, error="read timed out")
    except Exception:
        # Error details may contain request headers, URLs, author IDs or text.
        return _Sample(end, error="unavailable or incomplete")


def _measure(*samples: _Sample) -> dict:
    """Distinct senders over two five-minute windows, aligned to each feed's cursor."""
    current, previous, stamps = [], [], []
    for sample in samples:
        if sample.error:
            return {}
        split = sample.end - 300
        new = [p for p in sample.posts if p.at >= split]
        old = [p for p in sample.posts if p.at < split]
        if any(len(part) < 5 or len({p.author for p in part}) < 3 for part in (new, old)):
            return {}
        stamps.append(max(p.at for p in new))
        current.extend(new)
        previous.extend(old)
    if not stamps or not 0 <= time.time() - min(stamps) <= MAX_AGE:
        return {}
    authors = Counter((p.source, p.author) for p in current)
    prior = {(p.source, p.author) for p in previous}
    # Distinct authors drive velocity. Repeated senders and identical wording
    # are conservative indicators of coordination, never proof of bot activity.
    phrases = Counter(p.words for p in current if p.words is not None)
    flagged = sum(authors[p.source, p.author] > 1 or phrases[p.words] > 1 for p in current)
    return {
        "social_at": min(stamps),
        "social_mentions": len(authors),
        "social_velocity_pct": round(100 * (len(authors) - len(prior)) / len(prior), 2),
        "bot_pct": round(100 * flagged / len(current), 2),
    }


def _worded_posts(posts) -> tuple[_Post, ...]:
    from data.tg_stream import phrase_id

    empty = phrase_id("")
    return tuple(p for p in posts if p.words and p.words != empty)


def _flagged(current: list[_Post], phrases: Counter, *, copied=frozenset()) -> int:
    authors = Counter(p.author for p in current)
    return sum(authors[p.author] > 1 or phrases[p.words] > 1 or p.words in copied for p in current)


def x_page_possible(rows: list[dict], mint: str, end: int, cutoff: float,
                    room: int, now: float) -> bool:
    """Could a perfect final page still help? Never count a partial X sample.

    With latest-first ordering every remaining post is at most as recent as
    cutoff, including rejected rows. More posts can invalidate independent
    wording but cannot rescue a duplicate already seen.
    """
    posts = _posts("X", rows, mint, end, "reader")
    scored = _worded_posts(p for p in posts if not p.forwarded)
    phrases = Counter(p.words for p in scored)
    split = end - 300
    current = [p for p in scored if p.at >= split]
    recent = [p for p in current if phrases[p.words] == 1]
    prior = [p for p in scored if p.at < split]
    older = [p for p in prior if phrases[p.words] == 1]
    # Five older posts by at least three authors. Slots used for these cannot
    # also contribute to the newer window.
    needed = max(0, 5 - len(older), 3 - len({p.author for p in older}))
    if room < needed:
        return False
    slots = room - needed if cutoff >= split else 0
    authors = len({p.author for p in recent}) + slots
    newest = max((p.at for p in recent), default=0)
    # Even the most favorable completion must allow ten authors, 25% growth,
    # at most 25% suspect activity and a fresh independently worded post.
    return (authors >= 10 and authors * 4 >= 5 * len({p.author for p in prior})
            and _flagged(current, phrases) * 4 <= len(current) + slots
            and max(newest, cutoff if slots else 0) >= now - MAX_AGE)


def _source_fields(prefix: str, sample: _Sample) -> dict:
    """No metadata-only or bare-address post can create an independent signal."""
    scored = _worded_posts(sample.posts)
    current = [p for p in scored if p.at >= sample.end - 300]
    # Count an author once and exclude every repeated phrase. We cannot assume
    # the first observed appearance of a copied claim is the original account.
    phrases = Counter(p.words for p in scored)
    unique = [p for p in current if phrases[p.words] == 1]
    independent = {p.author for p in unique}
    # No feed can use copies to establish activity, velocity or freshness.
    # Preserve the untrimmed baseline and count coordinated posts as risk.
    distinct = tuple(p for p in scored if phrases[p.words] == 1)
    metrics = _measure(replace(sample, posts=distinct))
    if metrics:
        base = max(sample.prior_authors, len({p.author for p in scored if p.at < sample.end - 300}))
        risk = 100 * _flagged(current, phrases) / len(current)
        if prefix == "tg":
            risk = max(risk, sample.comparison_risk_pct)
        metrics.update(social_mentions=len(independent),
                       social_velocity_pct=round(100 * (len(independent) - base) / base, 2),
                       bot_pct=round(risk, 2))
    if sample.error:
        status = sample.error
    elif not sample.posts:
        status = "no original mint mentions"
    elif not scored:
        status = "needs wording for copy checks"
    elif not current or time.time() - max(p.at for p in current) > MAX_AGE:
        status = "no fresh mentions"
    elif not unique or time.time() - max(p.at for p in unique) > MAX_AGE:
        status = "no fresh original opt-ins" if prefix == "tg" else "no fresh mentions"
    elif not metrics:
        status = "needs two active 5m windows"
    else:
        status = "activity observed"
    fields = {
        f"{prefix}_status": status,
        f"{prefix}_at": metrics.get("social_at"),
        f"{prefix}_mentions": metrics.get("social_mentions"),
        f"{prefix}_velocity_pct": metrics.get("social_velocity_pct"),
        f"{prefix}_bot_pct": metrics.get("bot_pct"),
        f"{prefix}_independent": None if sample.error else len(independent),
    }
    if prefix == "x":
        counts = Counter(p.category for p in unique)
        # Keep the raw author and coordination counts visible even when every
        # recent post was copied. Neither can supply freshness or acceleration.
        observed = _measure(replace(sample, posts=scored))
        fields["x_mentions"] = observed.get("social_mentions")
        if not metrics:
            fields["x_bot_pct"] = observed.get("bot_pct")
        fields.update(
            x_claims=None if sample.error else counts["claim"],
            x_opinions=None if sample.error else counts["opinion"],
            x_unclear=None if sample.error else counts["unclear"],
            x_earliest_at=min((p.at for p in scored if phrases[p.words] == 1), default=None),
        )
    return fields


def _compare(x: _Sample, tg: _Sample) -> tuple[_Sample, _Sample, dict]:
    """A forward or matching X phrase is evidence of repetition, not another source."""
    from data.tg_stream import phrase_id

    x = replace(x, posts=tuple(p for p in x.posts if not p.forwarded))
    known = {p.words for p in x.posts if p.words is not None} - {phrase_id("")}
    split = tg.end - 300
    originals = tuple(p for p in tg.posts if not p.forwarded)
    scored = _worded_posts(originals)
    copies = sum(p.at >= split and p.words in known for p in originals)
    risk = 0.
    if copies:
        # Count the union before filtering. A copied post that also repeats
        # wording or comes from a repeated author is still just one post.
        current = [p for p in scored if p.at >= split]
        if current:
            risk = 100 * _flagged(current, Counter(p.words for p in scored), copied=known) / len(current)
    comparable = (not tg.error and not x.error and all(p.words for p in (*originals, *x.posts)))
    values = {
        "tg_forwarded": None if tg.error else sum(p.at >= split and p.forwarded for p in tg.posts),
        "tg_x_copies": copies if comparable else None,
    }
    tg = replace(tg, posts=tuple(p for p in originals if p.words not in known),
                 comparison_risk_pct=risk,
                 prior_authors=len({p.author for p in scored if p.at < split}))
    return x, tg, values


async def guest_can_contribute(mint: str, end: int) -> bool:
    """Necessary conditions only. A completed X sample may remove copied wording."""
    sample = await _collect(None, "Telegram", mint, "bot", end)
    if sample.error:
        return False
    _, original, _ = _compare(_Sample(end, error="off"), sample)
    fields = _source_fields("tg", original)
    # Comparing X can only remove distinct wording. The untrimmed baseline
    # and risk floor prevent that comparison from rescuing a failed threshold.
    return (fields["tg_at"] is not None and fields["tg_independent"] >= 10
            and fields["tg_velocity_pct"] >= 25 and fields["tg_bot_pct"] <= 25)


def _current_telegram(sample: _Sample) -> _Sample:
    """A withdrawal, edit or reset supersedes the captured legacy sample."""
    if sample.telegram_revision is not None:
        from data.tg_stream import telegram_revision

        if sample.telegram_revision is not telegram_revision():
            return _Sample(sample.end, error="bot coverage gap")
    return sample


def _needs_comparison(telegram: asyncio.Task[_Sample]) -> bool:
    """Only a completed, paired Telegram sample can rule out a copy check."""
    if not telegram.done() or telegram.cancelled() or telegram.exception() is not None:
        return True
    return bool(_worded_posts(p for p in _current_telegram(telegram.result()).posts if not p.forwarded))


async def enrich_social(client: httpx.AsyncClient, c: Candidate, *,
                        x_reader: XReader | None = None, allow_search: bool = True,
                        early: bool = False, reuse_weir: bool = False) -> Candidate:
    """Measure opted-in feeds independently. An injected reader is an exclusive X source.

    The caller must explicitly opt in before passing a reader. It accepts
    (client, mint, end) and returns (coverage_header, rows) in export format.
    """
    if c.source != "live" or not isinstance(c.mint, str) or not _MINT.fullmatch(c.mint):
        return c
    previous = (c.x_at, c.x_mentions, c.x_independent, c.tg_at, c.tg_mentions, c.tg_independent)
    fresh_input = not c.x_status and not c.tg_status and all(value is None for value in previous)
    # Preserve externally constructed, undated display records without paid I/O.
    if fresh_input and c.social_at is None and any(
            v is not None for v in (c.social_mentions, c.social_velocity_pct, c.bot_pct)):
        return c
    x_mode = _mode("ENABLE_X_SOCIAL", "ENABLE_X_EXPORT")
    if x_reader is not None or getenv("ENABLE_WEIR", "").strip().lower() == "true":
        x_mode = "reader" if x_mode == "off" else "conflict"
    if x_mode in ("api", "reader") and not allow_search:
        x_mode = "held"
    tg_mode = _mode("ENABLE_TELEGRAM_BOT", "ENABLE_TELEGRAM_EXPORT")
    missing = "Social: no fresh, comparable mention counts"
    if x_mode == tg_mode == "off" and fresh_input:
        if missing in c.notes:
            return replace(c, x_status="off", tg_status="off",
                           notes=tuple("Social: X and Telegram disabled" if n == missing else n
                                       for n in c.notes))
        return c
    end = int(time.time())
    tg_task = asyncio.create_task(_collect(client, "Telegram", c.mint, tg_mode, end))
    can_reuse = False
    if x_mode == "reader":
        from data.weir import weir_reader

        if x_reader is weir_reader:
            # Capture this mint's actual task. A fresh lookup could observe a
            # different set of opt-ins while the first X page is in flight.
            can_reuse = reuse_weir and allow_search
            x_reader = partial(weir_reader, needs_comparison=partial(_needs_comparison, tg_task),
                               early=early)
    reused = False
    if can_reuse:
        from data import x_window

        (x, reused), tg = await asyncio.gather(x_window.collect(client, c, end, x_reader), tg_task)
    else:
        x, tg = await asyncio.gather(_collect(client, "X", c.mint, x_mode, end, x_reader), tg_task)
    x, tg, values = _compare(x, _current_telegram(tg))
    values.update(_source_fields("x", x))
    values.update(_source_fields("tg", tg))
    # Legacy display totals still require all enabled sources to be usable.
    if not any(n.startswith("Social: user-provided ") for n in c.notes):
        values.update(social_at=None, social_mentions=None, social_velocity_pct=None, bot_pct=None)
        values.update(_measure(*(s for s in (x, tg) if s.error != "off")))
    notes = tuple(n for n in c.notes if n != missing and not n.startswith("Social: X "))
    if reused:
        notes = (*notes, "X window reused")
    status = f"Social: X {values['x_status']} / Telegram {values['tg_status']}"
    return replace(c, **values, notes=(*notes, status))
