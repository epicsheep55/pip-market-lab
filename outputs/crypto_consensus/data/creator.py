"""Bounded, read-only corroboration of prior Solana launches.

A local creator index provides leads and adverse observations only. A zero on
the direct-sale screen needs a complete bounded set of finalized transactions,
independent reports, matching launches, positive acquired token balances and
recent activity on each prior market. A gap or unexplained outflow blocks it.
"""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import hashlib
import json
import math
import re
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass, field, replace
from datetime import datetime
from email.utils import parsedate_to_datetime
from os import getenv
from pathlib import Path
from weakref import WeakKeyDictionary, WeakValueDictionary

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.transaction_status import InstructionErrorFieldless, TransactionErrorFieldless

from agents.proof import recent_sale
from core.models import MAX_AGE, Candidate
from data import launch_origin
from data.migration import canonical_pump_address
from data.volume_windows import WINDOW
from data.issuer_status import (DEEP_DETAIL_LIMIT, DEEP_SIGNATURE_LIMIT, OFF_CURVE,
                                PUBLIC_DETAILS, PUBLIC_SIGNATURES, PUMP_SHARING)

_DB = Path(__file__).resolve().parents[1] / "runtime" / "evidence" / "launches.sqlite3"
_RPC = "https://api.mainnet-beta.solana.com"
_RUG = "https://api.rugcheck.xyz/v1/tokens"
_DEX = "https://api.dexscreener.com/tokens/v1/solana"
_SPL = ("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")
_SYSTEM_PROGRAM = str(Pubkey.default())
_EMPTY_SIGNATURE = str(Signature.default())
# Only the SDK's fieldless variants have plain string encodings. Payloads
# such as InstructionError require additional validation below.
_TX_ERRORS = frozenset(k for k, v in vars(TransactionErrorFieldless).items()
                       if isinstance(v, TransactionErrorFieldless))
_IX_ERRORS = frozenset(k for k, v in vars(InstructionErrorFieldless).items()
                       if isinstance(v, InstructionErrorFieldless))
_PAGE_ROWS = 1_000
_HISTORY = _PAGE_ROWS - 1  # One-shot/custom calls cannot spend additional requests.
_MAX_SUCCESSES = 240
_LONG_PUBLIC = PUBLIC_DETAILS
# On-demand reads keep the original lifetime. Larger idle reviews may use
# a day of immutable facts, never a day of prices, history heads or approvals.
_ACTIVITY_TTL = 2 * 3600
_DEEP_TTL = 24 * 3600
_WALK_TTL = 90
_PAGES_PER_TURN = 5
_RPC_PER_MINUTE = 18
_ORIGIN_TRANSACTION = ContextVar("origin_transaction", default=False)
# At most one immutable observation per RPC. Even if the entire budget goes
# to long reviews, a productive issuer must not lose progress to eviction.
_ACTIVITY_LIMIT = _RPC_PER_MINUTE * ((_DEEP_TTL + MAX_AGE) // 60 + 1)
_HistoryKeys = tuple[int, bytes]
_RETENTION = 90 * 86400
_MAX_BODY = 750_000
_WAIT = 3.25
_JOBS = 6  # Maximum scanner batch size. No unbounded issuer backlog.
_RECHECK_LIFETIME = 600
_RECHECK_COOLDOWN = 300
_ORIGIN_NOTE = "Creator: finalized Pump launch signer verified"
_HTTP_ERRORS = (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, TypeError,
                KeyError, IndexError, AttributeError, OverflowError, RecursionError)


def _address(v: object) -> bool:
    if not isinstance(v, str) or not 32 <= len(v) <= 44:
        return False
    try:
        return str(Pubkey.from_string(v)) == v
    except ValueError:
        return False


def _signer_problem(c: Candidate) -> str:
    # Pump's create_fee_sharing_config can replace a coin's current
    # creator field with this exact mint-specific address. No fee account,
    # recipient or transaction payer is a substitute for the launch signer.
    # https://github.com/pump-fun/pump-public-docs/blob/main/docs/instructions/CREATOR_FEE_SHARING.md
    if _address(c.mint):
        if launch_origin.sharing_address(c.mint) == c.creator:
            return PUMP_SHARING
    return OFF_CURVE


def _can_sign_launch(owner: str) -> bool:
    """Only a possible external signer warrants our direct launch-history check.

    A program can authorize a PDA inside a CPI. That does not supply the
    outer transaction signature required for this particular check. A
    positive result here proves neither control nor a clean history.
    """
    return (_address(owner) and owner != _SYSTEM_PROGRAM
            and Pubkey.from_string(owner).is_on_curve())


def _check(valid: bool):
    if not valid:
        raise ValueError("incomplete creator history")


def _unique(pairs):
    record = dict(pairs)
    _check(len(record) == len(pairs))
    return record


def _stamp(v: str) -> float:
    dt = datetime.fromisoformat(v)
    _check(dt.tzinfo is not None and 0 < dt.timestamp() <= time.time())
    return dt.timestamp()


def _eligible(c: Candidate) -> bool:
    now = time.time()
    return (c.source == "live" and _address(c.mint) and _address(c.creator)
            and c.creator not in (c.mint, _SYSTEM_PROGRAM) and type(c.audit_at) in (float, int)
            and 0 <= now - c.audit_at <= 600 and type(c.observed_at) in (float, int)
            and 0 <= now - c.observed_at <= MAX_AGE)


def _note(c: Candidate, message: str, *, count: int | None = None,
          checked: float | None = None, **updates) -> Candidate:
    """Only corroborated history can set dev_at and supply a pair of zeroes."""
    notes = c.notes
    if checked is not None:
        notes = tuple(n for n in notes if n != "Creator: incomplete history")
    return replace(c, notes=(*notes, "Creator check: " + message),
                   dev_status=message, dev_at=checked, dev_prior_launches=count, **updates)


def _without_clearance(c: Candidate) -> Candidate:
    """A summary, unsupported zero or previous review cannot clear this ballot."""
    return replace(c, dev_rugs=c.dev_rugs or None, dev_dumps=c.dev_dumps or None,
                   dev_at=None, dev_prior_launches=None)


def _permissions(c: Candidate) -> str:
    if c.mint_disabled is False or c.freeze_disabled is False:
        return "mint or freeze authority still active"
    if c.mint_disabled is not True or c.freeze_disabled is not True:
        return "mint and freeze permissions not verified"
    if c.contract_safe is not True:
        return "current contract risk check incomplete or failed"
    return ""


class _CreatorConflict(ValueError):
    """A known mint cannot be reassigned to another deployer."""


class _Incomplete(ValueError):
    """A fixed public diagnostic. Never format remote text or keys into it."""


class _Backoff(_Incomplete):
    """An interrupted page can resume on a later ballot within the normal cap."""


class _Transient(str):
    """A retryable provider interruption, distinct from a negative report."""


@dataclass(slots=True)
class CreatorWarnings:
    """Per-ballot lower bounds. Only a validated warning can survive a timeout."""

    rugs: int = 0
    sales: int = 0
    _prior: dict[str, _Prior] = field(default_factory=dict, init=False, repr=False)

    def retain(self, rugged: bool, sold: bool) -> None:
        self.rugs += int(rugged)
        self.sales += int(sold)

    def prior(self, mint: str, value):
        """Merge only adverse facts for this ballot, once per mint and flag."""
        old = self._prior.get(mint)
        if not isinstance(value, _Prior) or not (value.rugged or value.dumped):
            return old or value
        if old and (old.rugged or not value.rugged) and (old.dumped or not value.dumped):
            return old
        self.retain(value.rugged and not (old and old.rugged),
                    value.dumped and not (old and old.dumped))
        if old:
            value = _Prior(value.rugged or old.rugged, value.dumped or old.dumped)
        self._prior[mint] = value
        return value

    def incomplete(self, c: Candidate, reason: str) -> Candidate:
        rugs = max(self.rugs, c.dev_rugs or 0) or None
        sales = max(self.sales, c.dev_dumps or 0) or None
        if rugs or sales:
            reason += " · confirmed warning retained"
        return _note(c, reason, dev_rugs=rugs, dev_dumps=sales)


def _index(creator: str, mint: str, detected: float, rugged: bool, sale: bool,
           *, rug_until: float = 0, sale_until: float = 0, signer: str = ""):
    """Only provider-confirmed mints. Never persist an absence of red flags as proof."""
    now = int(time.time())
    _DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(_DB, timeout=.35, isolation_level=None)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS launches (mint TEXT PRIMARY KEY, creator TEXT,"
                   " detected REAL, seen INTEGER, rug INTEGER, sale INTEGER)")
        db.execute("CREATE INDEX IF NOT EXISTS by_creator ON launches(creator, detected)")
        # Older launch rows combine direct reports with tape flags. They cannot
        # establish a fresh same-mint sale. Keep exact expirations separately.
        db.execute("CREATE TABLE IF NOT EXISTS mint_warnings (mint TEXT PRIMARY KEY,"
                   " creator TEXT, rug_until REAL, sale_until REAL)")
        # Preserve the original provider binding and its flags. The optional
        # on-chain association supplies leads and adverse facts only. It is
        # never used to identify the current signer or prove a clean history.
        db.execute("CREATE TABLE IF NOT EXISTS pump_signers (mint TEXT PRIMARY KEY,"
                   " creator TEXT, signer TEXT)")
        db.execute("CREATE INDEX IF NOT EXISTS by_signer ON pump_signers(signer)")
        prior = db.execute("SELECT creator FROM launches WHERE mint=?", (mint,)).fetchone()
        if prior is not None and prior != (creator,):
            raise _CreatorConflict()
        if signer:
            _check(_can_sign_launch(signer) and creator == launch_origin.sharing_address(mint))
            binding = db.execute("SELECT creator,signer FROM pump_signers WHERE mint=?", (mint,)).fetchone()
            if binding is not None and binding != (creator, signer):
                raise _CreatorConflict()
            db.execute("INSERT OR IGNORE INTO pump_signers VALUES (?,?,?)", (mint, creator, signer))
        db.execute("INSERT INTO launches VALUES (?,?,?,?,?,?) ON CONFLICT(mint) DO UPDATE SET "
                   "seen=excluded.seen,rug=max(rug,excluded.rug),sale=max(sale,excluded.sale)",
                   (mint, creator, detected, now, int(rugged), int(sale)))
        db.execute("DELETE FROM launches WHERE seen < ?", (now - _RETENTION,))
        db.execute("DELETE FROM launches WHERE rowid IN "
                   "(SELECT rowid FROM launches ORDER BY seen DESC, rowid DESC LIMIT -1 OFFSET 4096)")
        at = time.time()
        if rug_until >= at or sale_until >= at:
            db.execute("INSERT INTO mint_warnings VALUES (?,?,?,?) ON CONFLICT(mint) DO UPDATE SET "
                       "rug_until=max(rug_until,excluded.rug_until),"
                       "sale_until=max(sale_until,excluded.sale_until) WHERE creator=excluded.creator",
                       (mint, creator, rug_until, sale_until))
        db.execute("DELETE FROM mint_warnings WHERE max(rug_until,sale_until) < ? "
                   "OR mint NOT IN (SELECT mint FROM launches)", (at,))
        db.execute("DELETE FROM pump_signers WHERE mint NOT IN (SELECT mint FROM launches)")
        rows = db.execute("SELECT mint,rug,sale FROM launches WHERE "
                          "(creator IN (?,?) OR mint IN (SELECT mint FROM pump_signers WHERE signer=?)) "
                          "AND mint<>? AND detected < ? AND seen <= ? ORDER BY detected DESC",
                          (creator, signer or creator, signer or creator, mint, detected, now)).fetchall()
        rows.extend(db.execute("SELECT mint, rug_until>=?, sale_until>=? FROM mint_warnings "
                               "WHERE mint=? AND creator=?", (at, at, mint, creator)))
        db.commit()
    _check(all(_address(m) and r in (0, 1) and s in (0, 1) for m, r, s in rows))
    return rows


@dataclass(frozen=True, slots=True)
class _Activity:
    slot: int
    launches: tuple[str, ...]
    acquired: tuple[str, ...]
    decreases: tuple[str, ...]
    # Populated only when the independent, full history walk revisits
    # a previously resolved launch and validates the same user again.
    origin: launch_origin.Origin | None = None


@dataclass(frozen=True, slots=True)
class _Backlog:
    creator: str
    events: tuple[tuple[str, int], ...]
    page: _HistoryKeys
    interrupted: bool = False
    # A public request limit can interrupt a page before its first detail
    # or on its last ordinary retry. Require new work before promotion.
    stalled: bool = False


_Record = tuple[str, int, bool]  # Validated signature, slot, succeeded.


@dataclass(frozen=True, slots=True)
class _Walk:
    # Never keep transaction payloads or provider error messages.
    records: tuple[_Record, ...]
    sampled: float
    until: float


@dataclass
class _State:
    active: bool = False
    jobs: dict[str, asyncio.Task] = field(default_factory=dict)
    prefetching: set[str] = field(default_factory=set)
    preflight: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(2))
    rpc_slots: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(3))
    transactions: asyncio.Lock = field(default_factory=asyncio.Lock)
    waiting: dict[asyncio.Event, int] = field(default_factory=dict)
    lookups: WeakValueDictionary = field(default_factory=WeakValueDictionary)
    calls: dict[str, list[float]] = field(default_factory=dict)
    resume: dict[str, float] = field(default_factory=dict)
    # Finalized signatures only. Keep derived observations, never raw responses.
    evidence: dict[tuple, tuple[float, _Activity]] = field(default_factory=dict)
    # A continuity fingerprint can only block a review, never authorize one.
    # None marks overflow, which a later short response cannot undo.
    history_seen: dict[str, tuple[float, _HistoryKeys | None]] = field(default_factory=dict)
    # A partial walk cannot feed a vote. Only an unexpired prefix can resume.
    walks: dict[str, _Walk] = field(default_factory=dict)
    # An expired or interrupted prefix still rules out shorter reconstructions.
    prefixes: dict[str, tuple[float, tuple[tuple[str, _HistoryKeys], ...]]] = field(default_factory=dict)
    deep: dict[str, tuple[float]] = field(default_factory=dict)
    summaries: dict[tuple, tuple[float, object]] = field(default_factory=dict)
    sampled: dict[tuple, float] = field(default_factory=dict)
    rechecks: dict[tuple[str, str], tuple[float, int]] = field(default_factory=dict)
    retried: dict[tuple[str, str], tuple[float, int]] = field(default_factory=dict)
    backlog: dict[tuple[str, str], _Backlog] = field(default_factory=dict)
    claimed: dict[tuple[str, str], tuple[float, int, _Backlog]] = field(default_factory=dict)
    # None means ordinary one-shot reads. False means a paused scanner.
    long_reads: bool | None = None
    # Temporary research priority. No vote, amount or transaction is retained.
    focus: dict[tuple[str, str], tuple[float, str]] = field(default_factory=dict)
    short_turns: int = 0
    # Mutable fee-sharing accounts never become signers. Only the original
    # finalized transaction can resolve the role on a subsequent review.
    origins: dict[tuple, tuple[float, launch_origin.Origin | None]] = field(default_factory=dict)
    # A zero marks an already consumed invitation. Never auto-renew it on
    # a later high score or keep one beyond the discovery it belongs to.
    origin_focus: dict[tuple, float] = field(default_factory=dict)
    next_origin: float = 0

    def lookup(self, key):
        """Coalesce concurrent requests without retaining completed locks or clients."""
        return self.lookups.setdefault(key, asyncio.Lock())

    def cached(self, key):
        # A peer lookup or a queued history page may have crossed its deadline
        # since the last prune. Never hand the next caller an expired response.
        item = self.summaries.get(key)
        if item is not None and item[0] > time.monotonic():
            return item[1]
        self.summaries.pop(key, None)
        self.sampled.pop(key, None)
        return None

    def _wake(self):
        if self.waiting and not any(t.is_set() for t in self.waiting):
            min(self.waiting, key=self.waiting.get).set()

    @asynccontextmanager
    async def detail_turn(self, remaining):
        """Finish the shortest ready page first, FIFO on ties. No preemption."""
        ticket = asyncio.Event()
        self.waiting[ticket] = remaining
        try:
            # Yield once to preflights that have already completed on this tick.
            await asyncio.sleep(0)
            self._wake()
            await ticket.wait()
            async with self.transactions:
                yield
        finally:
            self.waiting.pop(ticket, None)
            self._wake()

    def prune(self):
        now = time.monotonic()
        for owner, walk in list(self.walks.items()):
            if walk.until <= now:
                del self.walks[owner]
        for cache, maximum in ((self.evidence, _ACTIVITY_LIMIT), (self.history_seen, _ACTIVITY_LIMIT),
                               (self.prefixes, _ACTIVITY_LIMIT), (self.deep, _ACTIVITY_LIMIT),
                               (self.summaries, 100), (self.rechecks, 32), (self.retried, 32),
                               (self.claimed, 32), (self.focus, 6), (self.origins, 256)):
            stale = [k for k, v in cache.items() if v[0] <= now]
            for k in stale:
                del cache[k]
            while len(cache) > maximum:
                cache.pop(next(iter(cache)))
        for key in self.origin_focus.keys() - self.origins.keys():
            del self.origin_focus[key]
        for key in self.sampled.keys() - self.summaries.keys():
            del self.sampled[key]
        for key in self.backlog.keys() - self.rechecks.keys():
            del self.backlog[key]
        for key, job in list(self.backlog.items()):
            if not _can_sign_launch(job.creator):
                del self.backlog[key]
                self.rechecks.pop(key, None)
                self.focus.pop(key, None)

    def take(self, source: str):
        now = time.monotonic()
        # DEX follow-ups share the existing nine extra report requests per minute.
        bucket = "rpc" if source == "rpc" else "rug"
        recent = self.calls[bucket] = [t for t in self.calls.get(bucket, ()) if 0 <= now - t < 60]
        if now < self.resume.get(source, 0) or len(recent) >= (_RPC_PER_MINUTE if bucket == "rpc" else 9):
            raise _Backoff("provider cooling down, retry on a later scan")
        recent.append(now)


