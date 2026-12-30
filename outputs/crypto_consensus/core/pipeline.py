"""Collect live ballots. Publish signals or run the isolated test ledger."""
from __future__ import annotations

import asyncio
import os
import time
from time import monotonic as _elapsed_clock
import weakref
from dataclasses import asdict, replace
from pathlib import Path

from agents.common import number
from agents.strength import MARKET, ORIGINAL, NAMES, REQUIRED, qualified
from core import market_history
from agents.market import ENTRY_READY, accumulation_signal, volume_signal
from agents.proof import (count, dev_complete, migration_problem, quote_problem, recent_sale,
                          route_risk, volume_complete)
from agents.risk import rug_issues
from agents.trade import make_plan
from core.evidence_status import describe, enabled, source_summary
from core.models import AGENTS, APPROVALS, ROLE_NAMES, Batch, Candidate, Decision
from core.opportunities import next_delay, opportunity_summary, quote_order, trigger
from core.portfolio import Portfolio
from core.quote_monitor import summarize_quotes
from core.review_summary import ReviewSummary
from core.followups import FollowUps
from core.storage import append, fingerprint, read, write
from core.voting_engine import VotingEngine, tally
from data.feeds import MarketFeeds, fee_room
from data.connection_checks import connection_checks
from data.cost_preview import cost_preview
from data.entry_quotes import check_preview_rate, clear_quote, enrich_quotes
from data.route_preview import eligible as preview_market
from data.issuer_status import OFF_CURVE, PUMP_SHARING, SIGNER_LIMITS
from data.evidence import attach_windows
from data.grok import review
from data.gmgn import enrich_gmgn, gmgn_status
from data.market_checks import LABELS, screen
from data.migration import enrich_migration
from data.review_memory import LOOKBACK, load_history, remember
from data.mock import demo_batch, fictional_quote
from data.rpc import cross_check
from data.social import enrich_social, guest_can_contribute
from data import creator, gecko_window, tg_growth, tg_guest
from data.tg_stream import forget_window
from data.tg_stream import telegram_rows, TelegramUnavailable
from data.tg_public import public_channel
from data.weir import weir_reader
from data.x_window import matching_window
from data.volume_history import load_windows, save_windows


def unreachable(c: Candidate) -> bool:
    """Even all other YES votes cannot overcome these three fixed gaps.

    Called only AFTER flow and creator research. No quote or social response
    can add those facts. Never count an affirmative vote in advance.
    """
    return (len(AGENTS) - 3 < APPROVALS and not count(c.dev_prior_launches, 1)
            and not accumulation_signal(c) and not volume_signal(c))


def below_quote_threshold(c: Candidate) -> bool:
    """Upper bound after pool research. A quote cannot replace these observations.

    Treat both social voters and every route-dependent result as possible YES.
    A chart failure here concerns only Sniper's independent entry trigger.
    No time or account condition is predicted, and no vote is manufactured.
    """
    gaps = (not accumulation_signal(c), not volume_signal(c),
            not count(c.dev_prior_launches, 1) or c.dev_at is None
            or c.dev_rugs != 0 or c.dev_dumps != 0,
            c.migration_verified is not True,
            trigger(c) != ENTRY_READY)
    return len(AGENTS) - sum(gaps) < APPROVALS


def trade_samples(tokens, scans):
    """Show actual sale coverage separately from provider availability."""
    verified = limited = backup = 0
    for token, row in zip(tokens, scans, strict=True):
        verified += int(recent_sale(token, row["at"]))
        notes = [s for s in token.notes if isinstance(s, str) and s.startswith("GeckoTerminal: ")]
        limited += int(any(s.startswith(("GeckoTerminal: HTTP 429", "GeckoTerminal: local request limit"))
                           for s in notes))
        backup += int(any(" / Shrine: " in s for s in notes))
    return (f"{verified}/{len(scans)} with a recent sale · primary limited for {limited}"
            f" · backup data for {backup}")


def keep_creator_probe(c: Candidate) -> bool:
    """Preserve a route check while a creator's history is unresolved.

    An incomplete identity or transient lookup can recover even before
    there is a progress counter. A later seven-vote near miss can then
    earn spare issuer reads. A fixed signer or history limitation or an actual
    warning should end these extra probes. A label never earns a vote.
    Always retain the original refusal when all three inputs fail.
    """
    if c.dev_at is not None or unreachable(c) or c.dev_rugs or c.dev_dumps:
        return False
    if isinstance(c.dev_status, str) and c.dev_status in SIGNER_LIMITS:
        return False
    return not count(c.dev_prior_launches, 1) or (
        isinstance(c.dev_status, str)
        and any(label in c.dev_status for label in (
            "creator transactions verified ", "creator transaction check pending",
            "creator signature check pending")))


