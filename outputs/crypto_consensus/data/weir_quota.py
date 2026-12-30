"""UTC Weir budget shared by concurrent scanners and process restarts.

Only times and credit counts go on disk. A missing receipt leaves the whole
page reservation spent. This protects local callers, not another installation
or unrelated consumers of the same provider account.
"""
from __future__ import annotations

import math
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import time

_PATH = Path(__file__).resolve().parents[1] / "runtime" / "evidence" / "weir-quota.sqlite3"
MIN_WAIT = 1800
_DAY = 86400
MAX_PAGE = 20
MAX_DAILY = 50
# Reserve at least 20 credits for a later deciding vote, even with lost receipts.
EARLY_MAX = 30
# data.social needs at least five posts in the older window. The X voter
# needs ten independent authors in the newer window, each with their own post.
MIN_POSTS = 5 + 10
DEFAULT_SECONDS = 8.4
MAX_SECONDS = 18.
_SECONDS = ContextVar("weir_idle_seconds", default=DEFAULT_SECONDS)


def seconds():
    return _SECONDS.get()


@contextmanager
def search_room(book, *, start, now, period, selected):
    """Use only an idle scanner's spare time. Keep three seconds for publication."""
    allowance = DEFAULT_SECONDS
    if (selected is True and isinstance(book, dict)
            and book.get("funded") is True and book.get("authorized") is True
            and book.get("armed") is True and book.get("positions") == []
            and book.get("pending") is False and not book.get("reference_only")
            and not book.get("stale") and not book.get("halt_until")
            and all(type(v) in (int, float) and math.isfinite(v) for v in (start, now, period))
            and 0 < start <= now < start + period):
        allowance = max(DEFAULT_SECONDS, min(MAX_SECONDS, period-(now-start)-3.0))
    token = _SECONDS.set(allowance)
    try:
        yield allowance
    finally:
        _SECONDS.reset(token)


def _in_time(sample, now):
    # Allow the fractional second lost by int(now), and journal commit time.
    return sample.at <= now < sample.at + math.ceil(seconds()) + 1 and _day(now) == _day(sample.at)