_states: WeakKeyDictionary[httpx.AsyncClient, _State] = WeakKeyDictionary()


def public_history(client: httpx.AsyncClient, *, idle: bool) -> None:
    """Opt the continuous watch client into bounded, public-only long reads."""
    state = _states.setdefault(client, _State())
    state.long_reads = None if getenv("CREATOR_RPC_URL", "").strip() else idle is True
    if not state.long_reads:
        state.walks.clear()
        state.focus.clear()
        for scope in state.origin_focus:
            state.origin_focus[scope] = 0
        state.short_turns = 0


def _long_allowed(state: _State) -> bool:
    return state.long_reads is True and not getenv("CREATOR_RPC_URL", "").strip()


def _origin_scope(c: Candidate, report: dict):
    """Never resolve an arbitrary off-curve label or an unrelated pool."""
    if (not isinstance(report, dict) or c.token_program != _SPL[1]
            or report.get("tokenProgram") != c.token_program or report.get("mint") != c.mint
            or not _eligible(c) or canonical_pump_address(c) is not True
            or report.get("creator") != launch_origin.sharing_address(c.mint)):
        return None
    when = report.get("detectedAt")
    if not isinstance(when, str) or not 1 <= len(when) <= 48:
        return None
    return c.mint, c.pair, c.quote_mint, report["creator"], when


def _cached_origin(state: _State, c: Candidate, report: dict) -> launch_origin.Origin | None:
    scope = _origin_scope(c, report)
    if scope is None or not _long_allowed(state):
        return None
    until, proof = state.origins.get(scope, (0, None))
    if (until > time.monotonic() and isinstance(proof, launch_origin.Origin)
            and proof.scope == scope and c.creator in (scope[3], proof.signer)):
        return proof
    return None


def resolved_creator(client, c: Candidate, report: dict) -> str:
    """Only a finalized, exact launch can change the signer for a fresh tape."""
    try:
        state = _states.get(client)
        if state is not None and _long_allowed(state):
            proof = _cached_origin(state, c, report)
            if proof is not None:
                return proof.signer
    except _HTTP_ERRORS:
        pass
    return ""


def focus_review(client: httpx.AsyncClient, c: Candidate) -> None:
    """A near pass can prioritize spare reads, never a future approval."""
    if not isinstance(client, httpx.AsyncClient):
        # A local ballot-only client has no HTTP history queue.
        return
    state = _states.get(client)
    if not state or not _long_allowed(state) or not _eligible(c):
        return
    key = c.mint, c.pair
    if (c.dev_status == PUMP_SHARING and c.token_program == _SPL[1]
            and not (c.dev_at or c.dev_rugs or c.dev_dumps) and recent_sale(c, time.time())
            and c.quote_full is True and c.quote_status == "verified"
            and c.quote_pool == c.pair and c.quote_mint_in_scope == c.mint
            and canonical_pump_address(c) is True and _signer_problem(c) == PUMP_SHARING):
        # The caller has a veto-free near pass. The origin may still be in
        # flight. Tie the invitation to this provider's exact discovery.
        tick = time.monotonic()
        for scope in reversed(state.origins):
            if (scope[:4] == (c.mint, c.pair, c.quote_mint, c.creator)
                    and state.origins[scope][0] > tick):
                state.origin_focus.setdefault(scope, tick + 90)
                break
    job = state.backlog.get(key)
    if job and job.creator == c.creator and _queued(state, key, job):
        state.focus[key] = time.monotonic() + 300, c.creator
        state.prune()


