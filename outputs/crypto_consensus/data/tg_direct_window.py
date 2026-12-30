"""Contributions explicitly addressed to a dedicated bot, separate from group posts.

A user's message cannot add a mint to discovery. Only independently observed
live markets can start an opt-in window. No message text is retained here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import islice

from solders.pubkey import Pubkey

from agents.common import fresh
from core.models import Candidate, MAX_AGE
from data import tg_stream as tg
from data.tg_direct import ingest_direct

MAX_TRACKED = 128
MAX_ACCEPTED = 1_000


def _valid(address) -> bool:
    if not isinstance(address, str) or not tg._MINT.fullmatch(address) or address == "1" * 32:
        return False
    try:
        return str(Pubkey.from_string(address)) == address
    except ValueError:
        return False


def _live(c, now):
    return (isinstance(c, Candidate) and c.source == "live" and fresh(c.observed_at, now, MAX_AGE)
            and _valid(c.mint) and _valid(c.pair) and c.mint != c.pair)


@dataclass(frozen=True, slots=True)
class _Listing:
    pair: str
    since: int
    observed: float
    venue: str
    quote: str


@dataclass
class DirectWindow:
    tracked: dict[str, _Listing] = field(default_factory=dict)
    events: dict = field(default_factory=dict, repr=False)
    selected: set[str] = field(default_factory=set)

    def clear(self):
        self.tracked.clear()
        self.selected.clear()
        self.events.clear()

    def update(self, candidates, pool, enrolled, now: float, first: int):
        """Never build ten minutes of evidence across a stale or changed binding."""
        self.selected.clear()
        current, stale = {}, set(enrolled)
        # An admitted group always wins. Don't choose whichever score is higher.
        for active, group, limit in ((True, candidates, 6), (False, pool, MAX_TRACKED)):
            for c in islice(group, limit):
                if not _live(c, now):
                    if active and isinstance(c, Candidate) and _valid(c.mint):
                        stale.add(c.mint)
                    continue
                previous = current.get(c.mint)
                if previous and (previous.pair, previous.dex_id, previous.quote_mint) != (c.pair, c.dex_id, c.quote_mint):
                    stale.add(c.mint)
                if not previous or previous.observed_at < c.observed_at:
                    current[c.mint] = c
                if active:
                    self.selected.add(c.mint)
        old = self.tracked
        nxt = {}
        for mint, c in current.items():
            if mint in stale or len(nxt) >= MAX_TRACKED:
                continue
            previous = old.get(mint)
            if previous and c.observed_at < previous.observed:
                stale.add(mint)
                continue
            # Begin on a new second so previously queued posts cannot count.
            since = max(first, int(now) + 1)
            if (previous and previous.pair == c.pair and previous.venue == c.dex_id
                    and previous.quote == c.quote_mint and fresh(previous.observed, now, MAX_AGE)):
                since = previous.since
            nxt[mint] = _Listing(c.pair, since, c.observed_at, c.dex_id, c.quote_mint)
        # Keep a rotating market only for the lifetime of its original quote.
        for mint, item in old.items():
            if (mint not in current and mint not in stale and len(nxt) < MAX_TRACKED
                    and fresh(item.observed, now, MAX_AGE)):
                nxt[mint] = item
        self.tracked = nxt
        self.selected.intersection_update(nxt)
        self.prune(int(now))

    def prune(self, through: int, received_until: int | None = None):
        """Trim against the published cutoff. A slow response must not shorten the baseline."""
        latest = through if received_until is None else received_until
        self.events = {key: row for key, row in self.events.items()
                       if (item := self.tracked.get(row["mint"])) is not None
                       and max(item.since, through - tg._WINDOW) <= row["posted_at"] <= latest}

    def ingest(self, update, bot, first, end, group_events, *, coverage_end: int | None = None,
               withdrawals: tg.Withdrawals | None = None):
        msg = update.get("message") if isinstance(update, dict) else None
        stamp = msg.get("date") if isinstance(msg, dict) else None
        eligible = (frozenset(m for m, item in self.tracked.items() if item.since <= stamp)
                    if type(stamp) is int else frozenset())
        ingest_direct(self.events, update, eligible, bot, first, end,
                      revoke_also=group_events, coverage_end=coverage_end, withdrawals=withdrawals)
        if len(self.events) > MAX_ACCEPTED:
            raise tg.TelegramUnavailable("bot queue overloaded")

    def summary(self, through: int):
        total = sum(through - tg._WINDOW <= row["posted_at"] < through
                    for row in self.events.values())
        return f"{len(self.tracked)} tracked · {total} accepted in 10 min"

    def progress(self, mint: str, through: int, first: int, now: float):
        """Only describe this uninterrupted listing. No input to a ballot."""
        listing = self.tracked.get(mint)
        if not listing or mint not in self.selected or not fresh(listing.observed, now, MAX_AGE):
            return {}
        start = max(listing.since, first, through - tg._WINDOW)
        previous, current = set(), set()
        for row in self.events.values():
            if row["mint"] == mint and start <= row["posted_at"] < through:
                target = previous if row["posted_at"] < through - 300 else current
                target.add(row["sender_id"])
        return {"seconds": max(0, through - start), "previous": len(previous),
                "current": len(current)}

    def sample(self, mint: str, through: int, first: int, now: float):
        listing = self.tracked.get(mint)
        if not listing or mint not in self.selected or not fresh(listing.observed, now, MAX_AGE):
            return [], through, "Direct mint unavailable"
        if through - max(first, listing.since) < tg._WINDOW:
            return [], through, "Direct opt-ins warming up (10m)"
        rows = [row.copy() for row in self.events.values() if row["mint"] == mint
                and through - tg._WINDOW <= row["posted_at"] < through]
        return rows, through, "" if rows else "No direct opt-ins for this mint"