def _page_size(remaining: int) -> int:
    """Keep room for two equal-size pages, each billed one plus its row count."""
    size = min(MAX_PAGE, remaining // 2 - 1)
    # The minimum budget covers 15 posts even with a short final page.
    return size if 2 * size - 1 >= MIN_POSTS else 0


class QuotaError(Exception):
    """The quota journal cannot establish a safe reservation."""


class Exhausted(QuotaError):
    """Insufficient local credits for a bounded sample."""


class ReservedForDecision(QuotaError):
    """Only the normal search may use the remaining allowance."""


class Cooling(QuotaError):
    def __init__(self, seconds: float):
        self.seconds = seconds


@dataclass(frozen=True, slots=True)
class Sample:
    at: int
    size: int
    limit: int
    remaining: int
    pages: int = 2
    completion: bool = False


def _check(ok) -> None:
    if not ok:
        raise QuotaError()


def _day(now: float) -> int:
    _check(type(now) in (int, float) and _DAY <= now < 2**40)
    return int(now) // _DAY * _DAY


# Preserve the ledger's existing keys and amounts across upgrades. A receipt
# for a third page must be visible to older readers after a rollback too.
_SCHEMA = """CREATE TABLE quota (
                    at INTEGER NOT NULL, page INTEGER NOT NULL,
                    held INTEGER NOT NULL, billed INTEGER, until INTEGER NOT NULL,
                    PRIMARY KEY(at, page),
                    CHECK(at >= 86400 AND until >= at),
                    CHECK((page = -1 AND held BETWEEN 1 AND 50 AND billed IS held)
                       OR (page = 0 AND held = 0 AND billed IS 0)
                       OR (page IN (1,2,3) AND held BETWEEN 2 AND 21
                           AND (billed IS NULL OR billed BETWEEN 1 AND held)))
                ) STRICT"""
_PREVIOUS = _SCHEMA.replace("page IN (1,2,3)", "page IN (1,2)")


def _shape(sql):
    return " ".join(sql.split()) if type(sql) is str else ""


def _schema(db, *, allow_third=False):
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='quota'").fetchone()
    if row is None:
        # Never reinterpret an unrelated database as an empty allowance.
        _check(db.execute("SELECT count(*) FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchone() == (0,))
        db.execute(_SCHEMA)
    elif _shape(row[0]) == _shape(_PREVIOUS):
        _check(db.execute("SELECT count(*) FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchone() == (1,))
        # A status read or ordinary search never needs to replace this table.
        if not allow_third:
            return
        # Called within BEGIN IMMEDIATE. A failure rolls the entire copy back.
        db.execute("ALTER TABLE quota RENAME TO previous_quota")
        db.execute(_SCHEMA)
        db.execute("INSERT INTO quota SELECT at,page,held,billed,until FROM previous_quota")
        _check(db.execute("SELECT * FROM previous_quota EXCEPT SELECT * FROM quota").fetchone() is None)
        _check(db.execute("SELECT * FROM quota EXCEPT SELECT * FROM previous_quota").fetchone() is None)
        db.execute("DROP TABLE previous_quota")
        _check(db.execute("PRAGMA quick_check").fetchone() == ("ok",))
    else:
        _check(_shape(row[0]) == _shape(_SCHEMA))
        _check(db.execute("SELECT count(*) FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchone() == (1,))


@contextmanager
def _transaction():
    try:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(_PATH, timeout=.35, isolation_level=None)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            _schema(db)
            _check(db.execute("PRAGMA quick_check").fetchone() == ("ok",))
            yield db
            db.commit()
    except (sqlite3.Error, OSError, ArithmeticError):
        raise QuotaError() from None


def seed_usage(credits: int, *, observed_at: float) -> None:
    """Record the cumulative external debit for its UTC day, idempotently.

    Example: seed_usage(2, observed_at=original_unix_time). Replaying a seed
    cannot reduce a debit or clear the cooldown. No key or provider is used.
    """
    day = _day(observed_at)
    _check(type(credits) is int and 1 <= credits <= MAX_DAILY and observed_at <= time())
    until = math.ceil(observed_at + MIN_WAIT)
    with _transaction() as db:
        db.execute("""
            INSERT INTO quota VALUES (?, -1, ?, ?, ?)
            ON CONFLICT(at, page) DO UPDATE SET
                held=max(held,excluded.held), billed=max(billed,excluded.billed),
                until=max(until,excluded.until)
        """, (day, credits, credits, until))


def _remaining(db, now: float, limit: int) -> int:
    day = _day(now)
    _check(type(limit) is int and 0 <= limit <= MAX_DAILY)
    last, used = db.execute("""
        SELECT coalesce(max(at), 0), coalesce(sum(coalesce(billed, held)), 0)
        FROM quota WHERE at >= ?
    """, (day,)).fetchone()
    _check(last <= now and 0 <= used <= MAX_DAILY)
    return limit - used


def usage_text(limit: int) -> str:
    """Local spending only. Count every unconfirmed page at its maximum cost."""
    if type(limit) is not int or limit not in (25, 50):
        return "Automatic X searches off"
    try:
        now = time()
        with _transaction() as db:
            spent = limit - _remaining(db, now, limit)
            until = db.execute("SELECT coalesce(max(until), 0) FROM quota").fetchone()[0]
        _check(type(until) is int and 0 <= until <= now + 32 * _DAY)
        hint = ""
        if not _page_size(limit - spent):
            hint = f" · insufficient room for a {MIN_POSTS}-post sample today"
        elif until > now:
            # Round up so the displayed minute never implies an early request.
            when = datetime.fromtimestamp(math.ceil(until / 60) * 60, UTC)
            hint = " · searches paused until at least " + when.strftime("%d %b %H:%M UTC")
        return f"{spent} free credits used or reserved today · {limit} per UTC day{hint}"
    except QuotaError:
        return "Weir quota unavailable · automatic searches blocked"


def _early_budget(db, day: int, limit: int, remaining: int) -> int:
    """Reuse room after tiny, settled early reads. Save 20 for a decision.

    A seed, an interrupted page, a deciding search or an ambiguous journal
    keeps all unused credits for decisions. No token or search IDs are stored.
    """
    if limit != MAX_DAILY or not 0 <= limit - remaining <= 3:
        raise ReservedForDecision()
    prior = db.execute("SELECT at,page,held,billed FROM quota WHERE at >= ? "
                       "ORDER BY at,page LIMIT 9", (day,)).fetchall()
    if len(prior) % 2 or len(prior) > 6:
        raise ReservedForDecision()
    for i in range(0, len(prior), 2):
        stamp, page, held, billed = prior[i + 1]
        if (prior[i] != (stamp, 0, 0, 0) or page != 1 or held != (9 if i else 10)
                or billed not in (1, 2, 3)):
            raise ReservedForDecision()
    return EARLY_MAX if not prior else EARLY_MAX - 3


def start(limit: int, now: float, *, early: bool = False) -> Sample:
    """Serialize scanners before even the no-cost usage lookup."""
    day = _day(now)
    with _transaction() as db:
        remaining = _remaining(db, now, limit)
        until = db.execute("SELECT coalesce(max(until), 0) FROM quota").fetchone()[0]
        if now < until:
            raise Cooling(until - now)
        # Avoid starting near midnight when server and client clocks can differ.
        if now - day < 30 or day + _DAY - now <= 30:
            raise Cooling((day if now - day < 30 else day + _DAY) + 30 - now)
        if early:
            remaining = _early_budget(db, day, limit, remaining)
        # A complete Weir response can require an extra empty page. Two
        # early pages of 14 cannot hold both 15 required posts and that page.
        # Three nine-post reservations cost at most the same 30 free credits.
        pages = 3 if early else 2
        size = remaining // pages - 1 if early else _page_size(remaining)
        if not size:
            raise Exhausted()
        db.execute("DELETE FROM quota WHERE at < ? AND until <= ?", (day, now))
        db.execute("INSERT INTO quota VALUES (?, 0, 0, 0, ?)",
                   (int(now), math.ceil(now + MIN_WAIT)))
        return Sample(int(now), size, limit, remaining, pages)


def extend_wait(sample: Sample, now: float, delay: float) -> None:
    """Keep a server's longer wait after a restart. Never change a debit."""
    _check(_in_time(sample, now)
           and type(delay) in (int, float) and math.isfinite(delay) and delay >= 0)
    with _transaction() as db:
        cursor = db.execute("""
            UPDATE quota SET until = max(until, ?)
            WHERE at = ? AND page = 0 AND held = 0 AND billed = 0
        """, (math.ceil(now + delay), sample.at))
        _check(cursor.rowcount == 1)


def reserve(sample: Sample, page: int, now: float, delay: float) -> None:
    """Commit the maximum page cost before the corresponding POST."""
    early = sample.pages == 3 and sample.completion is False
    _check(type(page) is int and 1 <= page <= sample.pages and 1 <= sample.size <= MAX_PAGE
           and ((sample.pages == 2 and sample.completion is False and sample.size == _page_size(sample.remaining))
                or (early and sample.limit == MAX_DAILY and sample.remaining in (EARLY_MAX, EARLY_MAX - 3)
                    and sample.size == sample.remaining // 3 - 1)
                or (sample.completion is True and sample.pages == page == 3
                    and sample.limit == MAX_DAILY and sample.size == MAX_PAGE
                    and sample.size == _page_size(sample.remaining)))
           and _in_time(sample, now))
    with _transaction() as db:
        row = db.execute("SELECT page, held, billed FROM quota WHERE at = ? "
                         "ORDER BY page DESC LIMIT 1", (sample.at,)).fetchone()
        _check(row and row[0] == page - 1 and row[2] is not None
               and (page == 1 or row[1] == sample.size + 1))
        amount = sample.size + 1
        spent = db.execute("SELECT coalesce(sum(coalesce(billed,held)),0) FROM quota WHERE at = ?",
                           (sample.at,)).fetchone()[0]
        if sample.completion:
            _check(spent >= MIN_POSTS + 2 and db.execute(
                "SELECT count(*) FROM quota WHERE at=? AND page IN (1,2) AND held=? AND billed IS NOT NULL",
                (sample.at, amount)).fetchone() == (2,))
        protected = MAX_DAILY - EARLY_MAX if early else 0
        if spent + amount > sample.remaining or amount + protected > _remaining(db, now, sample.limit):
            raise Exhausted()
        if page == 3:
            _schema(db, allow_third=True)
        db.execute("INSERT INTO quota VALUES (?, ?, ?, NULL, ?)",
                   (sample.at, page, amount, math.ceil(now + max(MIN_WAIT, delay))))


def settle(sample: Sample, page: int, billed: int, now: float, delay: float) -> None:
    """Release unused held credits only for a verified, matching receipt."""
    _check(type(page) is int and 1 <= page <= sample.pages <= 3 and type(billed) is int and 1 <= billed <= sample.size + 1
           and _in_time(sample, now))
    with _transaction() as db:
        cursor = db.execute("""
            UPDATE quota SET billed = ?, until = ?
            WHERE at = ? AND page = ? AND held = ? AND billed IS NULL
        """, (billed, math.ceil(now + max(MIN_WAIT, delay)), sample.at, page, sample.size + 1))
        _check(cursor.rowcount == 1)