async def close_creator_reads(client: httpx.AsyncClient) -> None:
    """Cancel optional in-flight history reads before the scan client closes."""
    state = _states.pop(client, None)
    if state is not None and state.jobs:
        tasks = tuple(state.jobs.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def creator_rechecks(client: httpx.AsyncClient, *, foreground=False) -> tuple[tuple[str, str], ...]:
    """Only match IDs. No prices, flags or votes survive into a later shortlist."""
    state = _states.get(client)
    if state is None:
        return ()
    state.prune()
    # Finish the shortest checks first. Keep arrival order on ties.
    return tuple(k for k in sorted(state.rechecks, key=lambda k: state.rechecks[k][1])
                 if k not in state.backlog or not (foreground or state.backlog[k].interrupted))


def origin_rechecks(client: httpx.AsyncClient) -> tuple[tuple[str, str], ...]:
    """One newly identified pair, behind existing issuer and X rechecks."""
    state = _states.get(client)
    if not state or not _long_allowed(state) or client.is_closed:
        return ()
    tick = time.monotonic()
    for scope in sorted(state.origin_focus, key=state.origin_focus.get):
        if not tick < state.origin_focus[scope] <= tick + 90:
            continue
        until, proof = state.origins.get(scope, (0, None))
        if (until > tick and isinstance(proof, launch_origin.Origin) and proof.scope == scope
                and scope[:2] not in state.rechecks and scope[:2] not in state.backlog):
            return (scope[:2],)
    return ()


def claim_rechecks(client: httpx.AsyncClient, chosen: list[Candidate]) -> None:
    """Selections by ordinary rank also consume an outstanding retry."""
    state = _states.get(client)
    if state is None:
        return
    for c in chosen:
        key = (c.mint, c.pair)
        for scope in state.origin_focus:
            if scope[:2] == key:
                state.origin_focus[scope] = 0
        job = state.backlog.get(key)
        if job and job.creator in state.prefetching and c.creator in ("", job.creator):
            # A foreground waiter will join this issuer's shielded prefetch.
            # Leave the collector in charge of progress and malformed replies.
            continue
        retry = state.rechecks.pop(key, None)
        job = state.backlog.pop(key, None)
        state.claimed.pop(key, None)
        if retry is not None:
            state.retried[key] = time.monotonic() + _RECHECK_COOLDOWN, retry[1]
            if job is not None:
                # Ordinary ranking can select a long job before the spare
                # reader finishes. Keep its original deadline only to recover
                # from a transient interruption of this same inspection.
                state.claimed[key] = retry[0], retry[1], job


def _same_page(state: _State, job: _Backlog, tick: float) -> bool:
    seen = state.history_seen.get(job.creator)
    return bool(seen and seen[0] > tick and seen[1] == job.page)


def _long_slot(state: _State, key: tuple[str, str], tick: float) -> bool:
    """A short page growing past the threshold needs a free extended slot."""
    reserved = {k for k, job in state.backlog.items() if len(job.events) > _MAX_SUCCESSES
                and state.rechecks.get(k, (0,))[0] > tick}
    reserved.update(k for k, (expiry, _, job) in state.claimed.items()
                    if expiry > tick and len(job.events) > _MAX_SUCCESSES)
    return key in reserved or len(reserved) < 6


def _resume_interrupted(state: _State, c: Candidate, *, progressed=False, deferred=False) -> None:
    """Restore public work only. A stalled review earns no ballot reservation."""
    key = c.mint, c.pair
    held = state.claimed.pop(key, None)
    if (not held or key in state.rechecks or len(state.rechecks) >= 32
            or getenv("CREATOR_RPC_URL", "").strip() or not _eligible(c)):
        return
    expiry, claimed, job = held
    tick = time.monotonic()
    if expiry <= tick or job.creator != c.creator:
        return
    if not _same_page(state, job, tick):
        # Extended pages must defer bulk reads, so a refreshed head cannot
        # make foreground progress. _signatures already checked the complete
        # page suffix, including any failed rows. A failed-only prepend keeps
        # the success list identical. Ordinary retries still need progress.
        marker = state.history_seen.get(c.creator)
        events = state.cached(("history", c.creator))
        extended = (deferred and _long_allowed(state) and isinstance(events, list)
                    and _MAX_SUCCESSES < len(events) <= _LONG_PUBLIC)
        if (not (progressed or extended) or not marker or marker[0] <= tick or not marker[1]
                or marker[1][0] <= job.page[0] or not isinstance(events, list)
                or (not extended and len(events) <= len(job.events))
                or tuple(events[-len(job.events):]) != job.events):
            return
        job = _Backlog(c.creator, tuple(events), marker[1])
    left = sum(not _observed(state, c.creator, item) for item in job.events)
    if left > 6 or (job.stalled and left == claimed):
        if len(job.events) > _MAX_SUCCESSES and not _long_slot(state, key, tick):
            return
        # Preserve the original watermark until the total outstanding work
        # actually falls below it. New activity earns no deadline extension.
        state.rechecks[key] = expiry, claimed
        state.backlog[key] = replace(job, interrupted=True)


def _queued(state: _State, key: tuple[str, str], job: _Backlog) -> bool:
    if state.backlog.get(key) is not job:
        return False
    tick = time.monotonic()
    if _same_page(state, job, tick) and state.rechecks.get(key, (0,))[0] > tick:
        return True
    state.backlog.pop(key, None)
    state.rechecks.pop(key, None)
    return False


def _requires_idle(job: _Backlog) -> bool:
    # A busy address with many failed signatures may have very few details.
    return job.stalled or len(job.events) > _MAX_SUCCESSES or job.page[0] >= _PAGE_ROWS


def _spare_reads(state: _State) -> int:
    tick = time.monotonic()
    if tick < state.resume.get("rpc", 0):
        return 0
    recent = sum(0 <= tick - t < 60 for t in state.calls.get("rpc", ()))
    return max(0, _RPC_PER_MINUTE - recent - 4)


def _defer_stalled(state: _State, c: Candidate) -> None:
    """Keep a validated page after a transient stop, without earning a scan."""
    key = c.mint, c.pair
    if (not _long_allowed(state) or not _eligible(c) or not _can_sign_launch(c.creator)
            or not _address(c.pair)
            or c.mint == c.pair or key in state.rechecks or key in state.claimed
            or len(state.rechecks) >= 32 or sum(j.stalled for j in state.backlog.values()) >= _JOBS):
        return
    page = ("history", c.creator)
    events = state.cached(page)
    marker = state.history_seen.get(c.creator)
    tick = time.monotonic()
    if (not isinstance(events, list) or not 2 <= len(events) <= _MAX_SUCCESSES
            or not marker or marker[0] <= tick or not marker[1]):
        return
    left = sum(not _observed(state, c.creator, item) for item in events)
    until, claimed = state.retried.get(key, (0, 0))
    # Newly started pages have no completed details. A final retry must
    # already have made progress and owe exactly the previously claimed work.
    if until > tick:
        if not (0 < left <= 6 and left == claimed and left < len(events)):
            return
    elif left != len(events):
        return
    # No-progress jobs may only use the original signature-cache lifetime.
    state.rechecks[key] = state.summaries[page][0], left
    state.backlog[key] = _Backlog(c.creator, tuple(events), marker[1],
                                  interrupted=True, stalled=True)


def continue_history(client: httpx.AsyncClient, current: list[Candidate],
                     reviewed: list[Candidate]) -> int:
    """Use spare public reads on one long issuer review without reserving a vote slot.

    Only previously validated finalized signatures may be fetched. No saved
    price, history list, ballot or risk assessment can approve a later review.
    The next normal inspection still needs fresh identity and launch proofs.
    """
    state = _states.get(client)
    if (not state or not state.backlog or client.is_closed
            or getenv("CREATOR_RPC_URL", "").strip()):
        return 0
    state.prune()
    now = time.time()
    available = {(c.mint, c.pair): c.creator for c in current if c.source == "live"
                 and 0 <= now - c.observed_at <= MAX_AGE}
    selected = {(c.mint, c.pair) for c in reviewed}
    # Skip obsolete or already-completed pages before assigning this scan's
    # only spare reader. Several markets can share the same creator.
    costs = {}
    for key, job in list(state.backlog.items()):
        if available.get(key) not in ("", job.creator) or not _queued(state, key, job):
            continue
        long = len(job.events) > _MAX_SUCCESSES
        if _requires_idle(job) and not _long_allowed(state):
            continue
        if not long and key in selected:
            # Only long pages defer all bulk work during selection. A short
            # page stopped just now must not immediately retry the same call.
            continue
        remaining = sum(not _observed(state, job.creator, event) for event in job.events)
        if remaining <= 6 and (not job.stalled or remaining < state.rechecks[key][1]):
            state.backlog.pop(key, None)
            state.rechecks[key] = state.rechecks[key][0], remaining
            continue
        # A page one spare batch away from a foreground retry gets priority
        # by remaining work, even if its original history was long.
        focus = state.focus.get(key, (0, ""))[1] == job.creator
        costs[key] = ((0, remaining, job.stalled, state.rechecks[key][0], long) if remaining <= 12
                      else (1, long, not focus, job.stalled, remaining))
    queue = sorted(costs, key=costs.get)
    if not state.focus:
        state.short_turns = 0
    if not queue or len(state.jobs) >= _JOBS:
        return len(queue)
    # Another mint from the first issuer can already be in flight. Give the
    # single spare slot to an independent pending page instead of wasting it.
    key = next((k for k in queue if state.backlog[k].creator not in state.jobs), None)
    if key is None:
        return len(queue)
    # A long page with a recent seven-vote, veto-free setup could wait
    # forever behind a stream of shorter issuers. After two contested
    # spare batches, let one such page use the next existing batch. A page
    # within one batch of a foreground review always remains first.
    focused = next((k for k in queue if costs[k][:3] == (1, True, False)
                    and state.backlog[k].creator not in state.jobs), None)
    contested = focused is not None and costs[key][:2] == (1, False)
    if contested and state.short_turns >= 2:
        key = focused
    job = state.backlog[key]
    pending = tuple(state.jobs.values())

    async def collect():
        try:
            async with asyncio.timeout(21):
                # Yield to normal work. A timeout cannot cancel those jobs.
                if pending:
                    _, running = await asyncio.wait(pending, timeout=7)
                    if running:
                        return [], "foreground creator review in progress"
                async with state.transactions:
                    if (state.active or not _queued(state, key, job)
                            or (_requires_idle(job) and not _long_allowed(state))):
                        return [], "creator review moved on"
                    budget = min(6, _spare_reads(state))
                    if not budget:
                        return [], "creator reads deferred"
                    missing = [k for k in job.events if not _observed(state, job.creator, k)]
                    if (len(missing) <= 6
                            and (not job.stalled or len(missing) < state.rechecks[key][1])):
                        state.rechecks[key] = state.rechecks[key][0], len(missing)
                        state.backlog.pop(key, None)
                        return [], "refresh creator history"
                    if contested and key != focused:
                        state.short_turns = min(2, state.short_turns + 1)
                    elif key == focused:
                        state.short_turns = 0
                    for start in range(0, min(len(missing), budget), 2):
                        if (not _queued(state, key, job)
                                or (_requires_idle(job) and not _long_allowed(state))):
                            break
                        tasks = [_activity(client, state, _RPC, job.creator, k, spare=True)
                                 for k in missing[start:min(start + 2, budget)]]
                        results = await asyncio.gather(*tasks)
                        if any(results):
                            if (state.backlog.get(key) is job
                                    and any(r and not isinstance(r, _Backoff) for r in results)):
                                # A malformed record cannot benefit from eager retries.
                                state.rechecks.pop(key, None)
                                state.backlog.pop(key, None)
                            break
                    left = sum(not _observed(state, job.creator, k) for k in job.events)
                    if _queued(state, key, job) and left < min(len(missing), state.rechecks[key][1]):
                        state.rechecks[key] = time.monotonic() + _RECHECK_LIFETIME, left
                        if left <= 6:
                            state.backlog.pop(key, None)
                        elif job.interrupted:
                            state.backlog[key] = replace(job, interrupted=False, stalled=False)
        except (TimeoutError, *_HTTP_ERRORS, RuntimeError):
            pass
        # A foreground lookup for the same issuer may join this task.
        # Never return a transaction list to a ballot from this path.
        return [], "creator history prefetch only"

    def done(finished):
        if state.jobs.get(job.creator) is finished:
            del state.jobs[job.creator]
            state.prefetching.discard(job.creator)
        if not finished.cancelled():
            finished.exception()

    task = state.jobs[job.creator] = asyncio.create_task(collect(), name="creator-public-history")
    state.prefetching.add(job.creator)
    task.add_done_callback(done)
    return len(queue)


def _delay(header: str) -> float:
    try:
        delay = float(header)
    except ValueError:
        try:
            dt = parsedate_to_datetime(header)
            delay = dt.timestamp() - time.time() if dt.tzinfo else 60
        except (ValueError, TypeError, OSError, OverflowError):
            return 60
    return min(86400, max(60, delay)) if math.isfinite(delay) else 60


async def _request(client: httpx.AsyncClient, state: _State, source: str,
                   url: str, method: str = "", params=None):
    state.take(source)
    sampled = time.time()
    options = {"json": {"jsonrpc": "2.0", "method": method, "id": 1,
                        "params": params}} if method else {}
    timeout = 7.0 if source == "rpc" else 2.8
    if (method == "getTransaction" and _ORIGIN_TRANSACTION.get()
            and url == _RPC and _long_allowed(state)):
        # Only an optional public launch lookup may wait past the normal read.
        timeout = httpx.Timeout(7.0, read=14.0)
    if method == "getSignaturesForAddress" and url == _RPC and _long_allowed(state):
        # A full public signature page can outlive the shorter ballot wait.
        # This shielded job still has its 28-second cap and the same quota.
        timeout = httpx.Timeout(7.0, read=12.0)
    max_age = 15 if method == "getSignaturesForAddress" else 60
    async with client.stream("POST" if method else "GET", url, timeout=timeout, follow_redirects=False,
                             headers={"Accept-Encoding": "identity"}, **options) as r:
        if r.status_code in (401, 402, 403, 429, 503):
            resume_at = time.monotonic() + _delay(r.headers.get("retry-after", ""))
            state.resume[source] = max(state.resume.get(source, 0), resume_at)
            if r.status_code in (429, 503):
                raise _Backoff("provider unavailable, retry on a later scan")
            raise _Incomplete("provider access denied")
        _check(r.status_code == 200 and 0 <= int(r.headers.get("content-length", "0")) <= _MAX_BODY
               and r.headers.get("content-encoding", "identity").lower() == "identity"
               and 0 <= int(r.headers.get("age", "0")) <= max_age)
        sampled -= int(r.headers.get("age", "0"))
        if "date" in r.headers:
            snapshot = parsedate_to_datetime(r.headers["date"])
            _check(snapshot.tzinfo is not None and -5 <= time.time() - snapshot.timestamp() <= max_age)
            sampled = min(sampled, snapshot.timestamp())
        raw = bytearray()
        async for chunk in r.aiter_bytes(65536):
            _check(len(raw) + len(chunk) <= _MAX_BODY)
            raw.extend(chunk)
    doc = json.loads(raw, object_pairs_hook=_unique)
    _check(isinstance(doc, list if source == "dex" else dict))
    if not method:
        return doc, sampled
    _check(doc.get("jsonrpc") == "2.0" and type(doc.get("id")) is int
           and doc["id"] == 1 and "error" not in doc and doc.get("result") is not None)
    return doc["result"], sampled


def _endpoint() -> str:
    # Never consume a paid signing or balance RPC by accident.
    raw = getenv("CREATOR_RPC_URL", "").strip() or _RPC
    url = httpx.URL(raw)
    _check(url.scheme == "https" and bool(url.host) and not url.userinfo and not url.fragment)
    return raw


@dataclass(frozen=True, slots=True)
class _Prior:
    rugged: bool
    dumped: bool
    problem: str = ""
    liquidity_only: bool = False  # Refusal detail only. Never an adverse creator flag.


def _low_liquidity_only(doc: dict) -> bool:
    """Recognize one exact vendor finding without publishing any remote text."""
    risks = doc.get("risks")
    if not isinstance(risks, list) or len(risks) != 1 or not isinstance(risks[0], dict):
        return False
    item = risks[0]
    return (item.get("level") == "danger" and item.get("name") == "Low Liquidity"
            and set(item) <= {"level", "name", "description", "score", "value"}
            and isinstance(item.get("description", ""), str)
            and isinstance(item.get("value", ""), str)
            and type(item.get("score", 0)) is int)


def _prior_warning(c, reports) -> Candidate | None:
    rugs = sum(v.rugged for v in reports)
    dumps = sum(v.dumped for v in reports)
    if not (rugs or dumps):
        return None
    return _note(c, f"prior launches flagged by RugCheck, {rugs} rug and {dumps} sale flags",
                 dev_rugs=max(c.dev_rugs or 0, rugs) or None,
                 dev_dumps=max(c.dev_dumps or 0, dumps) or None)


def _unresolved(doc: dict) -> str:
    """Reject missing authority evidence and explicit unresolved risk signals."""
    token = doc.get("token")
    if (not isinstance(token, dict) or token.get("isInitialized") is not True
            or any(k not in token or token[k] is not None or doc.get(k) is not None
                   for k in ("mintAuthority", "freezeAuthority"))):
        return "mint or freeze permissions unresolved"
    for flag in ("abandoned", "ownershipChanged", "dumped"):
        if flag in doc and doc[flag] is not False:
            return "project status or ownership unresolved"
    for key in ("events", "risks"):
        items = doc.get(key)
        if not isinstance(items, list):
            return "project events or risk assessment unavailable"
        for item in items:
            if not isinstance(item, dict):
                return "invalid event or risk assessment"
            if key == "risks" and item.get("level") not in ("info", "warn"):
                return "unresolved project risk"
            names = [item.get(field, "") for field in
                     ("name", "event", "type", "eventType", "description")]
            if not all(isinstance(s, str) for s in names):
                return "invalid event or risk assessment"
            label = re.sub("[^a-z]", "", " ".join(names).lower())
            if not label or any(word in label for word in
                                ("abandon", "ownership", "changeowner", "takeover",
                                 "setauthority", "authoritychange", "ownerchange")):
                return "project status or ownership unresolved"
    return ""


async def _report(client, state, creator, mint, warnings: CreatorWarnings | None = None):
    key = ("rug", creator, mint)
    try:
        async with state.lookup(key):
            cached = state.cached(key)
            if isinstance(cached, _Prior):
                if warnings is not None:
                    warnings.prior(mint, cached)
                return cached
            doc, sampled = await _request(client, state, "rug", f"{_RUG}/{mint}/report")
            _check(doc.get("mint") == mint and doc.get("creator") == creator
                   and doc.get("tokenProgram") in _SPL)
            rugged, dumped = doc.get("rugged") is True, doc.get("dumped") is True
            if not (rugged or dumped):
                _check(doc.get("rugged") is False)
                _stamp(doc["detectedAt"])
            problem = "" if rugged or dumped else _unresolved(doc)
            value = _Prior(rugged, dumped, problem,
                           problem == "unresolved project risk" and _low_liquidity_only(doc))
            flagged = value.rugged or value.dumped
            state.summaries[key] = time.monotonic() + (300 if flagged else 60), value
            state.sampled[key] = sampled
        # Let another ballot use the warning without waiting for local storage.
        if flagged:
            if warnings is not None:
                warnings.prior(mint, value)
            # Remember a corroborated rug even when the launch list disappears
            # on a later scan. Local persistence failures must not remove a veto.
            try:
                await asyncio.to_thread(_index, creator, mint, _stamp(doc["detectedAt"]),
                                        value.rugged, value.dumped,
                                        rug_until=sampled + WINDOW if rugged else 0,
                                        sale_until=sampled + WINDOW if dumped else 0)
            except (sqlite3.Error, OSError, TypeError, ValueError, OverflowError, KeyError):
                pass
        return value
    except _Backoff as exc:
        return _Transient(str(exc))
    except httpx.TimeoutException:
        return _Transient("prior RugCheck request timed out")
    except _Incomplete as exc:
        return str(exc)
    except _HTTP_ERRORS:
        return None


def _signature(value: object) -> bool:
    return (isinstance(value, str) and 64 <= len(value) <= 88 and value != _EMPTY_SIGNATURE
            and str(Signature.from_string(value)) == value)


def _uint(value: object, bits: int) -> bool:
    return type(value) is int and 0 <= value < 2 ** bits


def _failed_transaction(error: object) -> bool:
    """Recognize Solana TransactionError and InstructionError wire variants."""
    if isinstance(error, str):
        return error in _TX_ERRORS
    if not isinstance(error, dict) or len(error) != 1:
        return False
    label, payload = next(iter(error.items()))
    if label == "DuplicateInstruction":
        return _uint(payload, 8)
    if label in ("InsufficientFundsForRent", "ProgramExecutionTemporarilyRestricted"):
        return (isinstance(payload, dict) and len(payload) == 1
                and _uint(payload.get("account_index"), 8))
    if (label != "InstructionError" or not isinstance(payload, list) or len(payload) != 2
            or not _uint(payload[0], 8)):
        return False
    detail = payload[1]
    if isinstance(detail, str):
        return detail in _IX_ERRORS
    if not isinstance(detail, dict) or len(detail) != 1:
        return False
    # Older runtimes serialized BorshIoError with a string payload.
    return _uint(detail.get("Custom"), 32) or isinstance(detail.get("BorshIoError"), str)


def _page(rows, seen: set[str], last: int) -> list[_Record]:
    """Validate every raw row, including failed records and page boundaries."""
    _check(isinstance(rows, list) and len(rows) <= _PAGE_ROWS)
    records = []
    for row in rows:
        signature, slot = row["signature"], row["slot"]
        _check(row.get("confirmationStatus") == "finalized" and "err" in row
               and type(slot) is int and 0 < slot <= last
               and _signature(signature) and signature not in seen)
        last = slot
        seen.add(signature)
        if row["err"] is not None:
            _check(_failed_transaction(row["err"]))
        records.append((signature, slot, row["err"] is None))
    return records


def _start_origin(client, state: _State, c: Candidate, report: dict):
    """Two optional public reads at most, inside the existing idle RPC budget.

    A result belongs to a later inspection only. It cannot change this tape,
    award a YES, avoid the full history walk or supply a prior launch.
    """
    tick = time.monotonic()
    if (not _long_allowed(state) or tick < state.next_origin or client.is_closed
            or len(state.jobs) >= _JOBS or c.creator in state.jobs or _spare_reads(state) < 2
            or not recent_sale(c, time.time()) or c.dev_rugs or c.dev_dumps):
        return
    scope = _origin_scope(c, report)
    if (scope is None or c.creator != scope[3]
            or state.origins.get(scope, (0,))[0] > tick):
        return
    # At most one new discovery per ordinary 30-second scan. Reserve
    # capacity for the existing foreground and complete-history queues.
    state.next_origin = tick + 30
    state.origin_focus.pop(scope, None)
    state.origins[scope] = tick + 180, None

    async def get(method, params):
        async with state.rpc_slots:
            if not _long_allowed(state) or not _spare_reads(state) or not _eligible(c):
                raise _Backoff("launch lookup deferred")
            result, _ = await _request(client, state, "rpc", _RPC, method, params)
            return result

    async def collect():
        try:
            async with asyncio.timeout(27):
                led = launch_origin.discovery_address(c.mint)
                rows = await get("getSignaturesForAddress", [
                    led, {"commitment": "finalized", "limit": launch_origin.PAGE}])
                _check(isinstance(rows, list) and 0 < len(rows) < launch_origin.PAGE)
                records = _page(rows, set(), 2**64 - 1)
                detected = _stamp(scope[4])
                leads = []
                for (sig, slot, success), row in zip(records, rows, strict=True):
                    when = row["blockTime"]
                    _check(type(when) is int and 0 < when <= time.time())
                    if success and 0 <= detected - when <= 300:
                        leads.append((sig, slot, when))
                _check(len(leads) == 1)
                sig, slot, when = leads[0]
                caller = _ORIGIN_TRANSACTION.set(True)
                try:
                    tx = await get("getTransaction", [
                        sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1,
                              "commitment": "finalized"}])
                finally:
                    _ORIGIN_TRANSACTION.reset(caller)
                signer = launch_origin.launch_signer(tx, c.mint, c.quote_mint, when)
                activity = _parse(tx, sig, slot, signer)
                _check(activity.launches == (c.mint,) and _can_sign_launch(signer))
                if _long_allowed(state) and _eligible(c):
                    # Do not seed the signer history with the lead. The
                    # normal history walk must independently find this exact
                    # signature and verify it again before any clearance.
                    proof = launch_origin.Origin(signer, sig, slot, when, scope)
                    state.evidence.pop((signer, sig, slot), None)
                    state.origins[scope] = time.monotonic() + _DEEP_TTL, proof
        except (_Backoff, TimeoutError, httpx.TimeoutException):
            state.origins[scope] = time.monotonic() + 60, None
        except (*_HTTP_ERRORS, RuntimeError):
            # No provider text, transaction or fee recipient is retained.
            pass
        return [], "launch identity only"

    def done(finished):
        if state.jobs.get(c.creator) is finished:
            del state.jobs[c.creator]
        if not finished.cancelled():
            finished.exception()

    task = state.jobs[c.creator] = asyncio.create_task(collect(), name="pump-launch-identity")
    task.add_done_callback(done)