def deferred_quotes(tokens: list[Candidate], book: dict, cycle: int, now: float) -> set[int]:
    """Keep a bounded provider health sample. Always vote on every candidate."""
    if book.get("armed") is not True or book.get("reference_only"):
        return set()
    candidates = [i for i, c in enumerate(tokens) if c.source == "live"
                  and not rug_issues(c, now) and c.migration_verified is not False
                  and recent_sale(c, now)]
    def preserve_probe(c):
        if keep_creator_probe(c):
            return True
        # A fee account can never supply issuer signatures. Still measure
        # routes on deep, lower-fee pools when one real flow signal holds.
        # Keep the existing veto, independent sale and account checks above.
        return (book.get("funded") is True and book.get("authorized") is True
                and c.dev_status in (OFF_CURVE, PUMP_SHARING)
                and not c.dev_rugs and not c.dev_dumps and not unreachable(c)
                and fee_room(c, book.get("sol_price")))

    skipped = {i for i in candidates if below_quote_threshold(tokens[i])
               and not preserve_probe(tokens[i])}
    if skipped and len(skipped) == len(candidates) and cycle % 5 == 0:
        # If nothing can pass, sample a different candidate every five cycles.
        skipped.remove(candidates[(cycle // 5 - 1) % len(candidates)])
    return skipped


def x_priority(tokens: list[Candidate], book: dict, now: float) -> int | None:
    """Direct a scarce sample to a quoted token, never change a ballot or scan order."""
    ranked = []
    for index, c in enumerate(tokens):
        if (c.source != "live" or c.quote_full is not True or c.quote_status != "verified"
                or c.migration_verified is False or rug_issues(c, now)):
            continue
        try:
            plan = make_plan(c, book)
        except (ValueError, ArithmeticError):
            continue
        if quote_problem(c, plan, now) or (c.migration_verified is True and migration_problem(c, now)):
            continue
        route_ok = not route_risk(c, plan, now)
        sales = recent_sale(c, now)
        if (book.get("armed") is True and not book.get("reference_only")
                and (not sales or not route_ok or unreachable(c))):
            continue
        score = (sales and route_ok, sales, route_ok, c.migration_verified is True,
                 dev_complete(c, now), volume_complete(c, now), -c.impact_pct)
        ranked.append((index, score))
    return max(ranked, key=lambda row: row[1])[0] if ranked else None


def _x_tie(tokens, indices, book, now, client):
    # Rank only inside one provisional score and cost class. The market and
    # both vetoes were checked independently for each candidate in this set.
    for i in indices:
        if matching_window(client, tokens[i], now):
            return i
    selected = x_priority([tokens[i] for i in indices], book, now)
    return indices[selected] if selected is not None else None


async def x_slot(tokens: list[Candidate], book: dict, now: float, *,
                 eligible: set[int] | None = None, client=None) -> int | None:
    """Spend a limited search where it can close a real gap in a funded scan.

    Use the actual local rules on the current immutable snapshot. This is a
    scheduling estimate only. No worker is polled twice, no result is published
    and the normal independent ballot after both social reads remains mandatory.
    """
    if eligible is not None:
        eligible.clear()
    if (book.get("funded") is True or book.get("authorized") is True) and (
            book.get("armed") is not True or book.get("reference_only")):
        # A delayed balance or pending order temporarily switches this wallet
        # to a reference price. Do not spend the next live search on it.
        return None
    if book.get("armed") is not True or book.get("reference_only"):
        if eligible is not None:
            eligible.update(i for i, c in enumerate(tokens) if x_priority([c], book, now) is not None)
        return x_priority(tokens, book, now)
    posts = (enabled("TELEGRAM_CONSENT_CONFIRMED")
             and enabled("ENABLE_TELEGRAM_BOT") != enabled("ENABLE_TELEGRAM_EXPORT"))
    local = VotingEngine()
    groups = {APPROVALS - 1: [], APPROVALS - 2: []}
    quoted = [i for i, c in enumerate(tokens) if x_priority([c], book, now) is not None]
    checks = await asyncio.gather(*(local.evaluate(tokens[i], book, now) for i in quoted))
    for i, (result, _) in zip(quoted, checks):
        token = tokens[i]
        if result.faults or result.vetoes:
            continue
        score = sum(v["vote"] == "YES" for v in result.votes
                    if v["agent"] not in ("X_SENTIMENT", "TG_SCANNER"))
        if score == APPROVALS - 2 and posts and tg_guest.enabled():
            # Enabling a bot cannot by itself justify a scarce X check. Require
            # enough fresh opt-ins for this exact mint, then recheck X copies.
            try:
                if not await guest_can_contribute(token.mint, int(now)):
                    continue
            except Exception:
                continue
        if score == APPROVALS - 1 or (posts and score == APPROVALS - 2):
            groups[score].append(i)
            if eligible is not None:
                eligible.add(i)
    for indices in groups.values():
        if indices:
            return _x_tie(tokens, indices, book, now, client)
    return None


def _rising_flow(token, core):
    """A deep SOL pool can move into the upper size tier on a new scan.

    Do not inflate the current amount, recompute a hypothetical vote or
    bypass the independent rent and debit checks. This only queues research.
    """
    from live.tokens import WSOL

    return (token.quote_mint == WSOL and token.dex_id == "pumpswap"
            and "VOLUME_ANALYST" in core and "MIGRATION" in core
            and number(token.liquidity_usd, 100_000)
            and number(token.btc_change_pct, -2, 100) and number(token.sol_change_pct, -3, 100)
            and number(token.volatility_pct, 0, 12)
            and count(token.whale_wallets, 1) and number(token.whale_net_usd, 250))


async def early_x_slot(tokens: list[Candidate], book: dict, now: float, *, client=None) -> int | None:
    """One early free window on a viable eight. A real deciding search always goes first.

    Check the same immutable snapshot as x_slot. Never infer a future vote.
    Prefer direct pools or top-sized plans where account costs may fit.
    """
    if (book.get("armed") is not True or book.get("authorized") is not True
            or book.get("funded") is not True or book.get("reference_only")
            or book.get("positions") != [] or book.get("pending") is not False
            or book.get("stale") or book.get("halt_until")
            or os.getenv("WEIR_DAILY_CREDITS", "").strip() != "50"
            or not enabled("ENABLE_WEIR")):
        return None
    from core.limits import limits_for
    from live.tokens import USDC
    from data.public_links import token_links

    try:
        ceiling = float(limits_for(book).max_entry)
    except (ArithmeticError, TypeError, ValueError):
        return None
    preferred, developing = [], []
    engine = VotingEngine()
    for i, token in enumerate(tokens):
        if x_priority([token], book, now) is None:
            continue
        result, plan = await engine.evaluate(token, book, now)
        if result.faults or result.vetoes:
            continue
        core = {v["agent"] for v in result.votes
                if v["agent"] not in ("X_SENTIMENT", "TG_SCANNER") and v["vote"] == "YES"}
        if len(core) >= APPROVALS - 1:
            return None  # Never delay an immediately actionable vote.
        if (len(core) != APPROVALS - 2 or not {"SNIPER_EXEC", "POSITION_SIZER"} <= core
                or token.dev_rugs or token.dev_dumps
                or token.x_link and not token_links([{"type": "x", "url": token.x_link}])["x_link"]):
            continue
        # Weir queries the exact public mint. A profile is optional and
        # cannot establish activity. A supplied malformed link still fails.
        if token.quote_mint == USDC or plan.amount == ceiling:
            preferred.append(i)
        elif _rising_flow(token, core):
            developing.append(i)
    if preferred or developing:
        return _x_tie(tokens, preferred or developing, book, now, client)
    return None


def market_session(book):
    return (book.get("entry_strategy") == MARKET and book.get("authorized") is True
            and book.get("funded") is True)


CHART_DEFERRED = "Quote deferred · required Sniper chart check failed"


def chart_blocks_entry(token: Candidate, book: dict) -> bool:
    """An entry quote cannot change this cycle's prices. Never defer a position check.

    Use the same pure chart function as Sniper. A failure applies only to this
    observation. The next scan starts over and all twelve voters still run.
    """
    return ("SNIPER_EXEC" in REQUIRED and token.source == "live"
            and market_session(book) and book.get("mode") == "live"
            and book.get("connected") is True and book.get("armed") is True
            and book.get("pending") is False and book.get("positions") == []
            and not book.get("reference_only") and not book.get("stale")
            and not book.get("halt_until") and token.migration_verified is True
            and trigger(token) != ENTRY_READY)


def skipped(d: Decision) -> str:
    if d.faults:
        return "Worker fault: " + ", ".join(d.faults)
    if d.vetoes:
        return "Veto · " + " + ".join(ROLE_NAMES.get(k, k) for k in d.vetoes)
    if d.yes >= APPROVALS:
        names = ROLE_NAMES | NAMES
        failed = [names[v["agent"]] for v in d.votes if v["agent"] in REQUIRED and v["vote"] != "YES"]
        return "Required check · " + (", ".join(failed) or "Fresh market evidence needed")
    return f"Below quorum ({d.yes}/12)"


def count_fills(before: list, after: list) -> list:
    """History has a rolling limit. Match its old suffix to the new prefix."""
    if not before:
        return after
    for i in range(len(before)):
        if before[i:] == after[:len(before) - i]:
            return after[len(before) - i:]
    return after


def _next_cycle_base(previous, watching):
    """A crash after journaling a review must not repeat its scan number."""
    finished = previous.get("cycle", 0)
    reserved = previous.get("reserved_cycle")
    if (watching and previous.get("mode") == "live" and previous.get("paper") is False
            and previous.get("phase") == "scanning" and type(finished) is int and finished >= 0
            and type(reserved) is int and reserved == finished + 1):
        return reserved
    return finished


def _idle_status(path, report):
    """Only an explicitly disconnected, empty, disarmed scanner gets extra time."""
    view = report.get("portfolio")
    scans = report.get("scans")
    return (path.name == "status.json" and report.get("mode") == "live"
            and report.get("paper") is False and report.get("phase") in ("scanning", "watching")
            and isinstance(view, dict) and view.get("connected") is False
            and view.get("authorized") is False and view.get("armed") is False
            and view.get("pending") is False and view.get("positions") == []
            and isinstance(scans, list) and all(isinstance(s, dict)
                and s.get("approved") is False and s.get("entered") is False for s in scans)
            and path.with_name("DISARM").is_file() and not path.with_name("STOP").exists())


def _write_status(path, report):
    """One extra bounded replacement, never a retry of a review or order."""
    started = _elapsed_clock()
    try:
        write(path, report)
    except OSError as exc:
        # This applies only to the failed atomic rename of a status snapshot
        # after normal retries. Keep the original timestamps and ballot set.
        if (os.name != "nt" or getattr(exc, "pip_pulse", None) != "status.json"
                or getattr(exc, "pip_atomic_replace", False) is not True
                or getattr(exc, "winerror", None) not in (5, 32, 33)
                or _elapsed_clock() - started > .55 or not _idle_status(path, report)):
            raise
        time.sleep(.100)
        if _elapsed_clock() - started > .70 or not _idle_status(path, report):
            raise
        write(path, report)


class Pipeline:
    """One account writer per data mode. Unknown live evidence stays unknown."""
    def __init__(self, state: Path, portfolio: Portfolio, interval: int = 60,
                 run_id: str = "", *, engine: VotingEngine | None = None, local_profiles=False):
        self.dir = state
        self.account = portfolio
        self.watching = hasattr(portfolio, "voting_snapshot")
        self.local_profiles = self.watching and local_profiles
        self.mode = portfolio.snapshot()["mode"]
        self.engine = engine or VotingEngine()
        self.workers = None  # Bound to the live session's VoterPool by the supervisor.
        self.log = state / "decisions.jsonl"
        self._volume_clients = weakref.WeakKeyDictionary()
        self.reviews = load_history(self.log, time.time()) if self.watching else {}
        self.review_summary = ReviewSummary()
        self.warning_ready = False
        # Last verified warning index for discovery scheduling only. The
        # authoritative check still rebuilds and validates the current history.
        self.issuer_warnings = frozenset()
        self.followups = FollowUps()
        self.run_id = run_id
        self.interval = interval
        previous = read(state / "status.json") if run_id else {}
        previous_totals = previous.get("totals", {})
        self.totals = {key: previous_totals.get(key, 0) for key in
                       ("scans", "approved", "entries", "vetoes", "errors", "previews")}
        self.cycle = _next_cycle_base(previous, self.watching)
        self.events = previous.get("events", [])[-10:]
        self.status = {
            "cycle": self.cycle, "at": previous.get("at", 0), "run_id": run_id,
            "mode": self.mode, "paper": not self.watching, "interval": interval, "pid": os.getpid(),
            "sources": {}, "scans": [], "events": self.events, "totals": self.totals,
            "role_labels": dict(ROLE_NAMES), "roster": "flip12-v1",
            "agents": {name: {"ok": 0, "faults": 0, "last": 0} for name in AGENTS},
            "fault_streak": 0, "feed_outages": 0,
        }

    def event(self, text: str):
        self.events.append(text)
        del self.events[:-10]

    def publish(self, phase: str):
        if self.workers:
            self.status["workers"] = self.workers.snapshot()
        self.status.update(phase=phase, progress_at=time.time(), portfolio=self.account.snapshot())
        if self.watching:
            self.totals["entries"] = sum(f["action"] == "BUY" for f in self.status["portfolio"]["history"])
        _write_status(self.dir / "status.json", self.status)

    def publish_workers(self):
        # Refresh real child pulses without extending the scan watchdog deadline
        # or publishing partially completed scan/ledger changes.
        if self.workers:
            current = read(self.dir / "status.json")
            if current.get("run_id") == self.run_id:
                current["workers"] = self.workers.snapshot()
                if self.watching:
                    current["portfolio"] = self.account.snapshot()
                    current["totals"]["entries"] = sum(
                        f["action"] == "BUY" for f in current["portfolio"]["history"])
                _write_status(self.dir / "status.json", current)

    def mark(self, batch: Batch, now: float, *, held_only: bool = False):
        if batch.source != self.mode or any(c.source != self.mode for c in batch.candidates):
            raise ValueError("Mixed or unidentified quote modes")
        if self.watching:
            return
        before = self.account.snapshot()["history"]
        events = self.account.mark(batch.marks, now, batch.marks_at, batch.quote_times,
                                   batch.depths, held_only=held_only)
        after = self.account.snapshot()
        for item in count_fills(before, after["history"]):
            append(self.log, {**item, "event": "exit", "mode": self.mode,
                              "equity": after["equity"]})
        for line in events:
            self.event(line)
            if "halt" in line:
                append(self.log, {"at": now, "event": "breaker", "mode": self.mode,
                                  "message": line, "halt_until": after["halt_until"]})

    async def _complete(self, client, token: Candidate) -> Candidate:
        if client is None or token.source != "live":
            return token
        if self.watching and os.getenv("ENABLE_GMGN", "").lower() == "true":
            # Read-only creator evidence is useful even when other checks veto.
            try:
                async with asyncio.timeout(13):
                    token = await enrich_gmgn(client, token)
            except Exception:
                token = replace(token, dev_rugs=token.dev_rugs if token.dev_rugs else None,
                                dev_dumps=token.dev_dumps if token.dev_dumps else None,
                                notes=(*token.notes, "GMGN: evidence unavailable"))
        async def audit():
            if rug_issues(token, time.time()):
                return token
            return await cross_check(client, token)

        async def migration():
            try:
                async with asyncio.timeout(6):
                    result = await enrich_migration(client, token)
                    if (result.mint, result.pair) == (token.mint, token.pair):
                        return result
            except Exception:
                pass
            return replace(token, migration_verified=None, migration_at=None,
                           migration_mint="", migration_pool="", migration_source="",
                           migration_status="Migration check unavailable")

        # These independent checks use the very same immutable pool. A new
        # migration read must never restore a field rejected by the audit.
        checked, moved = await asyncio.gather(audit(), migration())
        return replace(checked, migration_verified=moved.migration_verified,
                       migration_at=moved.migration_at, migration_mint=moved.migration_mint,
                       migration_pool=moved.migration_pool, migration_source=moved.migration_source,
                       migration_status=moved.migration_status)

    async def _routes(self, client, token: Candidate, book: dict, *, defer=False) -> Candidate:
        if token.source == "mock" and self.mode == "mock":
            return fictional_quote(token, make_plan(token, book).amount)
        if client is None or token.source != "live":
            return token
        reason = ""
        if rug_issues(token, time.time()) or token.migration_verified is False:
            reason = "Quote skipped after a failed safety check"
        elif not recent_sale(token, time.time()):
            reason = "Quote skipped · no verified recent independent sale"
        elif book.get("halt_until") or book.get("stale") or len(book.get("positions", ())) >= 3:
            reason = "Quote skipped · account is unavailable or full"
        elif chart_blocks_entry(token, book):
            reason = CHART_DEFERRED
        elif defer:
            reason = ("Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass"
                      if unreachable(token) else "Quote deferred · at least three independent checks cannot pass")
        else:
            reading = False

            async def check(**options):
                nonlocal reading
                reading = True
                return await enrich_quotes(client, token, plan, **options)

            try:
                plan = make_plan(token, book)
                if (book.get("armed") is True and book.get("authorized") is True
                        and book.get("funded") is True and not book.get("reference_only")
                        and book.get("pending") is False and book.get("positions") == []
                        and token.migration_verified is True):
                    # Use the wallet's exact public routing constraints only
                    # on independently verified markets. No wallet identifier
                    # or session detail is passed to the public quote reader.
                    # Direct USDC screening is specific to the market roster.
                    # The original roster keeps its existing public quote path.
                    from live.tokens import USDC
                    if ((token.quote_mint != USDC or market_session(book))
                            and preview_market(token, time.time())):
                        return await check(preview=True, usdc=book.get("usdc_price"))
                    if fee_room(token, book.get("sol_price")):
                        from core.limits import limits_for

                        if plan.amount == float(limits_for(book).max_entry):
                            return await check(narrow_bridge=True)
                return await check()
            except Exception:
                reason = ("Indicative route unavailable" if reading
                          else "Quote skipped · route preparation unavailable")
        return clear_quote(token, reason)

    async def _public_size(self, client, token: Candidate) -> tuple[int | None, str]:
        if client is None or token.source != "live" or not enabled("ENABLE_TELEGRAM_PUBLIC"):
            return None, ""
        if not token.tg_link:
            return None, "No public Telegram link listed"
        try:
            async with asyncio.timeout(6.3):
                return await public_channel(client, token.tg_link)
        except Exception:
            return None, "Channel lookup unavailable"

    async def _social(self, client, token: Candidate, *, selected=True, early=False, reuse=False) -> Candidate:
        if client is None or token.source != "live":
            return token
        # Keep the independent Telegram checks even if a scarce X search
        # would not be useful on this token.
        try:
            result = await enrich_social(client, token,
                                         x_reader=weir_reader if enabled("ENABLE_WEIR") else None,
                                         allow_search=selected and token.quote_full is True,
                                         early=early, reuse_weir=reuse)
            if not selected and token.quote_full is True and result.x_status.startswith("search skipped"):
                result = replace(result, x_status="Search skipped · outside this scan’s free sample")
        except Exception:
            result = replace(token, x_at=None, x_status="X sample unavailable",
                             tg_at=None, tg_status="Telegram sample unavailable")
        if enabled("ENABLE_TELEGRAM_PUBLIC") and not (
                enabled("ENABLE_TELEGRAM_BOT") or enabled("ENABLE_TELEGRAM_EXPORT")):
            result = replace(result, tg_status="Channel sizes only · no post sample",
                             tg_mentions=None, tg_at=None, tg_independent=None)
        return result

    async def process(self, batch: Batch, *, client=None, now: float | None = None,
                      stopped=lambda: False, telegram_pool=(), resting_pools=()):
        clock = time.time if now is None else lambda: now
        if stopped():
            return
        # Never import mock prices into the live ledger, even on a feed error.
        self.mark(batch, clock())
        self.cycle += 1
        preview = not batch.candidates and self.mode == "live" and not self.watching
        sources = dict(batch.sources)
        sources.pop("Telegram direct", None)
        candidates = batch.candidates
        if preview:
            candidates = demo_batch(0, clock()).candidates
            sources["Preview"] = "No live candidates. Mock ballots only"
            self.totals["previews"] += 1
            self.status["feed_outages"] += 1
            self.event("No live candidates. Mock preview cannot trade.")
        elif not candidates and self.watching:
            self.status["feed_outages"] += 1
            self.event("No live candidates, waiting for fresh data")
        else:
            self.status["feed_outages"] = 0
        market_requested = self.watching and market_session(self.status.get("portfolio", {}))

        async def discussions():
            if (market_requested or not tg_guest.enabled() or client is None or not self.watching
                    or batch.source != "live" or preview or stopped()):
                tg_guest.disconnect()
                return {}
            try:
                return await tg_guest.prepare(candidates, telegram_pool)
            except Exception:
                tg_guest.disconnect()
                return {"Telegram stream": tg_guest.failure_status()}

        growth = (not market_requested and self.watching and batch.source == "live" and client is not None
                  and enabled("ENABLE_TELEGRAM_PUBLIC") and not stopped())

        async def audiences():
            if not growth:
                tg_growth.disconnect(client)
                return
            try:
                async with asyncio.timeout(4):
                    await tg_growth.observe(client, candidates, telegram_pool, resting=resting_pools)
            except Exception:
                tg_growth.disconnect(client)

        # Public counts and the study share a single deduplicated reader.
        # Finish them before quoting so a slow count cannot age an entry.
        tokens, social_status, sizes, _ = await asyncio.gather(
            asyncio.gather(*(self._complete(client, c) for c in candidates)), discussions(),
            asyncio.gather(*(self._public_size(client, c) for c in candidates))
            if not market_requested else asyncio.sleep(0, result=[(None, "")] * len(candidates)), audiences())
        sources.update(social_status)
        book = self.account.voting_snapshot() if self.watching else self.account.snapshot()
        if stopped():
            return
        quote_time = clock()
        market = self.watching and self.mode == "live" and market_session(book)
        # A social-data ceiling cannot predict the market roster's votes.
        # Safety, sizing and sale checks in _routes remain mandatory.
        deferred = set() if market else deferred_quotes(tokens, book, self.cycle, quote_time)
        order = (quote_order(tokens, deferred, quote_time, market=market,
                             issuer_warnings=self.issuer_warnings) if self.watching
                 else list(range(len(tokens))))
        routed = await asyncio.gather(*(self._routes(client, tokens[i], book, defer=i in deferred)
                                        for i in order))
        for i, token in zip(order, routed):
            tokens[i] = token
        if self.watching:
            if market:
                skipped_charts = sum(t.quote_status == CHART_DEFERRED for t in tokens)
                sources["Quote scheduling"] = f"{skipped_charts} deferred after required Sniper chart check"
            else:
                sources["Quote scheduling"] = f"{len(deferred)} deferred below 10 possible votes"
        if stopped():
            return
        use_weir = not market and enabled("ENABLE_WEIR")
        eligible = set()
        local_free = (self.local_profiles and use_weir and client is not None
                      and book.get("armed") is True and not book.get("reference_only"))
        chosen = (await x_slot(tokens, book, clock(), eligible=eligible,
                               client=client if local_free else None) if use_weir else None)
        early = None
        if local_free and chosen is None:
            early = await early_x_slot(tokens, book, clock(), client=client)
            if early is not None:
                chosen = early
                eligible.add(early)
        if self.local_profiles and not local_free:
            from data.x_window import clear
            clear(client)
        from data.weir_quota import search_room
        with search_room(book, start=self.status.get("scan_started_at"), now=clock(),
                         period=self.interval, selected=bool(local_free and chosen is not None)):
            if not market:
                tokens = await asyncio.gather(*(self._social(
                    client, c, selected=not use_weir or i == chosen,
                    **({"early": i == early, "reuse": True} if local_free and i == chosen else {}))
                    for i, c in enumerate(tokens)))
        if local_free and chosen is not None:
            stage = "Early check at eight" if early is not None else "Deciding vote"
            if "X window reused" in tokens[chosen].notes:
                stage += " · same recent posts"
            sources["X timing"] = stage
        for i, (token, original) in enumerate(zip(tokens, candidates)):
            if client is not None and token.source == "live":
                same = (token.mint, token.pair, token.tg_link) == (original.mint, original.pair, original.tg_link)
                members, status = sizes[i] if same and enabled("ENABLE_TELEGRAM_PUBLIC") else (None, "")
                tokens[i] = replace(token, tg_members=members, tg_public_status=status)
        if use_weir and (book.get("armed") or book.get("funded") or book.get("authorized")):
            for i, token in enumerate(tokens):
                if i != chosen and token.x_status == "Search skipped · outside this scan’s free sample":
                    reason = ("Search saved · no qualifying gap to 10" if chosen is None
                              else "Search saved · another candidate got this scan’s slot")
                    if book.get("reference_only") or book.get("armed") is not True:
                        reason = "Search saved · waiting for a verified wallet size"
                    tokens[i] = replace(token, x_status=reason)
        if not market and self.local_profiles and enabled("ENABLE_WEIR"):
            from data.weir_quota import usage_text
            credits = os.getenv("WEIR_DAILY_CREDITS", "0")
            sources["X allowance"] = await asyncio.to_thread(
                usage_text, int(credits) if credits in ("25", "50") else 0)
        self.status["risk_outage"] = (not preview and bool(tokens)
                                      and not any(c.audit_at and c.macro_at for c in tokens))
        if not preview and self.mode == "live":
            if self.watching:
                sources["GMGN"] = (gmgn_status(client)
                                   if os.getenv("ENABLE_GMGN", "").lower() == "true" and client is not None
                                   else "off · connect a read-only key")
            sources["Auxiliary"] = (f"{sum(t.wash_pct is not None for t in tokens)} tape / "
                                    f"{sum(t.dev_at is not None for t in tokens)} dev / "
                                    f"{sum(t.x_at is not None for t in tokens)} X / "
                                    f"{sum(t.tg_at is not None for t in tokens)} Telegram")
        roster = MARKET if market else ORIGINAL
        if self.status["roster"] != roster:
            self.review_summary = ReviewSummary()
            self.status.pop("review_summary", None)
        self.status.update(roster=roster, role_labels=ROLE_NAMES | NAMES if market else dict(ROLE_NAMES))
        windows = {}
        if self.watching and self.mode == "live" and (market or (self.dir / market_history.INDEX).exists()):
            try:
                # Warnings survive account pauses, restarts and changes of pool.
                known = await asyncio.to_thread(market_history.record_warnings, self.dir, tokens,
                                                initialize=not self.warning_ready)
                self.warning_ready = True
                if market and tokens:
                    windows = await asyncio.to_thread(market_history.histories, self.dir, tokens,
                                                      self.cycle, clock())
                self.issuer_warnings = frozenset(known) if type(known) is set else frozenset()
            except (ValueError, OSError, KeyError, TypeError, ArithmeticError, RecursionError):
                self.warning_ready = False
                self.issuer_warnings = frozenset()
                self.event("Market history unavailable. Replacement entries blocked.")
        if market:
            for k in ("X timing", "X connection", "X allowance", "Channel sizes", "Telegram stream",
                      "Telegram direct", "Telegram growth", "Auxiliary"):
                sources.pop(k, None)

        def history(token):
            return windows.get(token.mint) or market_history.unavailable(token, self.cycle, clock())

        # No concurrent account mutation. Each decision stays bound to its token.
        async def ballot(token):
            if market:
                windows[token.mint] = history(token)
            extra = {"market": windows[token.mint]} if market else {}
            decision, plan = await self.engine.evaluate(token, book, clock(), **extra)
            if (decision.approved and client is not None and not preview and not stopped()
                    and not book["stale"] and len(book["positions"]) < 3):
                decision = await review(client, token, decision, self.dir)
            return token, decision, plan

        ballots = await asyncio.gather(*(ballot(t) for t in tokens))
        growth_labels = [""] * len(tokens)
        sources.pop("Telegram growth", None)
        if growth and not stopped():
            try:
                study, labels = tg_growth.report(client, tokens)
                if len(labels) == len(tokens) and (label := tg_growth.safe_summary(study.get("Telegram growth"))):
                    growth_labels = [tg_growth.safe_detail(value) for value in labels]
                    sources["Telegram growth"] = label
            except Exception:
                tg_growth.disconnect(client)
        scans = []
        pair_times = []
        anchors = []
        faults = 0
        for index, (token, decision, plan) in enumerate(ballots):
            if stopped():
                return
            if (client is not None and self.watching and book.get("armed") is True
                    and not decision.faults and not decision.vetoes and 7 <= decision.yes < APPROVALS
                    and token.dev_at is None and token.quote_full is True and token.quote_status == "verified"):
                creator.focus_review(client, token)
            # Other positions may have changed while feeds or reviews were in flight.
            # Recompute sizing and all dependent votes against the current ledger.
            current = self.account.voting_snapshot() if self.watching else self.account.snapshot()
            ballot_book = book
            if decision.approved and current != book and not preview:
                ballot_book = current
                original = decision
                if token.source == "mock" and self.mode == "mock":
                    token = fictional_quote(token, make_plan(token, current).amount)
                elif client is not None and make_plan(token, current).amount != plan.amount:
                    # A size-specific quote cannot follow a size change. Wait for
                    # a new full scan and new external evidence instead.
                    token = clear_quote(token, "Quoted size changed")
                else:
                    token = check_preview_rate(token, current.get("usdc_price"))
                extra = {"market": history(token)} if market else {}
                decision, plan = await self.engine.evaluate(token, current, clock(), **extra)
                if decision.approved:
                    # Optional external review covered the same immutable market
                    # snapshot. Never call a second time just because equity changed.
                    prior_guard = next(v for v in original.votes if v["agent"] == "RUG_GUARD")
                    merged = [prior_guard if v["agent"] == "RUG_GUARD" else v for v in decision.votes]
                    decision = replace(tally(merged, decision.faults), binding=(token, plan))
            if market and decision.approved:
                decision = replace(decision, approved=bool(qualified(decision) and market_session(current)
                    and current.get("armed") is True and self.warning_ready))
            if stopped():
                return
            at = clock()
            for name in AGENTS:
                row = self.status["agents"][name]
                if any(e.startswith(name + ":") for e in decision.faults):
                    row["faults"] += 1
                else:
                    row["ok"] += 1
                row["last"] = at
            faults += len(decision.faults)
            if local_free and not preview and early is not None and index == early:
                from data.x_window import mark_near_miss
                mark_near_miss(client, token, decision)
            if preview:
                action = "Preview only, no orders"
                entered = False
            else:
                self.totals["scans"] += 1
                self.totals["approved"] += int(decision.approved)
                self.totals["vetoes"] += int(bool(decision.vetoes))
                if decision.approved and self.workers and not self.workers.ready():
                    entered, action = False, "Voter pool recovering, entry blocked"
                elif decision.approved and self.watching:
                    entered = False
                    action = "Awaiting wallet checks" if current.get("armed") else "Watch only, wallet not armed"
                elif decision.approved:
                    entered, action = self.account.enter(token, plan, decision, at)
                else:
                    entered, action = False, skipped(decision)
                if entered:
                    self.totals["entries"] += 1
                    self.event(action)
            scan = {
                "at": at, "cycle": self.cycle, "symbol": token.symbol, "mint": token.mint,
                "change_5m": token.change_5m, "liquidity_usd": token.liquidity_usd,
                "source": token.source, "price": token.price, "votes": decision.votes,
                "yes": decision.yes, "vetoes": decision.vetoes,
                "approved": decision.approved, "faults": decision.faults,
                "reference_only": bool(ballot_book.get("reference_only")),
                "action": action, "amount": plan.amount, "entered": entered,
                "token_program": LABELS.get(token.token_program, "unknown"),
                "mint_check": token.mint_check or "not verified",
                "roster": roster, **describe(token, plan, at),
                "sniper_trigger": trigger(token),
                "evidence_hash": fingerprint(asdict(token)),
            }
            # Display only, after the decision. Never attach wallet-specific
            # figures to reference screens or pass a display estimate to a vote.
            if (self.watching and self.mode == "live" and not preview
                    and not scan["reference_only"] and scan.get("quote_coverage") is True
                    and ballot_book.get("armed") is True):
                scan.update(cost_preview(token, plan, at))
            if market:
                ctx = history(token)
                scan.update(market_at=ctx.current.at, market_hash=market_history.digest(ctx))
                for key in ("x_status", "tg_status", "x_coverage", "tg_coverage", "social_coverage"):
                    scan.pop(key, None)
            if growth_labels[index]:
                scan["tg_growth"] = growth_labels[index]
            if (not market and self.watching and client is not None and not preview and token.source == "live"
                    and (origin := tg_guest.sample_source(token.mint))):
                scan["tg_source"] = origin
                if origin == "Direct opt-ins":
                    if counts := tg_guest.direct_progress(token.mint):
                        scan["tg_window"] = counts
            scans.append(scan)
            if self.watching and self.mode == "live":
                if client is None and scan.get("quote_status") == "Missing full entry and exit quotes":
                    pair_times.append({"quote_check": "not checked",
                                       "quote_status": "Quote skipped · public reader unavailable"})
                else:
                    pair_times.append({"quote_at": token.quote_at, "exit_quote_at": token.exit_quote_at}
                                      if scan.get("quote_coverage") is True else {})
            event = ("preview" if preview else "buy" if entered else
                     "approval" if self.watching and decision.approved else "skip")
            record = {**scan, "event": event, "mode": self.mode,
                      "plan": asdict(plan), "evidence": asdict(token)}
            append(self.log, record)
            if self.watching:
                remember(self.reviews, record, at)
                if not preview and batch.source == "live":
                    anchors.append((scan, token))
        if not preview and self.mode == "live":
            sources.update(source_summary(scans, market=market))
            if self.watching:
                sources.update(opportunity_summary(scans, len(eligible) if use_weir else None))
                sources["Trade samples"] = trade_samples(tokens, scans)
                # Optional diagnostics never participate in an order, delay an
                # RPC call or prevent publication of a verified safety signal.
                self.status.pop("review_summary", None)
                self.status.pop("followups", None)
                try:
                    self.status["review_summary"] = self.review_summary.observe(scans)
                    if batch.source == "live":
                        for scan, token in anchors:
                            self.followups.start(scan, token)
                        self.status["followups"] = self.followups.measure(batch.research_quotes, clock())
                except Exception:
                    self.followups = FollowUps()
                    self.review_summary = ReviewSummary()
                    self.status.pop("review_summary", None)
                    self.status.pop("followups", None)
                    self.event("Price follow-up unavailable. Restarting local counters.")
        self.totals["errors"] += faults
        if faults:
            self.event(f"{faults} agent faults, affected trades blocked")
        write(self.dir / "market.json", {"at": clock(), "charts": batch.charts,
                                        "ticker": batch.ticker, "source": batch.source})
        if self.watching:
            # Public evidence and ballots only. The signing session re-checks every gate.
            write(self.dir / "signals.json", {"at": clock(), "run_id": self.run_id,
                  "cycle": self.cycle, "candidates": [asdict(t) for t in tokens],
                  **({"roster": MARKET} if market else {})})
            end = clock()
            elapsed = max(0., end - self.status.get("scan_started_at", end))
            if "scan_started_at" in self.status:
                unit = "review" if len(scans) == 1 else "reviews"
                sources["Scan timing"] = (f"{elapsed:.1f}s elapsed · {self.interval}s target · "
                                          f"{len(scans)} {unit}")
            self.status["next_scan_at"] = end + next_delay(
                self.interval, elapsed, outage=bool(self.status["feed_outages"]),
                approved=any(row["approved"] for row in scans))
        self.status.pop("reserved_cycle", None)
        self.status.update(cycle=self.cycle, at=clock(), sources=sources, scans=scans,
                           fault_streak=self.status["fault_streak"] + 1 if faults else 0)
        if self.watching and self.mode == "live":
            # Attach the clocks only to the completed status copy, never to a
            # ballot, decision archive, follow-up, signal or signing request.
            self.status["scans"] = [row | pair for row, pair in zip(scans, pair_times)]
            self.status["quote_monitor"] = summarize_quotes(self.status)
        self.publish("watching")

    async def live_cycle(self, feeds: MarketFeeds, stopped=lambda: False, limit: int = 3):
        self.status["scan_started_at"] = time.time()
        self.status.pop("next_scan_at", None)
        windows = None
        if isinstance(feeds, MarketFeeds):
            gecko_window.enable(feeds.client)
            feeds.direct_enabled = self.watching
            # One public discovery list only if the funded scanner is idle.
            # Quotes, open positions, exits and pending orders have priority.
            view = self.account.snapshot()
            feeds.funded_search = bool(
                self.watching and view.get("armed") is True and view.get("authorized") is True
                and view.get("funded") is True and not view.get("stale") and not view.get("halt_until")
                and view.get("pending") is False and view.get("positions") == []
                and not any(r.get("approved") for r in self.status.get("scans", ())))
            feeds.search_sol_price = view.get("sol_price") if feeds.funded_search else None
            feeds.issuer_warnings = (self.issuer_warnings if feeds.funded_search and self.warning_ready
                                      and market_session(view) and "DEV_WATCHER" in REQUIRED else frozenset())
            # This strategy requires the exact PumpSwap migration proof. Keep
            # other rosters, watch mode, positions and active entries unchanged.
            feeds.migration_priority = bool(
                self.mode == "live" and feeds.funded_search and self.warning_ready
                and market_session(view) and {"MIGRATION", "DEV_WATCHER"} <= REQUIRED)
            if self.watching:
                creator.public_history(feeds.client, idle=feeds.funded_search)
            feeds.scan_epoch = self.status["scan_started_at"]
        if self.watching and isinstance(feeds, MarketFeeds):
            self.reviews = {k: v for k, v in self.reviews.items()
                            if 0 <= self.status["scan_started_at"] - v.at <= LOOKBACK}
            feeds.prior_reviews = self.reviews
            if feeds.client not in self._volume_clients:
                saved = await asyncio.to_thread(load_windows, self.dir, time.time())
                self._volume_clients[feeds.client] = attach_windows(feeds.client, saved)
            windows = self._volume_clients[feeds.client]
        if self.watching and self.run_id:
            # Reserve the next ID in the existing start-of-scan snapshot. If
            # publication fails after a journal append, the replacement worker
            # skips this ID. Its startup report never adopts the old ballots.
            self.status["reserved_cycle"] = self.cycle + 1
        self.publish("scanning")
        if self.local_profiles:
            from data.local_access import refresh_query_access
            from data.free_limit import apply_cap
            from data.social_access import refresh_social_access
            refresh_query_access()
            refresh_social_access()
            apply_cap()

        async def collect_market():
            if isinstance(feeds, MarketFeeds):
                # Only a successful discovery read may carry leads into this scan.
                feeds.telegram_leads = ()
            try:
                async with asyncio.timeout(35):
                    batch = await feeds.scan(self.account.held(), limit)
                    return batch, getattr(feeds, "telegram_leads", ()), getattr(feeds, "resting_pools", ())
            except TimeoutError as exc:
                code = type(exc).__name__
                self.totals["errors"] += 1
                append(self.log, {"at": time.time(), "event": "error", "reason": code})
                return Batch(source="live", sources={"Market": "unavailable (" + code + ")"}), (), ()

        market_requested = self.watching and market_session(self.status.get("portfolio", {}))

        async def warm_telegram():
            if market_requested:
                tg_guest.disconnect()
                forget_window()
                return ""
            if tg_guest.enabled():
                forget_window()
                return ""
            tg_guest.disconnect()
            if (enabled("ENABLE_TELEGRAM_BOT") and enabled("TELEGRAM_CONSENT_CONFIRMED")
                    and not enabled("ENABLE_TELEGRAM_EXPORT")):
                try:
                    async with asyncio.timeout(3.6):
                        await telegram_rows(int(time.time()))
                    return "collecting authorized posts"
                except TelegramUnavailable as exc:
                    return exc.status
                except Exception:
                    return "collecting posts unavailable"
            forget_window()
            return ""

        async def connections():
            if market_requested or not self.local_profiles:
                return {}
            try:
                return await connection_checks(feeds.client)
            except Exception:
                return {"X connection": "Connection check unavailable",
                        "Channel sizes": "Connection check unavailable"}

        (batch, telegram_pool, resting_pools), tg_state, checks = await asyncio.gather(
            collect_market(), warm_telegram(), connections())
        if windows is not None and batch.source == "live" and not stopped():
            await asyncio.to_thread(save_windows, self.dir, windows, time.time())
        batch.sources.update(checks)
        if tg_state:
            batch.sources["Telegram stream"] = tg_state
        if self.watching and batch.source == "live" and not stopped():
            try:
                async with asyncio.timeout(14):
                    candidates, checks = await screen(
                        feeds.client, batch.candidates, self.cycle,
                        bool(self.account.snapshot().get("authorized")), True)
            except Exception:
                # Failure to check the mint can never fall back to a pass.
                candidates = [replace(c, contract_safe=False, mint_check="unverified", mint_decimals=None)
                              for c in batch.candidates]
                checks = {"Solana mint": "unverified · entries blocked", "Jupiter": "unavailable"}
            batch.candidates = candidates
            batch.sources.update(checks)
        await self.process(batch, client=feeds.client, stopped=stopped,
                           telegram_pool=telegram_pool, resting_pools=resting_pools)
        # A long signature walk can span scans. Give the wallet priority
        # as soon as an approval is published, before the next event-loop turn.
        if (self.watching and isinstance(feeds, MarketFeeds)
                and any(r.get("approved") for r in self.status.get("scans", ()))):
            creator.public_history(feeds.client, idle=False)

    async def check_positions(self, feeds: MarketFeeds, stopped=lambda: False):
        held = self.account.held()
        if not held or stopped():
            return
        try:
            async with asyncio.timeout(7):
                batch = await feeds.reprice(held)
        except TimeoutError as exc:
            batch = Batch(source="live", sources={"Held": "unavailable (" + type(exc).__name__ + ")"})
        if not stopped() and set(held).intersection(self.account.held()):
            # Preserve positions opened while the held-only HTTP request ran.
            # A quote requested for an older lot must not erase a new one.
            current = self.account.snapshot()["positions"]
            if not batch.quote_times and batch.marks_at is not None:
                batch.quote_times = dict.fromkeys(batch.marks, batch.marks_at)
            for p in current:
                if p["mint"] not in held and not p["stale"]:
                    batch.marks[p["mint"]] = p["price"]
                    batch.quote_times[p["mint"]] = p["quote_at"]
            self.mark(batch, time.time(), held_only=True)
            self.status["sources"].update(batch.sources)
            self.publish(self.status.get("phase", "watching"))