def _successes(records: list[_Record], cap: int) -> list[tuple[str, int]]:
    values = [(sig, slot) for sig, slot, ok in records if ok]
    if len(values) > cap:
        raise _Incomplete(f"review limit reached at {cap} successful transactions")
    _check(bool(values))
    return values


def _history(rows: list, *, extended=False) -> list[tuple[str, int]]:
    """Single-request callers never infer completeness from a full page."""
    if isinstance(rows, list) and len(rows) > _HISTORY:
        raise _Incomplete(f"review limit reached at {_HISTORY} signatures, earlier history unknown")
    if rows == []:
        raise _Incomplete("finalized creator transactions unavailable")
    return _successes(_page(rows, set(), 2**64 - 1),
                      _LONG_PUBLIC if extended is True else _MAX_SUCCESSES)


def _digest(records) -> _HistoryKeys:
    return len(records), hashlib.sha256(json.dumps(records, separators=(",", ":")).encode()).digest()


def _history_keys(rows: list) -> _HistoryKeys:
    return _digest([(r["signature"], r["slot"], r["err"] is None) for r in rows])


def _positive(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _active_mint(pool: dict, expected: set[str]) -> str | None:
    """Use one real market per earlier mint. Never combine fields across pools."""
    try:
        mint, quote = pool["baseToken"]["address"], pool["quoteToken"]["address"]
        key = pool["pairAddress"]
        price, tx = pool["priceUsd"], pool["txns"]["h24"]
        _check(pool["chainId"] == "solana" and mint in expected
               and _address(key) and _address(quote) and len({mint, key, quote}) == 3
               and isinstance(price, str) and bool(re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", price))
               and _positive(float(price)) and _positive(pool["liquidity"]["usd"])
               and _positive(pool["volume"]["h24"]) and type(tx["buys"]) is int
               and type(tx["sells"]) is int and tx["buys"] > 0 and tx["sells"] > 0)
        return mint
    except _HTTP_ERRORS:
        return None


async def _active_markets(client, state: _State, mints: tuple[str, ...]) -> str:
    """Require positive liquidity and two-way recent trading. No inferred abandonment."""
    key = ("dex", *sorted(mints))
    try:
        async with state.lookup(key):
            count = state.cached(key)
            if count is not None:
                return _market_coverage(count, len(mints))
            pools, sampled = await _request(client, state, "dex", f"{_DEX}/{','.join(mints)}")
            _check(len(pools) <= 100)
            expected = set(mints)
            matched = set()
            seen = set()
            for row in pools:
                if not (mint := _active_mint(row, expected)):
                    continue
                _check(row["pairAddress"] not in seen)
                seen.add(row["pairAddress"])
                matched.add(mint)
            state.summaries[key] = time.monotonic() + 45, len(matched)
            state.sampled[key] = sampled
            return _market_coverage(len(matched), len(mints))
    except _Backoff as exc:
        return _Transient(str(exc))
    except httpx.TimeoutException:
        return _Transient("prior DEX request timed out")
    except _Incomplete as exc:
        return str(exc)
    except _HTTP_ERRORS:
        return "prior DEX activity unavailable"


def _market_coverage(count: int, expected: int) -> str:
    if count != expected:
        return f"{count}/{expected} prior markets show liquidity and two-way trades in 24h"
    return ""


def _observed(state: _State, creator: str, event: tuple[str, int]) -> _Activity | None:
    item = state.evidence.get((creator, *event))
    if item is not None and item[0] > time.monotonic():
        return item[1]
    return None


def _paged_history(state, creator):
    marker = state.history_seen.get(creator)
    return bool(marker and marker[1] and marker[1][0] >= _PAGE_ROWS)


def _complete_records(state: _State, creator: str) -> list[_Activity]:
    """No partial lists and no details that expired while waiting on a provider."""
    events = state.cached(("history", creator))
    if (not _can_sign_launch(creator) or not isinstance(events, list) or len(events) > _LONG_PUBLIC
            or ((len(events) > _MAX_SUCCESSES or _paged_history(state, creator))
                and not _long_allowed(state))):
        return []
    result = []
    for event in events:
        item = _observed(state, creator, event)
        if item is None:
            return []
        result.append(item)
    return result


def _verified_at(state: _State, c: Candidate, mints: tuple[str, ...],
                 rows: list[_Activity], reports: list[_Prior]) -> float | None:
    # Re-read the *bindings* after awaiting market data. A sibling may have
    # replaced the issuer page or the report, even with a newer timestamp.
    current = _complete_records(state, c.creator)
    if (not current or len(rows) != len(current)
            or not all(a is b for a, b in zip(current, rows))
            or len(reports) != len(mints)
            or any(state.cached(("rug", c.creator, m)) is not r for m, r in zip(mints, reports))
            or state.cached(("dex", *sorted(mints))) != len(mints)):
        return None
    binding = state.cached(("current", c.mint, c.creator, c.audit_at))
    if _ORIGIN_NOTE in c.notes or isinstance(binding, launch_origin.Origin):
        if (not isinstance(binding, launch_origin.Origin) or not _long_allowed(state)
                or binding.scope[:3] != (c.mint, c.pair, c.quote_mint)
                or binding.signer != c.creator or c.token_program != _SPL[1]
                or canonical_pump_address(c) is not True):
            return None
        until, proof = state.origins.get(binding.scope, (0, None))
        ref = binding.signature, binding.slot
        item = _observed(state, c.creator, ref)
        history = state.cached(("history", c.creator))
        if (until <= time.monotonic() or proof is not binding or item is None
                or item.origin != binding or item.launches != (c.mint,)
                or not isinstance(history, list) or ref not in history):
            return None
    keys = [("history", c.creator), ("dex", *sorted(mints)),
            *(("rug", c.creator, mint) for mint in mints)]
    now, tick = time.time(), time.monotonic()
    stamps = [c.audit_at]
    for key in keys:
        if key not in state.sampled or state.summaries.get(key, (0,))[0] <= tick:
            return None
        stamps.append(state.sampled[key])
    if all(type(at) in (float, int) and 0 <= now - at <= MAX_AGE for at in stamps):
        return min(stamps)
    return None


def _deep(state, owner, now):
    return state.deep.get(owner, (0.,))[0] > now


def _retention(state, owner, now):
    return _DEEP_TTL if _deep(state, owner, now) else _ACTIVITY_TTL


def _partial_seen(state, creator, records, *, done):
    """Remember all observed prefixes until a fresh walk accounts for each.

    A prepend can push the end of an old prefix beyond the next page. We
    must retain both fingerprints across another timeout, not forget the
    new activity just because the older prefix is not fully visible yet.
    """
    now = time.monotonic()
    until, witnesses = state.prefixes.get(creator, (0., ()))
    pending = []
    if until > now and witnesses:
        offsets = {r[0]: i for i, r in enumerate(records)}
        for head, expected in witnesses:
            index = offsets.get(head)
            if index is None or len(records) - index < expected[0]:
                if done:
                    raise _Incomplete("finalized creator history changed or is missing records")
                pending.append((head, expected))
            elif _digest(records[index:index + expected[0]]) != expected:
                raise _Incomplete("finalized creator history changed or is missing records")
    if not done and records:
        current = records[0][0], _digest(records)
        if current not in pending:
            pending.append(current)
        if len(pending) > 32:
            _refuse_limit(state, creator, "too many unresolved creator history changes")
        state.prefixes[creator] = now + _DEEP_TTL + MAX_AGE, tuple(pending)


def _refuse_limit(state, creator, reason):
    """Only a proven work limit is sticky. Timeouts and pauses are retryable."""
    tick = time.monotonic()
    state.walks.pop(creator, None)
    state.history_seen[creator] = tick + _DEEP_TTL + MAX_AGE, None
    state.summaries[("history", creator)] = tick + _ACTIVITY_TTL, reason
    raise _Incomplete(reason)


async def _signature_pages(client, state, creator, endpoint, *, resume=None):
    """Fetch a complete finalized sequence or return no observations.

    The last raw signature is the exclusive cursor, even for a failed row.
    Every continuation shares the RPC counter, the same public client, and
    the original 90-second lifetime. No raw page crosses a restart.
    https://solana.com/docs/rpc/http/getsignaturesforaddress
    """
    tick = time.monotonic()
    public = (endpoint == _RPC and state.long_reads is not None
              and not getenv("CREATOR_RPC_URL", "").strip())
    walk = state.walks.get(creator)
    can_resume = (walk and public and _long_allowed(state) and walk.until > tick
                  and 0 <= time.time() - walk.sampled < _WALK_TTL)
    if resume is not None and (resume is not walk or not can_resume):
        raise _Backoff("creator signature pages expired, fresh review needed")
    if can_resume:
        records, sampled, until = list(walk.records), walk.sampled, walk.until
    else:
        state.walks.pop(creator, None)
        records, sampled, until = [], time.time(), tick + _WALK_TTL
    seen = {sig for sig, _, _ in records}
    successes = sum(ok for _, _, ok in records)
    for _ in range(_PAGES_PER_TURN):
        options = {"limit": _PAGE_ROWS, "commitment": "finalized"}
        if records:
            if not public or not _long_allowed(state):
                raise _Backoff("extended public creator review paused")
            if not _spare_reads(state):
                raise _Backoff("creator history paging paused for the next request window")
            if time.monotonic() >= until or not 0 <= time.time() - sampled < _WALK_TTL:
                state.walks.pop(creator, None)
                raise _Backoff("creator signature pages expired, fresh review needed")
            options["before"] = records[-1][0]
        rows, at = await _request(client, state, "rpc", endpoint, "getSignaturesForAddress",
                                  [creator, options])
        sampled = min(sampled, at)
        if not public or (not records and isinstance(rows, list) and len(rows) < _PAGE_ROWS):
            try:
                values = _history(rows, extended=public)
            except _Incomplete as exc:
                # A one-shot reader has no authority for a second request.
                now = time.monotonic()
                if rows:
                    keep = _retention(state, creator, now)
                    state.history_seen[creator] = now + keep + MAX_AGE, None
                state.summaries[("history", creator)] = now + (_ACTIVITY_TTL if rows else 90), str(exc)
                raise
            records = [(r["signature"], r["slot"], r["err"] is None) for r in rows]
            _partial_seen(state, creator, records, done=True)
            return records, values, sampled, until

        page = _page(rows, seen, records[-1][1] if records else 2**64 - 1)
        interrupted = bool(records) and (not _long_allowed(state) or state.walks.get(creator) is not walk)
        records.extend(page)
        successes += sum(ok for _, _, ok in page)
        if len(records) > PUBLIC_SIGNATURES:
            _refuse_limit(state, creator, DEEP_SIGNATURE_LIMIT)
        if successes > PUBLIC_DETAILS:
            _refuse_limit(state, creator, DEEP_DETAIL_LIMIT)
        terminal = len(page) < _PAGE_ROWS
        if interrupted:
            _partial_seen(state, creator, records, done=False)
            raise _Backoff("extended public creator review paused")
        _partial_seen(state, creator, records, done=terminal)
        if terminal:
            state.walks.pop(creator, None)
            return records, _successes(records, PUBLIC_DETAILS), sampled, until

        if not _long_allowed(state):
            raise _Backoff("extended public creator review paused")
        if creator not in state.walks and len(state.walks) >= _JOBS:
            raise _Backoff("creator paging queue full, retry on a later scan")
        walk = _Walk(tuple(records), sampled, until)
        state.walks[creator] = walk
    raise _Backoff("creator history paging in progress, fresh review needed")


async def _signatures(client, state, creator, endpoint, *, resume=None):
    key = ("history", creator)
    cached = state.cached(key)
    if cached is not None:
        if isinstance(cached, str):
            seen = state.history_seen.get(creator)
            now = time.monotonic()
            if seen and seen[0] > now and seen[1] is None:
                expires = now + _retention(state, creator, now) + MAX_AGE
                state.history_seen[creator] = max(expires, seen[0]), None
            raise _Incomplete(cached)
        return cached
    records, values, sampled, until = await _signature_pages(
        client, state, creator, endpoint, resume=resume)
    now = time.monotonic()
    if now >= until or not 0 <= time.time() - sampled < _WALK_TTL:
        # Even a late terminal page can reveal a previously unseen sale.
        # Keep only a negative witness. Never install an expired list.
        _partial_seen(state, creator, records, done=False)
        raise _Backoff("creator signature pages expired, fresh review needed")
    if len(values) > 600:
        state.deep[creator] = (now + _DEEP_TTL + MAX_AGE,)
    retain_until = now + _retention(state, creator, now) + MAX_AGE
    current = _digest(records)
    previous = state.history_seen.get(creator)
    if previous and previous[0] > now:
        # A complete prior walk must be an exact suffix, including failures.
        prior = previous[1]
        unchanged = current == prior
        if prior is not None and len(records) > prior[0]:
            unchanged = _digest(records[-prior[0]:]) == prior
        if not unchanged:
            problem = "finalized creator history changed or is missing records"
            state.summaries[key] = now + 90, problem
            if prior is None:
                state.history_seen[creator] = max(previous[0], retain_until), None
            raise _Incomplete(problem)
    state.prefixes.pop(creator, None)
    state.history_seen[creator] = retain_until, current
    state.summaries[key] = until, values
    state.sampled[key] = sampled
    return values


def _balances(records: list, creator: str, addresses: list) -> dict[tuple[str, int], int]:
    _check(isinstance(records, list))
    seen, amounts = set(), {}
    for rec in records:
        i, owner, mint = rec["accountIndex"], rec["owner"], rec["mint"]
        value = rec["uiTokenAmount"]["amount"]
        _check(type(i) is int and 0 <= i < len(addresses) and i not in seen
               and _address(owner) and _address(mint) and rec["programId"] in _SPL
               and isinstance(value, str) and bool(re.fullmatch("[0-9]{1,20}", value))
               and 0 <= int(value) < 2 ** 64)
        seen.add(i)
        if owner == creator:
            amounts[(mint, i)] = int(value)
    return amounts


def _parse(tx: dict, signature: str, slot: int, creator: str) -> _Activity:
    t = tx["transaction"]
    meta, msg = tx["meta"], t["message"]
    # Read finalized public history only. The independent signer and its
    # receipt parser remain limited to their existing transaction version.
    version = tx.get("version", "legacy")
    _check(version == "legacy" or type(version) is int and version in (0, 1))
    if version == 1:
        config = msg.get("transactionConfig")
        _check(isinstance(config, dict) and "addressTableLookups" not in msg
               and set(config) == {"computeUnitLimit", "heapSize",
                                   "loadedAccountsDataSizeLimit", "priorityFee"}
               and all(value is None or type(value) is int and 0 <= value < 2 ** 64
                       for value in config.values()))
    else:
        _check("transactionConfig" not in msg)
    signatures = t["signatures"]
    keys = msg["accountKeys"]
    _check(type(tx["slot"]) is int and tx["slot"] == slot and meta["err"] is None
           and isinstance(keys, list) and isinstance(signatures, list)
           and 0 < len(signatures) <= len(keys) <= 256 and signatures[0] == signature
           and all(_signature(s) for s in signatures) and len(set(signatures)) == len(signatures))
    addresses = [k["pubkey"] for k in keys]
    # The signature array corresponds to the first N account keys in order.
    _check(len(set(addresses)) == len(keys) and creator in addresses)
    loaded = False
    for i, key in enumerate(keys):
        _check(_address(key["pubkey"]) and key["signer"] is (i < len(signatures)))
        source = key.get("source", "transaction")
        if source == "lookupTable":
            _check(version == 0 and not key["signer"])
            loaded = True
        else:
            _check(source == "transaction" and not loaded)
    signed = keys[addresses.index(creator)]["signer"]
    _check(not signed or _can_sign_launch(creator))
    pre = _balances(meta["preTokenBalances"], creator, addresses)
    post = _balances(meta["postTokenBalances"], creator, addresses)
    decreases = {m for (m, i), n in pre.items() if post.get((m, i), 0) < n}
    acquired = {m for (m, i), n in post.items() if pre.get((m, i), 0) < n}
    owned = {addresses[i]: m for m, i in (*pre, *post)}
    # Incoming transfers can reference the creator without a signature.
    # They cannot establish control of a mint or a creator acquisition.
    launches = set()
    _check(isinstance(msg["instructions"], list) and isinstance(meta["innerInstructions"], list))
    instructions = [*msg["instructions"]]
    for group in meta["innerInstructions"]:
        _check(isinstance(group["instructions"], list))
        instructions.extend(group["instructions"])
    for ix in instructions:
        if ix["programId"] not in _SPL:
            continue
        _check(ix["programId"] in addresses)
        # Unparsed token instructions can conceal balance changes or authorities.
        parsed = ix["parsed"]
        kind = parsed["type"]
        _check(isinstance(kind, str) and bool(kind))
        if signed and kind in ("initializeMint", "initializeMint2"):
            mint = parsed["info"]["mint"]
            _check(mint in addresses and mint not in launches)
            launches.add(mint)
        if kind in ("transfer", "transferChecked", "transferCheckedWithFee", "burn", "burnChecked"):
            info = parsed["info"]
            source = info.get("source", info.get("account"))
            _check(_address(source))
            if source in owned:
                decreases.add(owned[source])
            elif info.get("authority") == creator:
                # A temporary account can appear and close inside one transaction.
                # Its source mint cannot be inferred from pre/post totals alone.
                _check(_address(info.get("mint")))
                decreases.add(info["mint"])
        if kind in ("approve", "approveChecked", "setAuthority"):
            # Unexpected delegations make direct balance history insufficient.
            info = parsed["info"]
            if (creator in (info.get("owner"), info.get("authority"), info.get("newAuthority"),
                            info.get("multisigAuthority"), info.get("multisigOwner"))
                    or info.get("account") in owned or info.get("mint") in launches):
                # A known mint's explicit, permanent revocation at creation
                # is different from assigning authority to another address.
                if (kind == "setAuthority" and signed and info.get("mint") in launches
                        and info.get("authorityType") in ("mintTokens", "freezeAccount")
                        and "newAuthority" in info and info["newAuthority"] is None
                        and _address(info.get("authority"))):
                    continue
                raise _Incomplete("unresolved authority or ownership change")
    return _Activity(slot, tuple(sorted(launches)), tuple(sorted(acquired)) if signed else (),
                     tuple(sorted(decreases)))


async def _activity(client, state, endpoint, creator, key, *, spare=False):
    signature, slot = key
    try:
        async with state.rpc_slots:
            # A fresh foreground preflight can consume calls while a previous
            # pair waits for its reply. Recheck immediately before state.take.
            if spare and not _spare_reads(state):
                return _Backoff("creator reads deferred")
            if ((_paged_history(state, creator) or _deep(state, creator, time.monotonic()))
                    and not _long_allowed(state)):
                return _Backoff("extended public creator review paused")
            data, _ = await _request(client, state, "rpc", endpoint, "getTransaction",
                                     [signature, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1,
                                                  "commitment": "finalized"}])
        item = _parse(data, signature, slot, creator)
        if item.launches:
            for until, proof in state.origins.values():
                if (proof is not None and until > time.monotonic()
                        and (proof.signer, proof.signature, proof.slot) == (creator, signature, slot)):
                    mint, _, quote, _, _ = proof.scope
                    _check(item.launches == (mint,) and launch_origin.launch_signer(
                        data, mint, quote, proof.block_time) == creator)
                    item = replace(item, origin=proof)
        tick = time.monotonic()
        expiry = tick + _retention(state, creator, tick)
        state.evidence[(creator, signature, slot)] = expiry, item
        # A cached transaction may arrive hours after its original list.
        # Never let that fact outlive the check against a shorter history.
        marker = state.history_seen.get(creator)
        if marker and marker[0] > tick and marker[1] and marker[0] < expiry + MAX_AGE:
            state.history_seen[creator] = expiry + MAX_AGE, marker[1]
    except _Backoff as exc:
        return exc
    except httpx.TimeoutException:
        return _Backoff("transaction request timed out")
    except _Incomplete as exc:
        return str(exc)
    except _HTTP_ERRORS:
        return "missing or malformed finalized transaction"


def _history_problem(rows: list[_Activity], mint: str, prior: set[str]) -> str:
    acquired, launched = {}, {}
    for event in rows:
        if (prior | {mint}).intersection(event.decreases):
            # Transfers are ambiguous. They cannot prove a dump or a clean record.
            return "unexplained creator token outflow"
        for m in event.acquired:
            acquired[m] = min(event.slot, acquired.get(m, event.slot))
        for addr in event.launches:
            if addr in launched:
                return "duplicate mint creation"
            launched[addr] = event.slot
    if set(launched) != prior | {mint} or any(launched[m] >= launched[mint] for m in prior):
        return "signed mint creations do not match the exact launch list"
    if any(acquired.get(m, 0) < launched[m] for m in prior):
        return "creator holdings not verified for each prior mint"
    return ""


async def _records(client, state, c: Candidate, *, discover=False) -> tuple[list[_Activity], str]:
    # Detailed transaction groups always run for a single issuer at a time.
    if state.active:
        return [], "another creator check in progress"
    state.active = True
    try:
        url = _endpoint()
        # The issuer may have waited long enough to require a new preflight.
        # This second read must use the same slots as the initial one.
        events = state.cached(("history", c.creator))
        if not isinstance(events, list):
            async with state.preflight, state.rpc_slots:
                events = await _signatures(client, state, c.creator, url)
        # Finish discovery even if a transfer or launch count already rules
        # out clearance. Older launches can still reveal a mandatory veto.
        missing = [k for k in events if not _observed(state, c.creator, k)]
        paged = _paged_history(state, c.creator)
        if paged and (not _long_allowed(state) or url != _RPC):
            return [], "extended public creator review paused"
        if len(events) > _MAX_SUCCESSES:
            if len(events) > _LONG_PUBLIC or not _long_allowed(state) or url != _RPC:
                return [], "extended public creator review paused"
            if len(missing) > 6:
                # No foreground detail reads for the bulk of these pages.
                # Completed facts can come back only via a future fresh scan.
                _remember_recheck(state, c, [])
                _resume_interrupted(state, c, deferred=True)
                progress = f"creator transactions verified {len(events)-len(missing)}/{len(events)}"
                return [], progress + ", extended public review"
        # Incremental finalized evidence is reusable on the next scan. The
        # complete signature list must itself be fresh before every approval.
        problem = ""
        # Leave one RPC slot free for another issuer's short signature page.
        batch = missing[:6 if discover else 3]
        try:
            for start in range(0, len(batch), 2):
                if (paged or len(events) > _MAX_SUCCESSES) and not _long_allowed(state):
                    return [], "extended public creator review paused"
                results = await asyncio.gather(*(_activity(client, state, url, c.creator, k)
                                                 for k in batch[start:start + 2]))
                # An accompanying malformed response rules out an eager retry,
                # even if the other request hit a transient limit.
                problem = next((r for r in results if r and not isinstance(r, _Backoff)), "")
                problem = problem or next((r for r in results if r), "")
                if problem:
                    break
        except asyncio.CancelledError:
            # Even a job that reaches its hard deadline can have committed a
            # valid pair of immutable records. Never promote a partial result.
            if any(_observed(state, c.creator, key) for key in batch):
                _remember_recheck(state, c, [])
            raise
        items = [item for k in events if (item := _observed(state, c.creator, k)) is not None]
        if len(items) != len(events):
            if not problem or isinstance(problem, _Backoff):
                _remember_recheck(state, c, [])
                if isinstance(problem, _Backoff):
                    _defer_stalled(state, c)
                _resume_interrupted(state, c, progressed=any(
                    _observed(state, c.creator, k) for k in batch))
            progress = f"creator transactions verified {len(items)}/{len(events)}"
            return [], f"{progress}, {problem}" if problem else progress
        return items, f"{len(items)} finalized creator transactions checked"
    except _Incomplete as exc:
        if isinstance(exc, _Backoff):
            _resume_interrupted(state, c)
        return [], str(exc)
    except _HTTP_ERRORS:
        return [], "creator transaction history unavailable or truncated"
    finally:
        state.active = False


def _progress(state: _State, creator: str) -> tuple[int, int]:
    events = state.cached(("history", creator))
    if not isinstance(events, list):
        return 0, 0
    return sum(_observed(state, creator, k) is not None for k in events), len(events)


def _remember_recheck(state: _State, c: Candidate, rows: list[_Activity]) -> None:
    """Retain only an invitation to collect all current evidence again."""
    key = c.mint, c.pair
    now = time.monotonic()
    if (not _can_sign_launch(c.creator) or not _address(c.pair) or c.mint == c.pair
            or len(state.rechecks) >= 32 and key not in state.rechecks):
        return
    done, total = _progress(state, c.creator)
    longer = _MAX_SUCCESSES < total <= _LONG_PUBLIC and _long_allowed(state)
    if (not done and not longer) or total < 2:
        return
    # A reserved slot must earn its next turn by reducing the outstanding
    # work. A stalled page, repeated timeout or fast-growing history still
    # gets the normal cooldown. The scanner only reserves one matching pool.
    remaining = total - done
    if total > _MAX_SUCCESSES and (not longer or remaining > 6 and not _long_slot(state, key, now)):
        return
    until, claimed = state.retried.get(key, (0, 0))
    if until > now and remaining >= claimed:
        return
    if rows:
        # An already complete page with no possible prior launch does not
        # justify spending a rotating slot. Never select on price changes.
        current = [r.slot for r in rows if c.mint in r.launches]
        if len(current) != 1 or not any(r.launches and r.slot < current[0] for r in rows):
            return
    state.rechecks[key] = now + _RECHECK_LIFETIME, remaining
    # Keep long reads out of the reserved shortlist slot while finalized
    # details are gathered. No extra work on custom RPCs.
    marker = state.history_seen.get(c.creator)
    if (remaining > 6 and marker and marker[1] is not None
            and not getenv("CREATOR_RPC_URL", "").strip()):
        events = state.summaries[("history", c.creator)][1]
        state.backlog[key] = _Backlog(c.creator, tuple(events), marker[1])
    else:
        state.backlog.pop(key, None)


def _pending(state: _State, creator: str) -> str:
    done, total = _progress(state, creator)
    return (f"creator transaction check pending, {done}/{total} verified" if total
            else "creator signature check pending")


def _rebind_pages(state, c, events):
    """Keep a prior retry's deadline and watermark after a verified prepend."""
    key = c.mint, c.pair
    if not _long_allowed(state) or not _eligible(c) or len({slot for _, slot in events}) < 2:
        return
    if key in state.rechecks:
        old = state.backlog.get(key)
        tick = time.monotonic()
        marker = state.history_seen.get(c.creator)
        if (old and old.creator == c.creator and state.rechecks[key][0] > tick
                and marker and marker[0] > tick and marker[1] and marker[1][0] >= old.page[0]
                and tuple(events[-len(old.events):]) == old.events
                and (len(events) <= _MAX_SUCCESSES or _long_slot(state, key, tick))):
            state.backlog[key] = replace(old, events=tuple(events), page=marker[1])
        return
    if len(events) > _MAX_SUCCESSES or any(_observed(state, c.creator, k) for k in events):
        _remember_recheck(state, c, [])
    else:
        _defer_stalled(state, c)


def _resume_pages(client, state: _State, c: Candidate) -> None:
    """Finish a validated prefix in the background, without a ballot reservation.

    The job replaces the same issuer's exhausted preflight. Only already
    started public walks qualify. No new head request, retry after a provider
    pause, access to a private endpoint or second concurrent worker.
    """
    owner = c.creator
    first = state.walks.get(owner)

    def allowed(walk):
        now = time.monotonic()
        return (walk and state.walks.get(owner) is walk and now < walk.until
                and 0 <= time.time() - walk.sampled < _WALK_TTL
                and _states.get(client) is state and not client.is_closed
                and _long_allowed(state) and _spare_reads(state) and _eligible(c))

    if state.jobs.get(owner) is not asyncio.current_task() or not allowed(first):
        return

    async def collect():
        walk = first
        # At most two more turns, each with its own 28s deadline. All
        # pages share the first sample's lifetime and normal request quota.
        for _ in range(2):
            if not allowed(walk):
                break
            try:
                async with asyncio.timeout(min(28, walk.until - time.monotonic())):
                    async with state.preflight, state.rpc_slots:
                        if not allowed(walk):
                            break
                        events = await _signatures(client, state, owner, _RPC, resume=walk)
                _rebind_pages(state, c, events)
                break
            except (_Backoff, TimeoutError, httpx.TimeoutException):
                # No loops on one slow record or repeated HTTP errors.
                newer = state.walks.get(owner)
                if not newer or len(newer.records) <= len(walk.records):
                    break
                walk = newer
            except (_Incomplete, *_HTTP_ERRORS, RuntimeError):
                break
        return [], "creator history prefetch only"

    def done(finished):
        if state.jobs.get(owner) is finished:
            del state.jobs[owner]
            state.prefetching.discard(owner)
        if not finished.cancelled():
            finished.exception()

    task = state.jobs[owner] = asyncio.create_task(collect(), name="creator-signature-pages")
    state.prefetching.add(owner)
    task.add_done_callback(done)


async def _issuer_reads(client, state: _State, c: Candidate, discover: bool):
    """Short signature checks can finish while an earlier issuer needs more time."""
    try:
        async with asyncio.timeout(28):
            async with state.preflight, state.rpc_slots:
                if not _eligible(c):
                    return [], "current launch evidence expired"
                events = await _signatures(client, state, c.creator, _endpoint())
            if len({slot for _, slot in events}) < 2:
                return [], "fewer than two finalized slots, no earlier launch can be verified"
            remaining = sum(not _observed(state, c.creator, event) for event in events)
            async with state.detail_turn(remaining):
                if not _eligible(c):
                    return [], "current launch evidence expired"
                async with asyncio.timeout(14):
                    return await _records(client, state, c, discover=discover)
    except _Incomplete as exc:
        if isinstance(exc, _Backoff):
            _resume_interrupted(state, c)
            _resume_pages(client, state, c)
        return [], str(exc)
    except (TimeoutError, httpx.TimeoutException):
        _defer_stalled(state, c)
        _resume_interrupted(state, c)
        _resume_pages(client, state, c)
        return [], _pending(state, c.creator) + ", provider timed out"
    except (*_HTTP_ERRORS, RuntimeError):
        return [], "creator transaction history unavailable or truncated"
    finally:
        state.claimed.pop((c.mint, c.pair), None)


async def _step(client, state: _State, c: Candidate, *, discover=False) -> tuple[list[_Activity], str]:
    """One shielded job per issuer, with a bounded queue and no late ballot edits."""
    # Keep this AFTER local flags and external reports. An off-curve address
    # can still be associated with a confirmed rug or sale. Only the direct
    # signature lookup is impossible. Never substitute an unrelated signer.
    if not _can_sign_launch(c.creator):
        state.claimed.pop((c.mint, c.pair), None)
        return [], _signer_problem(c)
    task = state.jobs.get(c.creator)
    if task is None:
        if client.is_closed or len(state.jobs) >= _JOBS:
            return [], "creator review queue full, retry on a later scan"

        def done(finished):
            if state.jobs.get(c.creator) is finished:
                del state.jobs[c.creator]
            if not finished.cancelled():
                finished.exception()

        task = state.jobs[c.creator] = asyncio.create_task(
            _issuer_reads(client, state, c, discover), name="creator-history-read")
        task.add_done_callback(done)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # The ballot deadline does not discard other issuers' queued work.
        # Revisit only after this job actually produced reusable observations.
        def after_deadline(finished):
            if not finished.cancelled() and finished.exception() is None:
                rows, _ = finished.result()
                if rows:
                    _remember_recheck(state, c, rows)
        task.add_done_callback(after_deadline)
        raise


async def verify_history(client: httpx.AsyncClient, c: Candidate, prior_mints,
                         *, complete: bool = False) -> Candidate:
    """Corroborate 1–3 prior mints. A supplied list alone never clears a creator."""
    if not _eligible(c):
        if c.source == "live" and (c.dev_at is not None or c.dev_prior_launches is not None
                                  or c.creator == _SYSTEM_PROGRAM):
            return _note(_without_clearance(c), "creator identity or fresh contract report unavailable")
        return c
    state = _states.setdefault(client, _State())
    state.prune()
    # A second provider can supply additional adverse evidence, but must not
    # override a missing local index, owner conflict or incomplete launch report.
    blocked = ""
    if c.dev_status and ("current", c.mint, c.creator, c.audit_at) not in state.summaries:
        blocked = "current launch verification incomplete"
    return await _review(client, _without_clearance(c), prior_mints, complete, blocked=blocked)


def _signed_earlier(rows: list[_Activity], mint: str) -> list[str] | None:
    """Require exactly one signed creation of the candidate before ordering its history."""
    slots = [item.slot for item in rows if mint in item.launches]
    if len(slots) != 1:
        return None
    return sorted({m for item in rows if item.slot < slots[0] for m in item.launches})


async def _prior_reports(client, state, c, mints, full, blocked, warnings
                         ) -> tuple[list[_Prior], str] | Candidate:
    """Return all corroborating reports or a final refusal for this ballot."""
    if (any(not _address(m) or m in (c.mint, c.creator) for m in mints)
            or len(set(mints)) != len(mints)):
        return _note(c, "invalid prior mint set")
    stalled = False
    try:
        async with asyncio.timeout(2.9):
            values = await asyncio.gather(*(_report(client, state, c.creator, m, warnings) for m in mints))
    except TimeoutError:
        # Keep validated warnings for this ballot even when a sibling outlives
        # their cache entry. Expired clean reports cannot count as coverage.
        stalled = True
        values = [state.cached(("rug", c.creator, m)) for m in mints]
    else:
        # Another ballot may have replaced an earlier result while we awaited
        # its sibling. A replacement can add flags, never clean coverage.
        for mint in mints:
            warnings.prior(mint, state.cached(("rug", c.creator, mint)))
    values = [warnings.prior(m, v) for m, v in zip(mints, values)]
    reports = [v for v in values if isinstance(v, _Prior)]
    if alert := _prior_warning(c, reports):  # _report already retained this ballot's warnings.
        return alert
    coverage = f"{len(reports)}/{len(mints)} prior RugCheck reports"
    problem = blocked or _permissions(c) or next((v.problem for v in reports if v.problem), "")
    if not problem:
        problem = next((v for v in values if isinstance(v, str)), "")
    if c.dev_rugs or c.dev_dumps:
        problem = "creator sale or rug warning retained"
    elif not full:
        problem = problem or "incomplete list or more than 3 earlier mints"
    elif len(reports) != len(mints):
        problem = problem or "prior mint or creator not verified"
    if problem or not _eligible(c) or stalled:
        if ((stalled or isinstance(problem, _Transient)) and full and not blocked
                and _eligible(c) and not _permissions(c) and not (c.dev_rugs or c.dev_dumps)
                and not any(r.problem for r in reports)
                and all(v is None or isinstance(v, (_Prior, _Transient)) for v in values)):
            # A transient report timeout after a productive discovery is worth
            # one reserved retry. A genuine issue or incomplete list is not.
            ready = _complete_records(state, c.creator)
            if ready and not _history_problem(ready, c.mint, set(mints)):
                _remember_recheck(state, c, ready)
                return _note(c, f"{coverage}, prior report interrupted, fresh review needed")
        # Only refine an already final refusal. Unknown or mixed findings,
        # partial reads and explicit creator warnings retain their own reason.
        if (problem == "unresolved project risk" and not blocked and full and not stalled
                and len(reports) == len(mints) and _eligible(c)
                and any(v.liquidity_only for v in reports)
                and all(not v.problem or v.liquidity_only for v in reports)):
            problem = "prior liquidity flagged high risk"
        return _note(c, f"{coverage}, {problem or 'expired evidence'}")
    return reports, coverage


async def _review(client, c, prior_mints, complete, *, records=None, blocked="",
                  local_leads=False, warnings: CreatorWarnings | None = None) -> Candidate:
    if not isinstance(prior_mints, (tuple, list)) or not prior_mints:
        return _note(c, blocked or "no confirmed earlier mint yet")
    mints = tuple(prior_mints[:3])
    full = complete is True and len(prior_mints) <= 3
    state = _states.setdefault(client, _State())
    state.prune()
    started = time.monotonic()
    if warnings is None:
        warnings = CreatorWarnings()
    result = await _prior_reports(client, state, c, mints, full, blocked, warnings)
    if isinstance(result, Candidate):
        return result
    reports, coverage = result

    def new_warning():
        # An overlapping ballot might have learned of a warning after our
        # initial clean reports and while we were waiting on another source.
        current = [warnings.prior(m, state.cached(("rug", c.creator, m))) for m in mints]
        return _prior_warning(c, [v for v in current if isinstance(v, _Prior)])

    rows = []
    try:
        async with asyncio.timeout(max(0, _WAIT - (time.monotonic() - started))):
            rows, detail = records if records else await _step(client, state, c)
            if alert := new_warning():
                return alert
            if not rows:
                return _note(c, f"{coverage}, {detail}")
            # A nonempty local index is still only a set of leads. Keep every
            # indexed launch and corroborate any additional earlier creation
            # in the complete signed history. Never repair a supplied list or
            # use a subset for clearance. The original budget and deadline apply.
            if local_leads and records is None:
                earlier = _signed_earlier(rows, c.mint)
                extra = tuple(m for m in (earlier or ()) if m not in mints)
                if extra:
                    full = full and len(mints) + len(extra) <= 3
                    mints = (mints + extra)[:3]
                    result = await _prior_reports(client, state, c, mints, full, blocked, warnings)
                    if isinstance(result, Candidate):
                        return result
                    reports, coverage = result
            if problem := _history_problem(rows, c.mint, set(mints)):
                return _note(c, f"{coverage}, {problem}")
            problem = await _active_markets(client, state, mints)
            if alert := new_warning():
                return alert
            if problem:
                if isinstance(problem, _Transient):
                    _remember_recheck(state, c, rows)
                return _note(c, str(problem), count=len(mints))
            checked = _verified_at(state, c, mints, rows, reports)
            if checked is None or not _eligible(c):
                return _note(c, "creator evidence expired, fresh review needed", count=len(mints))
            return _note(c, f"{coverage}, {detail}, prior markets active in 24h",
                         count=len(mints), checked=checked, dev_rugs=0, dev_dumps=0)
    except TimeoutError:
        if alert := new_warning():
            return alert
        if rows:
            _remember_recheck(state, c, rows)
        detail = "prior market check pending" if rows else _pending(state, c.creator)
        return _note(c, f"{coverage}, {detail}")


async def _discover(client, state: _State, c: Candidate):
    try:
        async with asyncio.timeout(_WAIT):
            return await _step(client, state, c, discover=True)
    except TimeoutError:
        return [], _pending(state, c.creator)


async def observe_launch(client: httpx.AsyncClient, c: Candidate, report: dict,
                         *, current_sale: bool = False, sale_until: float = 0,
                         warnings: CreatorWarnings | None = None) -> Candidate:
    """Remember only launches bound to this exact mint and creator by RugCheck."""
    if c.source != "live":
        return c
    if not _eligible(c):
        # Keep local counts visible when the contract report is unavailable.
        # They carry no clearance. A placeholder issuer cannot inherit zeros.
        if c.creator == _SYSTEM_PROGRAM or c.dev_at is not None:
            c = _without_clearance(c)
        return _note(c, "creator identity or fresh contract report unavailable")
    c = _without_clearance(c)
    state = _states.setdefault(client, _State())
    state.prune()
    current = ("current", c.mint, c.creator, c.audit_at)
    state.summaries.pop(current, None)
    reported = report.get("creator") if isinstance(report, dict) else None
    origin = _cached_origin(state, c, report) if reported != c.creator else None
    if (not isinstance(report, dict) or report.get("mint") != c.mint
            or (reported != c.creator and (origin is None or origin.signer != c.creator))
            or report.get("tokenProgram") not in _SPL
            or (c.token_program and report.get("tokenProgram") != c.token_program)
            or type(report.get("rugged")) is not bool):
        return _note(c, "current mint, creator or token program mismatch")
    if origin and _ORIGIN_NOTE not in c.notes:
        c = replace(c, notes=(*c.notes, _ORIGIN_NOTE))
    if current_sale or report.get("dumped") is True:
        c = replace(c, dev_dumps=max(c.dev_dumps or 0, 1))
    if report["rugged"]:
        c = replace(c, dev_rugs=max(c.dev_rugs or 0, 1))
    if warnings is not None:
        warnings.retain(report["rugged"], current_sale or report.get("dumped") is True)
    blocked = _permissions(c) or _unresolved(report)
    try:
        detected = _stamp(report["detectedAt"])
        rows = await asyncio.to_thread(
            _index, reported, c.mint, detected, report["rugged"],
            current_sale or report.get("dumped") is True,
            signer=c.creator if origin else "",
            rug_until=c.audit_at + WINDOW if report["rugged"] else 0,
            sale_until=max(sale_until if current_sale else 0,
                           c.audit_at + WINDOW if report.get("dumped") is True else 0))
    except (sqlite3.Error, OSError, TypeError, ValueError, OverflowError, KeyError) as exc:
        if isinstance(exc, _CreatorConflict):
            return _note(c, "creator identity conflicts with launch index")
        rows = []
        blocked = "launch time or local launch index unavailable"
    flags = {name: max(getattr(c, name) or 0, count)
             for name, count in (("dev_rugs", sum(r for _, r, _ in rows)),
                                 ("dev_dumps", sum(s for _, _, s in rows))) if count}
    if flags:
        prior = any(m != c.mint and (r or s) for m, r, s in rows)
        return _note(c, "adverse observation on a prior mint" if prior
                     else "recent adverse observation on this mint", **flags)
    # A local index can miss launches. It supplies leads and adverse flags only.
    previous = [mint for mint, _, _ in rows if mint != c.mint]
    supplied = report.get("creatorTokens")
    seen = set()
    if supplied is not None:
        if not isinstance(supplied, list) or len(supplied) > 100:
            blocked = "invalid or oversized creator launch list"
        else:
            for item in supplied:
                if (not isinstance(item, dict) or not _address(item.get("mint"))
                        or item.get("creator", c.creator) != c.creator):
                    blocked = "invalid prior mint or creator"
                    continue
                mint = item["mint"]
                if mint in seen:
                    blocked = "duplicate launch records"
                seen.add(mint)
                if mint == c.mint:
                    continue
                if any(key in item and item[key] is not False for key in
                       ("ownershipChanged", "abandoned")):
                    blocked = "prior launch ownership or project status unresolved"
                for name, flag in (("dev_rugs", "rugged"), ("dev_dumps", "dumped")):
                    if item.get(flag) is True:
                        c = replace(c, **{name: max(getattr(c, name) or 0, 1)})
                    elif flag in item and item[flag] is not False:
                        blocked = "invalid prior risk flag"
                if mint not in previous:
                    previous.append(mint)
    if c.dev_rugs or c.dev_dumps:
        blocked = "creator sale or rug warning retained"
    if not blocked:
        state.summaries[current] = time.monotonic() + MAX_AGE, origin or True
    if previous:
        return await _review(client, c, previous, not blocked, blocked=blocked,
                             local_leads=supplied is None, warnings=warnings)
    if blocked:
        return _note(c, blocked)
    # RugCheck often supplies creatorTokens=null. Query the same documented
    # public finalized RPC used for corroboration. A paid endpoint is opt-in.
    if not _can_sign_launch(c.creator) and _signer_problem(c) == PUMP_SHARING:
        _start_origin(client, state, c, report)
    events, detail = await _discover(client, state, c)
    if not events:
        return _note(c, detail)
    previous = _signed_earlier(events, c.mint)
    if previous is None:
        return _note(c, "current signed mint creation could not be verified")
    if not previous:
        return _note(c, "no verified earlier launch in finalized activity", count=0)
    try:
        return await _review(client, c, previous, True, records=(events, detail), warnings=warnings)
    except asyncio.CancelledError:
        # The outer evidence timeout may arrive during corroboration.
        _remember_recheck(state, c, events)
        raise
