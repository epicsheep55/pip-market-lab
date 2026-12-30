"""Read-only Solana market feeds. Never substitute synthetic fields into live data."""
from __future__ import annotations

import asyncio
import json
import math
import re
import time
from collections import defaultdict
from contextvars import ContextVar
from dataclasses import dataclass, replace
from email.utils import format_datetime, parsedate_to_datetime
from typing import NamedTuple

import httpx

from agents.common import fresh, number
from agents.market import ENTRY_READY, entry_signal
from core.models import Batch, Candidate, MAX_AGE
from data import gecko_window
from data.creator import (claim_rechecks, close_creator_reads, continue_history,
                          creator_rechecks, origin_rechecks)
from data.direct_pools import DirectPools
from data.entry_quotes import public_leads
from data.jupiter_leads import JupiterLeads
from data.discovery import NETWORK, SKIP, LaunchQueue, leads
from data.evidence import enrich, gecko_backoff, gecko_cooling_down, prefetch_tape, record_volume
from data.gmgn import market_client
from data.market_checks import _COOL, mint_address
from data.migration import canonical_pump_address
from data.public_links import token_links
from data.public_context import PublicContext, market_context
from data.review_memory import OFF_BAND_SECONDS, Key, LastReview, directional_counts, measured_surge
from data.shrine import close_shrine, has_recent_sample, shrine_status, watch_pools
from live.tokens import USDC, WSOL

DEX = "https://api.dexscreener.com"
RUG = "https://api.rugcheck.xyz/v1/tokens"
BINANCE = "https://data-api.binance.vision/api/v3/klines"
USDC_USD = ("https://api.coingecko.com/api/v3/simple/price"
            "?ids=usd-coin&vs_currencies=usd&include_last_updated_at=true")
PEG_MIN, PEG_MAX = 0.995, 1.005
TRENDING_TTL = 300
WATCH_TTL = 25 * 60
WATCH_CAP = 90
WATCH_BATCH = 30
WATCH_INTERVAL = 30
MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
SPL = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
SPL_2022 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"


def _address(value) -> str:
    return value if isinstance(value, str) and MINT.fullmatch(value) else ""


def _num(value, low=0, high=1e16) -> float | None:
    if type(value) not in (float, int, str):
        return None
    try:
        val = float(value)
    except (OverflowError, ValueError):
        return None
    return val if math.isfinite(val) and low <= val <= high else None


def _count(value) -> int | None:
    return value if type(value) is int and 0 <= value < 10**9 else None


def _map(value) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value) -> list[dict]:
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


class _PricedPool(NamedTuple):
    row: dict
    mint: str
    pool: str
    price: float
    depth: float | None


def _priced_pool(pair: dict) -> _PricedPool | None:
    base = _map(pair.get("baseToken"))
    mint, pool = _address(base.get("address")), _address(pair.get("pairAddress"))
    price = _num(pair.get("priceUsd"), 1e-20, 1e10)
    if pair.get("chainId") != "solana" or not (mint and pool and price):
        return None
    return _PricedPool(pair, mint, pool, price, _num(_map(pair.get("liquidity")).get("usd")))


def _candidate(quote: _PricedPool, at: float) -> Candidate:
    pair, mint, pool, price, depth = quote
    base = pair["baseToken"]
    symbol = re.sub(r"[^a-zA-Z0-9.$_-]", "", str(base.get("symbol") or ""))[:15]
    created = _num(pair.get("pairCreatedAt"), 1e12, at * 1000)
    trades = _map(_map(pair.get("txns")).get("m5"))
    change, volume = _map(pair.get("priceChange")), _map(pair.get("volume"))
    venue = pair.get("dexId")
    return Candidate(
        mint=mint, symbol=symbol or mint[:7], pair=pool, price=price, observed_at=at,
        dex_id=venue if isinstance(venue, str) and re.fullmatch(r"[a-z0-9_-]{1,48}", venue) else "",
        quote_mint=_address(_map(pair.get("quoteToken")).get("address")),
        **token_links(_map(pair.get("info")).get("socials")),
        age_minutes=(at - created / 1000) / 60 if created else None,
        liquidity_usd=depth,
        volume_5m=_num(volume.get("m5")), volume_1h=_num(volume.get("h1")),
        buys_5m=_count(trades.get("buys")), sells_5m=_count(trades.get("sells")),
        change_5m=_num(change.get("m5"), -100), change_1h=_num(change.get("h1"), -100),
    )


def _quote(pair: dict, at: float) -> Candidate | None:
    quote = _priced_pool(pair)
    return _candidate(quote, at) if quote else None


def _deepest_quotes(data, mints, at: float) -> dict[str, Candidate]:
    """Expand links and market details once per requested mint, preserving first-seen ties."""
    requested = set(mints)
    best: dict[str, _PricedPool] = {}
    for row in _rows(data):
        quote = _priced_pool(row)
        if quote is None or quote.mint not in requested:
            continue
        previous = best.get(quote.mint)
        if previous is None or (quote.depth or 0) > (previous.depth or 0):
            best[quote.mint] = quote
    return {mint: _candidate(quote, at) for mint, quote in best.items()}


def _rank(c: Candidate):
    """Prioritize liquid, mature pools with SCOUT activity before comparing volume."""
    age, depth = c.age_minutes or 0, c.liquidity_usd or 0
    volume = c.volume_5m or 0
    # Match the SCOUT window exactly. This only orders discovery leads.
    surge = (c.volume_1h is not None and c.volume_1h >= volume
             and volume >= 2 * (c.volume_1h - volume) / 11)
    active = volume >= 1000 and (10 <= age <= 1440 or surge)
    periods = max(1, min(11, age / 5 - 1))
    prior = ((c.volume_1h or 0) - volume) / periods
    bonus = min(3.0, volume / prior) if prior > 0 else 1
    return depth >= 25_000 and age >= 10, active, volume * bonus, volume, depth


def _watch_snapshot(c: Candidate, now: float) -> bool:
    """A fresh, liquid, two-sided observation. A quiet interval is history only."""
    if not (c.source == "live" and fresh(c.observed_at, now, MAX_AGE)
            and mint_address(c.mint) and mint_address(c.pair) and c.mint not in SKIP
            and c.pair not in SKIP and c.mint != c.pair
            and c.dex_id in ("pumpswap", "raydium") and c.quote_mint in (USDC, WSOL)
            and number(c.price, 1e-20) and number(c.age_minutes, 10)
            and number(c.liquidity_usd, 25_000) and number(c.volume_5m) and c.volume_5m > 0
            and _count(c.buys_5m) is not None and _count(c.sells_5m) is not None):
        return False
    return min(c.buys_5m, c.sells_5m) > 0


def _active_total(c: Candidate) -> bool:
    """Use only after validating the snapshot."""
    return c.volume_5m >= 1000 and c.buys_5m + c.sells_5m >= 20


def _active_pool(c: Candidate, now: float) -> bool:
    return _watch_snapshot(c, now) and _active_total(c)


def _entry_hint(c: Candidate, now: float) -> bool:
    """Prioritize possible entry setups. A venue label or address cannot prove a route."""
    return (_active_pool(c, now) and number(c.change_5m, 0, 25)
            and (c.dex_id == "raydium" or canonical_pump_address(c) is True))


def _directional(c: Candidate, now: float) -> bool:
    """Current, public pool activity. These counts cannot establish wallet flow."""
    return _active_pool(c, now) and number(c.change_5m, 0, 25) and directional_counts(c)


def _flow_lead(c: Candidate, now: float) -> bool:
    """Cheap discovery evidence only. Signers, churn and USD flow still need a fresh tape."""
    return _directional(c, now) and number(c.age_minutes, 20) and measured_surge(c)


def _warming_lead(c: Candidate, now: float) -> bool:
    return (c.volume_median_5m is None and _count(c.volume_windows) is not None
            and c.volume_windows < 3 and _directional(c, now))


def _flow_tier(c: Candidate, now: float) -> int:
    """Only scheduling. The trade feed must independently identify the buyers."""
    if not _entry_hint(c, now):
        return 0
    return 3 if _flow_lead(c, now) else 2 if _directional(c, now) else 1


def _flow_size(c: Candidate) -> bool:
    """Offer more room for three $250 net buyers. Ordering only, never a vote or cutoff."""
    return number(c.volume_5m, 3_000)


def _trade_room(c: Candidate) -> bool:
    """A volume surge dominated by tiny fills is a weaker lead for a $250 buyer.

    Prefer at least $25 average turnover only as a tie breaker. The real
    wallet observations are checked separately. No new cutoff or vote.
    """
    return (number(c.volume_5m) and type(c.buys_5m) is int and type(c.sells_5m) is int
            and min(c.buys_5m, c.sells_5m) > 0 and c.buys_5m + c.sells_5m >= 20
            and c.volume_5m >= 25 * (c.buys_5m + c.sells_5m))


def _inspection_order(ranked, now, *, reviewed=None, rechecks=(), client=None):
    """Order funded reads only. The shortlist, ballots and published order stay intact."""
    tiers = [_flow_tier(c, now) for c in ranked]
    order = sorted(range(len(ranked)), key=lambda i: -tiers[i])
    if client is not None and len(order) >= 3 and tiers[order[1]] == tiers[order[2]] > 0:
        # In reduced mode only two primary reads can fit. Keep the leader
        # and every booked retry. On ties, a cold direct market needs the
        # primary feed more than a pool with a current, priced backup.
        a, b = ranked[order[1]], ranked[order[2]]
        window = gecko_window.budget(client)
        if (window is not None and window.reduced
                and a.dex_id == "pumpswap" and a.quote_mint == WSOL
                and (b.quote_mint == USDC or b.dex_id == "raydium")
                and a.mint != b.mint and a.pair != b.pair
                and all((c.mint, c.pair) not in rechecks and c.migration_verified is not False
                        and fresh(c.observed_at, now, 90) for c in (a,b))
                and entry_signal(a)[0] == entry_signal(b)[0] and has_recent_sample(client, a)):
            order[1], order[2] = order[2], order[1]
            return order
    if len(order) < 3 or tiers[order[2]] < 3:
        return order
    # A throttled burst can fit only two tape reads. Keep the leader and
    # issuer retry. Among new direct surges within the live admission age,
    # give one canonical market a chance to seek migration proof. WSOL
    # pools can use the fallback. Later inspections keep normal rotation.
    first, second, third = (ranked[i] for i in order[:3])
    reviewed = reviewed or {}
    if (first.dex_id == second.dex_id == "raydium" and third.dex_id == "pumpswap"
            and second.quote_mint == third.quote_mint == USDC and third.migration_verified is not False
            and all(c.mint not in reviewed and (c.mint, c.pair) not in rechecks
                    and fresh(c.observed_at, now, 90) for c in (second, third))
            and entry_signal(third)[0] == entry_signal(second)[0]):
        order[1], order[2] = order[2], order[1]
    return order


def _flow_summary(active, ranked, now):
    sides = sum(_flow_tier(c, now) >= 2 for c in active)
    surges = {(c.mint, c.pair) for c in active if _flow_tier(c, now) == 3}
    selected = len(surges.intersection((c.mint, c.pair) for c in ranked))
    return f"{sides} buy-side leads · {len(surges)} volume surges · {selected} selected"


def _context_ids(context: PublicContext, existing: set[str], quiet: dict[str, float],
                 now: float) -> list[str]:
    """Keep established discovery leads unless an observed idle pool can yield.

    Reuse slots freed by overlap with DEX and Gecko first. A new ranking
    cannot evict an active original lead on an unverified provider claim.
    """
    base = [m for m in context.baseline if m not in existing]
    occupied = existing.union(base)
    extra = [m for m in context.leads if m not in occupied]
    spare = max(0, 30 - len(base))
    if len(extra) > spare:
        leave = [m for m in reversed(base) if fresh(quiet.get(m), now, 300)]
        dropped = set(leave[:len(extra) - spare])
        base = [m for m in base if m not in dropped]
    return list(dict.fromkeys([*base, *extra]))[:30]


def _update_quiet(quiet: dict[str, float], context: PublicContext,
                  quotes: dict[str, Candidate], now: float) -> dict[str, float]:
    """Only actual, recent DEX inactivity can release a discovery slot for five minutes."""
    retained = {m: t for m, t in quiet.items() if m in context.baseline and fresh(t, now, 300)}
    for mint in context.baseline:
        c = quotes.get(mint)
        if not c or c.source != "live" or c.mint != mint or not fresh(c.observed_at, now, MAX_AGE):
            continue
        retained.pop(mint, None)
        if (_count(c.buys_5m) is not None and _count(c.sells_5m) is not None
                and c.buys_5m + c.sells_5m < 20
                and (number(c.volume_5m) and c.volume_5m < 1000 or
                     c.volume_5m is None and c.buys_5m + c.sells_5m == 0)):
            retained[mint] = c.observed_at
    return retained


def _cost_hint(c: Candidate) -> int:
    """Order research only. Only the wallet can verify account setup and total cost."""
    if c.quote_mint == USDC:
        return 2  # Direct pool, no second account for a SOL bridge.
    return int(number(c.liquidity_usd, 100_000))  # Can reach Size Calc's top tier.


def _rotate(pool: list[Candidate], n: int, history: dict[Key, LastReview],
            rechecks: tuple[Key, ...], now: float, seen: dict[str, int] | None = None,
            *, funded_search: bool = False, sol_price: float | None = None
            ) -> tuple[list[Candidate], int]:
    """Yield to active pools, protect one real creator retry and never empty a scan."""
    if not history or n < 1 or len(pool) <= n:
        return pool, 0
    eligible, alternatives = {}, {}
    for c in pool:
        liquid, active = _rank(c)[:2]
        if not (liquid and c.source == "live" and 0 <= now - c.observed_at <= MAX_AGE
                and c.dex_id in ("raydium", "pumpswap") and c.quote_mint in (USDC, WSOL)
                and (c.sells_5m or 0) > 0):
            continue
        key = c.mint, c.pair
        # A real surge over the prior median can occur even when an older
        # pool misses SCOUT's separate hourly heuristic. Apply penalties too.
        if active or (n >= 3 and (_flow_lead(c, now) or _warming_lead(c, now))):
            eligible[key] = c
        # Older pools can have usable flow without doubling hourly turnover.
        # A rotating slot can replace a recently vetoed lead. A discovery
        # preference never grants a vote or substitutes for a verified sale.
        elif (n >= 3 and (c.volume_5m or 0) >= 1000 and (c.buys_5m or 0) > 0
              and c.buys_5m + c.sells_5m >= 20 and c.change_5m is not None
              and 0 <= c.change_5m <= 25):
            # A mature pool with a prior rejection could otherwise fall through
            # both groups and immediately reappear when no young lead was delayed.
            if key in rechecks or (key in history and history[key].penalty(c, now)):
                eligible[key] = c
            else:
                alternatives[key] = c
    reserved = next((key for key in rechecks if key in eligible), None) if n >= 3 else None
    delayed = []
    for key, c in eligible.items():
        prior = history.get(key)
        if prior and key != reserved and (priority := prior.penalty(c, now)):
            # A new count ratio, surge or completed baseline can arrive even
            # with little change in price, depth or total volume. Only reopen
            # research. A fresh audit, trade sample and ballot are still due.
            if (n >= 3 and prior.reason == "three missing signals" and prior.flow_shortfall
                    and c.observed_at > prior.observed_at
                    and _flow_lead(c, now) and _entry_hint(c, now)):
                continue
            delayed.append((priority, prior.at, key))
    # Preserve the original selection if it is already fresh.
    if not delayed:
        return pool, 0
    delayed.sort(reverse=True)
    spare = max(0, len(eligible) - n)
    # A busy new pool with no usable entry must not consume the space that
    # was meant for a mature, current alternative after a refusal.
    active_count = len(eligible) - len(delayed)
    if funded_search and alternatives:
        blocked = {key for _, _, key in delayed}
        active_count = sum(1 for key, c in eligible.items()
                           if key not in blocked and (key == reserved or _entry_hint(c, now)))
        alternatives = {key: c for key, c in alternatives.items() if _entry_hint(c, now)}
    if (len(delayed) > spare or (funded_search and active_count < n)) and alternatives:
        # Prefer the least recently inspected pool. Favor a direct USDC
        # quote among ties, without switching any token to a thinner pool.
        seen = seen or {}
        order = sorted(alternatives, key=lambda k: (seen.get(k[0], -1),
                       -_cost_hint(alternatives[k]) if funded_search else 0,
                       alternatives[k].quote_mint != USDC, -alternatives[k].volume_5m))
        # Fill only the shortfall, including rounds with no fresh young leads.
        needed = max(0, n - active_count)
        for extra in order[:needed]:
            eligible[extra] = alternatives[extra]
    if (funded_search and n >= 3 and alternatives
            and sum(_flow_lead(c, now) for k, c in eligible.items() if k not in blocked) < n):
        # An unrelated rejection must not hide every mature, lower-cost
        # market from the regular ranking step. Keep at most one extra
        # option, without adding an inspection or touching a penalty.
        ready = [k for k, c in alternatives.items() if k not in eligible
                 and c.migration_verified is not False and _directional(c, now)
                 and _lower_cost_pump(c, sol_price)
                 and entry_signal(c)[0] == ENTRY_READY]
        if ready:
            recent = seen or {}
            key = min(ready, key=lambda k: (recent.get(k[0], -1),
                      alternatives[k].quote_mint != USDC, -alternatives[k].volume_5m))
            eligible[key] = alternatives[key]
    # Never pad a quiet round with repeated rejections. Keep at least one
    # live review for health checks and real recovery. If all are delayed,
    # recheck the least severe, oldest one first.
    dropped = {key for _, _, key in delayed[:len(eligible) - 1]}
    if not dropped:
        return pool, 0
    return [c for key, c in eligible.items() if key not in dropped], len(dropped)


def rotate_weak_lead(chosen: list[Candidate], pool: list[Candidate], history: dict[Key, LastReview],
                     reviewed: dict[str, int], rechecks: tuple[Key, ...],
                     cycle: int, now: float) -> list[Candidate]:
    """Let one fresh directional pool displace a recently repeated weak review.

    Run only in an idle funded discovery cycle. No cached evidence may become
    a ballot. Never remove a protected creator recheck, a recovered trade mix,
    an observed surge, or the last available review of a market.
    """
    if not chosen or not history or len(pool) <= len(chosen):
        return chosen
    victims = []
    for index, c in enumerate(chosen):
        key = c.mint, c.pair
        last = history.get(key)
        if (last is None or key in rechecks or not last.one_sided
                or last.venue != c.dex_id or last.quote_mint != c.quote_mint
                or c.creator and last.weak_creator != c.creator
                or not fresh(last.at, now, OFF_BAND_SECONDS)
                or c.mint not in reviewed or not 1 <= cycle - reviewed[c.mint] <= 3
                or not _active_pool(c, now) or c.observed_at < last.observed_at
                or directional_counts(c) or measured_surge(c)):
            continue
        victims.append(index)
    if not victims:
        return chosen
    held = {c.mint for c in chosen}
    options = []
    for c in pool:
        if (c.mint in held or (c.mint, c.pair) in rechecks or c.migration_verified is False
                or not _entry_hint(c, now) or not _directional(c, now)
                or cycle - reviewed.get(c.mint, -10) < 2):
            continue
        last = history.get((c.mint, c.pair))
        if last and last.penalty(c, now):
            continue
        options.append(c)
    if not options:
        return chosen
    # The most recent weak repeat yields to a fresh, plausible setup. Keep
    # the remaining order stable. Price, holder, seller and creator research
    # still start from scratch for the replacement.
    index = max(victims, key=lambda j: (reviewed[chosen[j].mint], j))
    replacement = max(options, key=lambda c: (
        _flow_lead(c, now), entry_signal(c)[0] == ENTRY_READY,
        -reviewed.get(c.mint, -1), _cost_hint(c), _rank(c)))
    return [replacement if i == index else c for i, c in enumerate(chosen)]


def rotate_warned_lead(chosen: list[Candidate], pool: list[Candidate],
                       warnings: frozenset[str], reviewed: dict[str, int],
                       history: dict[Key, LastReview], rechecks: tuple[Key, ...],
                       cycle: int, now: float, *, migration_only: bool = False,
                       sol_price: float | None = None) -> list[Candidate]:
    """Give at most one blocked repeat slot to a current lead.

    Used only for idle, funded market discovery. New pools and the first review
    every ten cycles still receive a normal turn. A warning never clears here.
    In migration mode only a canonical PumpSwap candidate can take this slot.
    The address check does not prove migration. All twelve voters run as usual.
    """
    if (type(warnings) is not frozenset or type(migration_only) is not bool
            or not (warnings or migration_only) or len(chosen) < 3
            or len(pool) <= len(chosen)):
        return chosen
    victims = [i for i, c in enumerate(chosen)
               if (c.mint in warnings or (migration_only and c.dex_id == "raydium"))
               and (c.mint, c.pair) not in rechecks
               and c.mint in reviewed and 1 <= cycle - reviewed[c.mint] < 10]
    if not victims:
        return chosen
    held = {c.mint for c in chosen}
    options = []
    for c in pool:
        key = c.mint, c.pair
        if (c.mint in held or c.mint in warnings or key in rechecks
                or (migration_only and c.dex_id != "pumpswap")
                or c.migration_verified is False or not _entry_hint(c, now)
                or cycle - reviewed.get(c.mint, -100) < 2):
            continue
        prior = history.get(key)
        if prior and prior.penalty(c, now):
            continue
        options.append(c)
    if not options:
        return chosen
    index = max(victims, key=lambda i: (reviewed[chosen[i].mint], i))
    fresh = max(options, key=lambda c: (
        _flow_lead(c, now), entry_signal(c)[0] == ENTRY_READY,
        _directional(c, now), migration_only and _lower_cost_pump(c, sol_price),
        -reviewed.get(c.mint, -1), _cost_hint(c), _rank(c)))
    return [fresh if i == index else c for i, c in enumerate(chosen)]


def fee_room(c: Candidate, sol_price: float | None) -> bool:
    """Rank a canonical SOL pair for further checks. Never estimate an executable price.

    https://pump.fun/docs/fees uses SOL per token times 1 billion. At
    29,470 SOL the published base pool fee steps down to 0.75%. The
    actual two quotes, both impact caps and the wallet cost check still
    decide. A missing conversion or a different venue gets no extra rank.
    """
    return (c.quote_mint == WSOL and c.dex_id == "pumpswap"
            and number(c.liquidity_usd, 100_000) and number(sol_price, 1e-9, 1e6)
            and number(c.price, 1e-20, 1e10) and canonical_pump_address(c) is True
            and c.price * 1_000_000_000 >= 29_470 * sol_price)


def _lower_cost_pump(c: Candidate, sol_price: float | None) -> bool:
    """A cheaper screening lead where migration evidence can be fetched too."""
    return (fee_room(c, sol_price) or
            (c.quote_mint == USDC and c.dex_id == "pumpswap"
             and canonical_pump_address(c) is True))


def _shortlist(pool: list[Candidate], limit: int, cycle: int,
               reviewed: dict[str, int], *, rechecks: tuple[tuple[str, str], ...] = (),
               funded_search: bool = False, sol_price: float | None = None) -> list[Candidate]:
    """Lead with actionable flow, protect an issuer retry and rotate other inspections."""
    n = max(0, min(limit, 6))
    if not n or not pool:
        return []
    now = time.time()
    # The hourly activity heuristic can miss a real surge on an older pool.
    # Prefer a measured same-pool surge every round when available. Maintain
    # discovery coverage when nothing qualifies, without creating any evidence.
    viable = {(c.mint, c.pair) for c in pool if _entry_hint(c, now)}

    def quality(c):
        if (c.mint, c.pair) not in viable:
            return 0
        return 3 if _flow_lead(c, now) else 2 if _directional(c, now) else 1

    def leader(c):
        tier = quality(c)
        # Within an activity tier, spend the next inspection on a setup
        # with usable momentum. A finer trade tape can supersede this hint.
        ready = tier > 0 and entry_signal(c)[0] == ENTRY_READY
        costs = _cost_hint(c) if tier and funded_search else 0
        if funded_search and ready and tier >= 2 and fee_room(c, sol_price):
            # Compare with direct markets of the same strength. Do not
            # displace a measured surge or depend on a lower estimated fee.
            costs = max(2, costs)
        # This amount never excludes a smaller legitimate surge. Price,
        # venue and fee feasibility still come first for a small wallet.
        room = funded_search and tier == 3 and _flow_size(c)
        return tier, ready, costs, room, room and _trade_room(c), _rank(c), tier > 0 and c.quote_mint == USDC

    ranked = sorted(pool, key=leader, reverse=True)
    chosen = [ranked[0]]
    # Reserve at most one existing slot for an unfinished issuer review. Match
    # the exact pool in today's eligible quotes and never import an old price.
    if n >= 3 and rechecks:
        current = {(c.mint, c.pair): c for c in ranked[1:]
                   if c.mint != chosen[0].mint and c.source == "live"
                   and fresh(c.observed_at, now, MAX_AGE)
                   and (all(_rank(c)[:2]) or (c.mint, c.pair) in viable or _flow_lead(c, now))}
        retry = next((current[key] for key in rechecks if key in current), None)
        if retry is not None:
            chosen.append(retry)
    if funded_search and n >= 3 and len(chosen) < n - 1:
        # Keep the issuer reservation and the rotating slot. Where room
        # remains, a second concrete spike outranks novelty alone.
        extra = [c for c in ranked[1:] if c not in chosen and quality(c) == 3
                 and cycle - reviewed.get(c.mint, -100) >= 2]
        if extra:
            def second(c):
                # Rotate within a group. Never use estimated cost to bypass
                # an actual quote. The final slot is still unrestricted.
                ready = entry_signal(c)[0] == ENTRY_READY
                cheaper = ready and (c.quote_mint == USDC or fee_room(c, sol_price))
                # Retain the strongest overlap. Below $3k, a full surge
                # can still fit three independent buyers. Prefer a direct
                # route or lower fee tier, then room for an upper ticket.
                return (not (cheaper and _flow_size(c)), not cheaper,
                        not (ready and number(c.liquidity_usd, 100_000)),
                        not (_flow_size(c) and _trade_room(c)),
                        reviewed.get(c.mint, -1))

            chosen.append(min(extra, key=second))
        elif cycle % 2 == 0:
            # When there is no second measured spike, periodically include
            # a fresh liquid market that might fit this small wallet. Keep
            # the leader, the creator reservation and the last rotating slot.
            affordable = [c for c in ranked[1:] if quality(c) >= 2
                          and cycle - reviewed.get(c.mint, -100) >= 2
                          and entry_signal(c)[0] == ENTRY_READY
                          and _lower_cost_pump(c, sol_price)]
            if affordable:
                chosen.append(min(affordable, key=lambda c: reviewed.get(c.mint, -1)))
    # Keep one rotating slot even when the same token leads every time.
    if len(chosen) < n - 1:
        young = [c for c in ranked[1:] if c not in chosen and _rank(c)[0] and c.age_minutes <= 1440
                 and (not viable or (c.mint, c.pair) in viable)
                 and (c.volume_5m or 0) >= 1000 and cycle - reviewed.get(c.mint, -100) >= 3]
        if young:
            chosen.append(min(young, key=lambda c: (c.age_minutes, -(c.volume_5m or 0))))
    remaining = [c for c in ranked if c not in chosen]
    # Alternate with unrestricted exploration. Recency outranks the direct
    # USDC tie-breaker so a single busy pool cannot monopolize this slot.
    if n >= 3 and cycle % 2 and len(chosen) < n:
        research = [c for c in remaining if not viable or (c.mint, c.pair) in viable]
        leads = [c for c in research if _flow_lead(c, now)]
        if not leads:
            # Research can start before the third prior window is ready.
            # The actual volume voter still requires the full comparison.
            leads = [c for c in research if _warming_lead(c, now)]
        if leads:
            lead = min(leads, key=lambda c: (reviewed.get(c.mint, -1), c.quote_mint != USDC))
            chosen.append(lead)
            remaining.remove(lead)
    # When another venue supplies a full page of new IDs, break recency
    # ties in favor of a venue not yet inspected this cycle. Preserve the
    # measured leader, the issuer reservation and the rotating research slot.
    covered = {c.dex_id for c in chosen if (c.mint, c.pair) in viable}

    def priority(c):
        if (c.mint, c.pair) in viable:
            # Rotate mature pools alongside new launches, even if the older
            # pool's hourly turnover is steady.
            return (0, reviewed.get(c.mint, -1), c.dex_id in covered,
                    -_cost_hint(c) if funded_search else 0)
        liquid, active = _rank(c)[:2]
        return 1, not liquid, not active, (c.volume_5m or 0) < 1000, reviewed.get(c.mint, -1)

    remaining.sort(key=priority)
    chosen.extend(remaining[:n - len(chosen)])
    active = {c.mint for c in pool}
    for mint in list(reviewed):
        if mint not in active:
            del reviewed[mint]
    reviewed.update({c.mint: cycle for c in chosen})
    return chosen


def _concentration(holders, vault: tuple[str, str] | None) -> tuple[float | None, float | None]:
    """Group token accounts by owner. Keep creators and any unconfirmed vaults."""
    if not isinstance(holders, list) or len(holders) < 10:
        return None, None
    amounts = defaultdict(float)
    gross, accounts = 0.0, set()
    for row in holders:
        owner = _address(_map(row).get("owner"))
        pct = _num(_map(row).get("pct"), 0, 100)
        if not owner or not pct:
            return None, None
        gross += pct
        account = _address(row.get("address"))
        if gross > 100.00001 or (account and account in accounts):
            return None, None
        if account:
            accounts.add(account)
        if vault and (_address(row.get("address")), owner) == vault:
            continue
        amounts[owner] += pct
    if len(amounts) < 10 or sum(amounts.values()) > 100.00001:
        return None, None
    ranked = sorted(amounts.values(), reverse=True)
    return min(100.0, sum(ranked[:10])), ranked[0]


def _pool(c: Candidate, markets):
    """Match the exact DEX pool. Only exclude a confirmed, fully locked LP vault."""
    matches = [m for m in _rows(markets)
               if m.get("pubkey") == c.pair and c.mint in (m.get("mintA"), m.get("mintB"))]
    if len(matches) != 1 or not c.pair:
        return None, None
    market = matches[0]
    lp = _map(market.get("lp"))
    locked = _num(lp.get("lpLockedPct"), 0, 100)
    if locked and not _num(lp.get("lpLockedUSD"), 0.01):
        return None, None
    if locked == 100 and _num(lp.get("lpUnlocked")) != 0:
        return None, None
    side = "A" if market.get("mintA") == c.mint else "B"
    account = _map(market.get(f"liquidity{side}Account"))
    address = _address(market.get(f"liquidity{side}"))
    owner = _address(account.get("owner"))
    if locked == 100 and address and owner == c.pair and account.get("mint") == c.mint:
        return locked, (address, owner)
    return locked, None


def _contract_ok(report: dict) -> bool:
    # A vendor risk screen, not a bytecode audit. Unknown programs fail closed.
    program = report.get("tokenProgram")
    if program not in (SPL, SPL_2022) or report.get("rugged") is not False:
        return False
    token = _map(report.get("token"))
    if token.get("isInitialized") is not True or not _num(token.get("supply"), 1, 2**64):
        return False
    flags = report.get("risks")
    if not isinstance(flags, list) or any(
        _map(flag).get("level") not in ("info", "warn") for flag in flags
    ):
        return False
    score = _num(report.get("score_normalised"), 0, 100)
    if score is None or score > 35:
        return False
    if program == SPL_2022:
        extensions = report.get("token_extensions")
        if not isinstance(extensions, dict) or extensions.get("nonTransferable") is not False:
            return False
        # Permit metadata only. Unrecognized active extensions require manual review.
        if any(value is not None for key, value in extensions.items()
               if key not in ("metadataPointer", "tokenMetadata", "nonTransferable")):
            return False
    return True


def _audit(c: Candidate, report: dict, at: float) -> Candidate:
    token = _map(report.get("token"))

    def disabled(key):
        # Missing is not the same as an explicit null authority.
        if key not in token:
            return None
        return token[key] is None and report.get(key) is None

    locked, vault = _pool(c, report.get("markets"))
    top10, largest = _concentration(report.get("topHolders"), vault)
    return replace(c, audit_at=at, mint_disabled=disabled("mintAuthority"),
                   freeze_disabled=disabled("freezeAuthority"), contract_safe=_contract_ok(report),
                   top10_pct=top10, largest_pct=largest, lp_locked_pct=locked,
                   creator=_address(report.get("creator")),
                   token_program=_address(report.get("tokenProgram")))


def _binance_rows(payload, *, peg: bool) -> list[list[float]]:
    """Normalize keyless Binance 5m klines to time (s), low, high, open, close, volume."""
    if not isinstance(payload, list) or len(payload) != 289:
        raise ValueError("missing klines")
    rows = []
    for r in payload:
        if (not isinstance(r, list) or len(r) != 12 or type(r[0]) is not int
                or r[0] % 300_000 or r[6] != r[0] + 299_999):
            raise ValueError("invalid kline time")
        opening, high, low, close, volume = map(_num, r[1:6])
        if (not low or not opening or not high or not close or volume is None
                or not low <= opening <= high or not low <= close <= high):
            raise ValueError("invalid kline prices")
        if peg and not PEG_MIN <= low <= high <= PEG_MAX:
            raise ValueError("USDC/USDT outside peg band")
        rows.append([r[0] // 1000, low, high, opening, close, volume])
    # The last candle may have just opened. Require real trades in the last closed one.
    if not rows[-2][5] or not _count(payload[-2][8]):
        raise ValueError("no recent trading")
    return rows


def _chart(bars, prices, kind: str) -> list[list[float]]:
    """Use the validated 24h window. Missing open or volume disables just the chart."""
    open_i, volume_i = (1, 6) if kind == "Kraken" else (3, 5)
    rows = []
    for bar, (low, high, close) in zip(bars[1:], prices[1:]):
        if not isinstance(bar, list) or len(bar) <= volume_i:
            return []
        stamp, opening, volume = _num(bar[0]), _num(bar[open_i]), _num(bar[volume_i])
        if (not stamp or stamp % 300 != 0 or not opening or not low <= opening <= high
                or volume is None):
            return []
        rows.append([stamp, opening, high, low, close, volume])
    return rows


def _trend(payload, kind: str, symbol: str, at: float, *,
           chart: list[list[float]] | None = None) -> tuple[float, float, float]:
    """24h close-to-close change and high-low range in points of prior close."""
    if kind == "Kraken":
        if payload["error"]:
            raise ValueError("market data error")
        rows = payload["result"]["XXBTZUSD" if symbol == "BTC" else "SOLUSD"]
        high_i, low_i = 2, 3
    else:
        rows = _binance_rows(payload, peg=symbol == "USDC") if kind == "Binance" else payload
        high_i, low_i = 2, 1
    bars = sorted(rows, key=lambda r: r[0])[-289:]
    if len(bars) != 289 or any(b[0] - a[0] != 300 for a, b in zip(bars, bars[1:])):
        raise ValueError("incomplete 5m candles")
    stamp = min(at, bars[-1][0] + 300)
    if not 0 <= time.time() - stamp <= 600 or bars[-1][0] > at + 10:
        raise ValueError("stale market")
    prices = [(_num(r[low_i], 0.00001), _num(r[high_i], 0.00001),
               _num(r[4], 0.00001)) for r in bars]
    if not all(low and high and close and low <= close <= high for low, high, close in prices):
        raise ValueError("invalid candles")
    if chart is not None:
        chart.extend(_chart(bars, prices, kind))
    previous = prices[0][2]
    highs, lows = max(p[1] for p in prices[1:]), min(p[0] for p in prices[1:])
    return (prices[-1][2] / previous - 1) * 100, (highs - lows) / previous * 100, stamp


@dataclass(frozen=True, slots=True)
class _WatchedPool:
    """Pool identity and scheduling hints only. Never reuse a price or a vote."""
    identity: tuple[str, str, str]
    listed_at: float
    latest_at: float
    checked_at: float
    warming_only: bool = False


# Only the full RugCheck report can need more room. Each listed pool
# contributes nested vault data. Use the same bounded decoder at every
# size. Never truncate, summarize, or accept a partial list of markets.
_DEFAULT_RESPONSE_BYTES = 2_000_000
_FULL_REPORT_BYTES = 4_000_000


def _report_mint(url: str) -> str:
    prefix, suffix = RUG + "/", "/report"
    if type(url) is str and url.startswith(prefix) and url.endswith(suffix):
        key = url[len(prefix):-len(suffix)]
        if key != "1" * 32 and mint_address(key):
            return key
    return ""


def _only_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate keys in token report")
    return result


def _nonfinite(value):
    raise ValueError("Nonfinite number in token report")


def _finite_float(value):
    x = float(value)
    return x if math.isfinite(x) else _nonfinite(value)


def _decode_report(buf: bytearray, mint: str) -> dict:
    # Bound container and item counts before allocating a Python object
    # tree. Quoted punctuation also counts against these conservative limits.
    if (not mint or len(buf) > _FULL_REPORT_BYTES or buf.count(b",") > 220_000
            or buf.count(b"[") + buf.count(b"{") > 45_000):
        raise ValueError("Token report is outside resource limits")
    report = json.loads(buf.decode("utf-8"), object_pairs_hook=_only_keys,
                        parse_constant=_nonfinite, parse_float=_finite_float)
    if type(report) is not dict or report.get("mint") != mint:
        raise ValueError("Missing or mismatched token report")
    return report


_RUG_SCOPE = ContextVar("rug_inspection", default=None)


class _RugBatch:
    """One full-report recovery at most, sharing only first-attempt status across tasks."""

    def __init__(self, chosen, order, scan_deadline):
        self.order = tuple(order)
        self.status = {}
        self.ready = asyncio.Event()
        self.spent = False
        self.closed = False
        start = asyncio.get_running_loop().time()
        now = time.time()
        self.deadline = start
        # Enrichment can still take 9s. The subsequent 14s screen is outside
        # the scan budget but consumes the same candidates' quote lifetimes.
        if chosen and all(fresh(c.observed_at, now, MAX_AGE) for c in chosen):
            remaining = MAX_AGE - (now - min(c.observed_at for c in chosen))
            self.deadline = max(start, min(start + 5, scan_deadline - 9,
                                           start + remaining - 9 - 14))

    def ordinary(self):
        return (len(self.status) == len(self.order)
                and all(s in ("OK", "ConnectTimeout") for s in self.status.values()))


class MarketFeeds:
    """Keep one client across cycles. A missing endpoint only removes its own evidence."""

    def __init__(self, transport=None):
        self.client = market_client(transport)
        self.cooldown: dict[str, float] = {}
        self._rug_active = None
        self._rug_retry_blocked = False
        self.history: dict[tuple[str, str, str, str], list[tuple[float, float]]] = {}
        self.cursor = 0
        self.reviewed: dict[str, int] = {}
        self._reviewed_identity: dict[str, tuple[str, str, str]] = {}
        self._resting_reviews: dict[str, tuple[str, str, str]] = {}
        self.prior_reviews: dict[Key, LastReview] = {}
        self.issuer_warnings: frozenset[str] = frozenset()
        self.migration_priority = False
        self.launches = LaunchQueue()
        self.direct_enabled = False
        self._direct = DirectPools()
        self.funded_search = False
        self.search_sol_price = None
        self._popular = JupiterLeads()
        self.gecko_status = "waiting"
        self.context = PublicContext()
        self._quiet_leads: dict[str, float] = {}
        self._watched: dict[str, _WatchedPool] = {}
        self._watch_poll: float | None = None
        self.scan_epoch: float | None = None
        self.resting_pools: tuple[tuple[str, str, str, str], ...] = ()
        self.telegram_leads: tuple[Candidate, ...] = ()
        # No submissions are stored here. Only the last active market stamp.
        self._direct_recent = {}
        self._trending_ids: tuple[str, ...] = ()
        self._trending_at = self._trending_until = 0.0

    async def __aenter__(self):
        await self.client.__aenter__()
        return self

    async def __aexit__(self, *args):
        try:
            await asyncio.gather(close_shrine(self.client), close_creator_reads(self.client))
        finally:
            await self.client.__aexit__(*args)

    async def _fetch(self, url: str, max_age: float = MAX_AGE, *, entry: bool = False,
                     recovery: bool = False):
        # Single request only. A full-report retry must preserve snapshot
        # provenance before reducing the response to a timestamp.
        options = {}
        if recovery:
            if entry or not _report_mint(url) or max_age != 600:
                raise ValueError("Recovery requires the original full report")
            options["headers"] = {"Cache-Control": "no-cache"}
        if entry:
            prefix = DEX + "/tokens/v1/solana/"
            if not url.startswith(prefix) or not _address(url[len(prefix):]):
                raise ValueError("Expected a single entry price request")
            options["headers"] = {"Cache-Control": "no-cache"}
        # Age and Date refer to the HTTP snapshot. DEX does not timestamp each swap.
        host = httpx.URL(url).host
        gecko = host == "api.geckoterminal.com"
        if (self.cooldown.get(host, 0) > time.monotonic()
                or (gecko and gecko_cooling_down(self.client))):
            return None, None, "cooldown"
        try:
            async with asyncio.timeout(5), self.client.stream("GET", url, **options) as response:
                if gecko and response.status_code == 429:
                    gecko_backoff(self.client, response.headers.get("retry-after", ""))
                elif response.status_code in (418, 429):
                    wait = _num(response.headers.get("retry-after"), 1) or (
                        86400 if response.status_code == 418 else 60)
                    self.cooldown[host] = max(self.cooldown.get(host, 0), time.monotonic() + wait)
                if host == "data-api.binance.vision" and response.status_code in (403, 451):
                    self.cooldown[host] = float("inf")  # do not route around access restrictions
                if response.status_code != 200:
                    return None, None, f"HTTP {response.status_code}"
                report_mint = _report_mint(url)
                cap = _FULL_REPORT_BYTES if report_mint else _DEFAULT_RESPONSE_BYTES
                buf = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    if len(buf) + len(chunk) > cap:
                        return None, None, "oversized"
                    buf.extend(chunk)
                now = time.time()
                age = _num(response.headers.get("age", 0))
                dated = response.headers.get("date")
                if entry or recovery:
                    # A missing date must not turn receipt time into a newer observation.
                    stamps = response.headers.get_list("date")
                    ages = response.headers.get_list("age")
                    if (len(stamps) != 1 or not dated or len(ages) > 1
                            or (ages and not re.fullmatch(r"[0-9]{1,16}", ages[0]))):
                        return None, None, "unverified snapshot time"
                    parsed = parsedate_to_datetime(dated)
                    if (parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0
                            or format_datetime(parsed, usegmt=True) != dated):
                        return None, None, "unverified snapshot time"
                    date = parsed.timestamp()
                    if date > now:
                        return None, None, "future snapshot"
                else:
                    date = parsedate_to_datetime(dated).timestamp() if dated else now
                if age is None or date > now + 60 or max(age, now - date) > max_age:
                    return None, None, "stale"
                if report_mint:
                    try:
                        value = _decode_report(buf, report_mint)
                    except (ValueError, OverflowError, RecursionError):
                        return None, None, "invalid report"
                else:
                    value = json.loads(buf)
                return value, min(now - age, date), "OK"
        except (TimeoutError, httpx.HTTPError, ValueError, TypeError, OverflowError,
                RecursionError, OSError) as exc:
            return None, None, type(exc).__name__

    async def _macro(self, symbol: str):
        code = "XBT" if symbol == "BTC" else "SOL"
        urls = (("Kraken", f"https://api.kraken.com/0/public/OHLC?pair={code}USD&interval=5"),
                ("Coinbase", f"https://api.exchange.coinbase.com/products/{symbol}-USD/candles?granularity=300"))
        errors = []
        for origin, url in urls:
            payload, at, status = await self._fetch(url, 600)
            if at is not None:
                try:
                    chart = []
                    trend = _trend(payload, origin, symbol, at, chart=chart)
                    return trend, origin, chart
                except (KeyError, IndexError, ValueError, TypeError, OverflowError):
                    status = "bad candles"
            errors.append(f"{origin} {status}")
        return None, " / ".join(errors), []

    async def _binance(self, symbol: str):
        pair = "USDCUSDT" if symbol == "USDC" else symbol + "USDC"
        payload, at, status = await self._fetch(f"{BINANCE}?symbol={pair}&interval=5m&limit=289", 120)
        if at is not None:
            try:
                chart = []
                trend = _trend(payload, "Binance", symbol, at, chart=chart)
                if chart and time.time() - trend[2] <= 120:
                    return trend, "Binance USDC", chart
                status = "stale klines"
            except (ValueError, TypeError, OverflowError):
                status = "invalid peg history" if symbol == "USDC" else "bad klines"
        return None, f"Binance {status}", []

    async def _macros(self):
        """Prefer USD per asset. USDC is a labelled monitoring proxy, ineligible for live execution."""
        results = await asyncio.gather(self._macro("BTC"), self._macro("SOL"))
        missing = [(i, sym) for i, sym in enumerate(("BTC", "SOL")) if results[i][0] is None]
        if not missing:
            return results

        # Share both peg checks across fallback symbols, entirely within this scan.
        peg, usd, *fallbacks = await asyncio.gather(
            self._binance("USDC"), self._fetch(USDC_USD, 120),
            *(self._binance(symbol) for _, symbol in missing))
        coin = _map(_map(usd[0]).get("usd-coin"))
        updated = _num(coin.get("last_updated_at"))
        price = _num(coin.get("usd"), PEG_MIN, PEG_MAX)
        now = time.time()
        for (i, _), (trend, source, chart) in zip(missing, fallbacks):
            if not peg[0]:
                error = peg[1]
            elif (not updated or not price or not usd[1] or not 0 <= now - updated <= 120):
                error = "USDC/USD unverified"
            elif not trend:
                error = source
            elif chart[-1][0] != peg[2][-1][0]:
                error = "USDC/USDT time mismatch"
            else:
                stamp = min(updated, usd[1], peg[0][2], trend[2])
                if 0 <= now - stamp <= 120:
                    results[i] = ((trend[0], trend[1], stamp), source, chart)
                    continue
                error = "stale peg or klines"
            results[i] = (None, f"{results[i][1]} / {error}", [])
        return results

    async def _discover(self, kind):
        # A paid boost is only a discovery source. It confers no points or votes.
        data, _, status = await self._fetch(f"{DEX}/token-{kind}/latest/v1", 600)
        unique = {}
        for row in data if isinstance(data, list) else ():
            if isinstance(row, dict) and row.get("chainId") == "solana":
                mint = _address(row.get("tokenAddress"))
                if mint and mint not in SKIP:
                    unique[mint] = None
                    if len(unique) == 30:
                        break
        return list(unique), str(len(unique)) if status == "OK" else status

    async def _gecko(self, kind):
        trending = kind == "trending_pools"
        if trending and self._trending_ids:
            age = time.time() - self._trending_at
            if 0 <= age < TRENDING_TTL and time.monotonic() < self._trending_until:
                # Only IDs survive. The DEX quote, tape and risk evidence are fetched again.
                return (dict.fromkeys(self._trending_ids, self._trending_at),
                        f"{len(self._trending_ids)} cached ({int(age)}s)")
            self._trending_ids = ()
        if window := gecko_window.budget(self.client):
            if gecko_cooling_down(self.client):
                return {}, "cooldown"
            if not window.discover(kind):
                return {}, "deferred"
        data, at, status = await self._fetch(f"{NETWORK}/{kind}", MAX_AGE)
        if at is None:
            return {}, status
        try:
            mints = leads(data, time.time(), launches=kind == "new_pools")
        except ValueError:
            return {}, "malformed"
        if trending and mints:
            self._trending_ids = tuple(mints)
            self._trending_at = at
            # Include any upstream cache age in the five-minute lifetime.
            self._trending_until = time.monotonic() + TRENDING_TTL - max(0, time.time() - at)
        return mints, str(len(mints))

    async def _quotes(self, mints, *, entry: bool = False):
        if not mints:
            return {}, "idle"
        url = f"{DEX}/tokens/v1/solana/{','.join(mints)}"
        data, at, status = await self._fetch(url, entry=True) if entry else await self._fetch(url)
        pairs = {}
        if at is not None:
            pairs = _deepest_quotes(data, mints, at)
            status = f"{len(pairs)}/{len(mints)} quotes"
        return pairs, status

    def _watch_due(self, regular: set[str], excluded: set[str], started: float) -> list[str]:
        # A page disappearing should not interrupt a promising pool's baseline.
        # Three batches rotate within five minutes at the usual scan cadence.
        now = time.time()
        retained = {m: p for m, p in self._watched.items()
                    if m not in excluded and 0 <= now - p.listed_at < WATCH_TTL
                    and p.latest_at <= now and p.checked_at <= now}
        for mint in self._watched.keys() - retained.keys():
            self.reviewed.pop(mint, None)
        self._watched = retained
        # Use the start of each scan for pacing, so varying discovery latency
        # cannot turn a 30-second schedule into a 60-second schedule.
        if self._watch_poll is not None and 0 <= started - self._watch_poll < WATCH_INTERVAL:
            return []
        waiting = [m for m, p in self._watched.items()
                   if m not in regular and started - p.checked_at >= WATCH_INTERVAL]
        waiting.sort(key=lambda m: self._watched[m].checked_at)
        due = waiting[:WATCH_BATCH]
        if due:
            self._watch_poll = started
            for mint in due:
                self._watched[mint] = replace(self._watched[mint], checked_at=started)
        return due

    def _watch_quotes(self, regular: dict[str, Candidate], extra: dict[str, Candidate],
                      excluded: set[str], started: float) -> dict[str, Candidate]:
        """Only a fresh DEX discovery can add or renew a watch. Rechecks cannot."""
        now = time.time()
        accepted = {}
        entrants = []
        for mint, c in (*regular.items(), *extra.items()):
            prior = self._watched.get(mint)
            identity = c.pair, c.dex_id, c.quote_mint
            # Never replace a newer watch or price series with an older
            # regular page. Same-pool retries can still refresh the audit.
            if (prior and mint in regular and mint not in excluded
                    and number(c.observed_at, 0, prior.latest_at)
                    and (c.observed_at < prior.latest_at or identity != prior.identity)):
                regular.pop(mint)
                continue
            if mint != c.mint or mint in excluded or not _watch_snapshot(c, now):
                if prior:
                    self.reviewed.pop(mint, None)
                self._watched.pop(mint, None)
                continue
            if prior and (identity != prior.identity or not 0 <= now - prior.listed_at < WATCH_TTL):
                self._watched.pop(mint)
                self.reviewed.pop(mint, None)
                prior = None
            if not _active_total(c):
                # Do not bias the prior median toward busy windows. A quiet
                # recheck can only record a real volume for the original pool.
                # Regular discoveries already record volume in scan().
                if prior and c.observed_at > prior.latest_at:
                    if mint in extra:
                        record_volume(self.client, c, now)
                    self._watched[mint] = replace(prior, latest_at=c.observed_at, checked_at=started)
                continue
            if mint in extra:
                # Changed deepest pool, provider echo or out-of-order result.
                # Wait for independent discovery before following another pool.
                if prior and c.observed_at > prior.latest_at:
                    # A weak watch is allowed to warm its own baseline. It
                    # needs real new DEX buy activity to enter the market list.
                    if prior.warming_only and not (
                            self.funded_search and _directional(c, now) and _entry_hint(c, now)):
                        record_volume(self.client, c, now)
                        self._watched[mint] = replace(prior, latest_at=c.observed_at)
                        continue
                    self._watched[mint] = replace(prior, latest_at=c.observed_at, warming_only=False)
                    accepted[mint] = c
                continue
            if prior and c.observed_at <= prior.latest_at:
                continue
            if _directional(c, now) and _entry_hint(c, now):
                if not prior:
                    entrants.append(c)
                    continue
                self._watched[mint] = _WatchedPool(identity, c.observed_at, c.observed_at, started)
            elif prior:
                # Retain the baseline across brief buy/sell imbalances without
                # extending its horizon on the strength of a weak snapshot.
                self._watched[mint] = replace(prior, latest_at=c.observed_at, checked_at=started)
        # Never churn out an in-progress baseline on a busy page turnover.
        slots = min(WATCH_BATCH, WATCH_CAP - len(self._watched))
        def watch_rank(c):
            if not self.funded_search:
                return _rank(c)
            return (c.quote_mint == USDC or fee_room(c, self.search_sol_price),
                    _flow_size(c), _rank(c))

        for c in sorted(entrants, key=watch_rank, reverse=True)[:slots]:
            self._watched[c.mint] = _WatchedPool(
                (c.pair, c.dex_id, c.quote_mint), c.observed_at, c.observed_at, started)
        return accepted

    def _flow_mints(self, occupied, direct, popular, held):
        """Reuse already downloaded trend rows without repricing any mint twice."""
        if not self.funded_search or held:
            return ()
        exclude = occupied.union(m for m, _ in direct.ids)
        if popular.ids and popular.current():
            exclude.update([m for m in popular.ids if m not in SKIP and m not in exclude][:30])
        return self.context.fresh_flow_ids(excluded=exclude)

    def _flow_matches(self, requested, fetched, now):
        """Only admit independently observed exact canonical PumpSwap pools."""
        ready, warming = {}, {}
        if not requested or not self.funded_search:
            return ready, warming
        current = set(self.context.fresh_flow_ids(requested=requested))
        for mint in requested:
            c = fetched.get(mint)
            if (mint not in current or not isinstance(c, Candidate) or c.mint != mint
                    or c.dex_id != "pumpswap" or not _active_pool(c, now)
                    or canonical_pump_address(c) is not True):
                continue
            (ready if _directional(c, now) else warming)[mint] = c
        return ready, warming

    def _warm_flow(self, candidates, started):
        # Reserve at least 78 of the 90 slots for the existing active markets.
        # A research-only entry cannot renew its own 25-minute lifetime.
        room = min(WATCH_CAP - len(self._watched),
                   12 - sum(w.warming_only for w in self._watched.values()))
        now = time.time()
        for mint, c in candidates.items():
            if room <= 0:
                break
            if mint in self._watched or not fresh(c.observed_at, now, MAX_AGE):
                continue
            record_volume(self.client, c, now)
            self._watched[mint] = _WatchedPool((c.pair, c.dex_id, c.quote_mint), c.observed_at,
                                               c.observed_at, started, warming_only=True)
            room -= 1

    async def _jupiter_ids(self, url, *, max_age):
        # Metadata is optional. All later requests honor a host-wide backoff.
        try:
            return await public_leads(self.client, self._fetch, url, max_age=max_age)
        finally:
            wait = self.cooldown.get("api.jup.ag", 0)
            if wait:
                shared = _COOL.setdefault(self.client, {})
                shared["api.jup.ag"] = max(shared.get("api.jup.ag", 0), wait)

    async def _market(self, held):
        # The coordinator starts its timer before local I/O. Align the
        # rotation with that timer, never the HTTP snapshot timestamps.
        current = time.time()
        epoch, self.scan_epoch = self.scan_epoch, None
        started = epoch if epoch is not None and 0 <= current - epoch <= 10 else current
        self.resting_pools = ()
        self._resting_reviews.clear()
        discovery = await asyncio.gather(
            self._discover("profiles"), self._discover("boosts"),
            self._gecko("new_pools"), self._gecko("trending_pools"), market_context(self.client),
            self._direct.discover(self._fetch, self.direct_enabled),
            self._popular.discover(self._jupiter_ids, self.funded_search and not held))
        ((profiles, pstat), (boosts, bstat), (new, nstat), (trending, tstat),
         self.context, direct, popular) = discovery
        excluded = set(held) | SKIP
        mints = list(dict.fromkeys(m for m in [*profiles, *boosts, *trending] if m not in excluded))
        mints.extend(_context_ids(self.context, excluded.union(mints), self._quiet_leads, time.time()))
        due = self.launches.due(new, excluded.union(mints), time.time())
        mints.extend(due)
        self.gecko_status = (f"{nstat} new / {tstat} trending / {len(due)} revisited"
                             f" / {len(self.launches.pending)} tracked")
        if not self.funded_search or held:
            self._watched = {m: w for m, w in self._watched.items() if not w.warming_only}
        watch = self._watch_due(set(mints), excluded, started)
        groups = [mints[i:i + 30] for i in range(0, len(mints), 30)]
        occupied = excluded.union(mints, self._watched)
        flow_ids = self._flow_mints(occupied, direct, popular, held)
        if flow_ids:
            # Fill spare places in the last regular DEX request first.
            space = 30 - len(groups[-1]) if groups else 0
            if space:
                groups[-1].extend(flow_ids[:space])
            if len(flow_ids) > space:
                groups.append(list(flow_ids[space:]))
        if watch:
            groups.append(watch)
        # Independent discovery and watched pools always keep their own quote
        # path. An optional direct listing cannot overwrite or renew them.
        # Extra USDC listings can use only spare places. Preserve the original
        # priority for the first page, Jupiter, and independent flow discovery.
        primary_direct = {mint for mint, _ in direct.ids}
        reserved = occupied.union(flow_ids, set(popular.ids) - primary_direct)
        quiet = {}
        chunks = await asyncio.gather(*(self._quotes(group) for group in groups),
                                     direct.reprice(self._quotes, reserved),
                                     popular.reprice(self._quotes, occupied.union(m for m, _ in direct.ids),
                                                     quiet=quiet))
        top_quotes, top_status = chunks.pop()
        direct_quotes, direct_status = chunks.pop()
        regular = chunks[:-1] if watch else chunks
        quotes = {m: quote for group, _ in regular for m, quote in group.items()}
        isolated = {m: quotes.pop(m) for m in flow_ids if m in quotes}
        newly_ready, warming = self._flow_matches(flow_ids, isolated, time.time())
        quotes.update(newly_ready)
        extra = chunks[-1][0] if watch else {}
        # A five-minute list alone cannot build three separate prior windows.
        # Retain only the fresh, independently priced, canonical market. A
        # watch uses fresh DEX reads and never renews the discovery timestamp.
        if top_quotes and not popular.current():
            top_quotes, top_status = {}, "expired"
        for mint, quote in top_quotes.items():
            quotes.setdefault(mint, quote)
        revisited = self._watch_quotes(quotes, extra, excluded, started)
        warming_count = len(self._watched)
        self._warm_flow(warming, started)
        warming_count = len(self._watched) - warming_count
        # An already priced pool may be temporarily below 20 trades, or
        # under $1,000. Keep the *real* quieter windows too, so later volume
        # spikes can be measured. No new feed, instant baseline or vote.
        if self.funded_search and not held and quiet and popular.current():
            before = len(self._watched)
            fresh_quiet = {m: c for m, c in quiet.items() if m not in occupied and m not in quotes
                           and _watch_snapshot(c, time.time())
                           and (c.quote_mint == USDC or fee_room(c, self.search_sol_price))}
            self._warm_flow(fresh_quiet, started)
            if len(self._watched) > before:
                top_status += f" · {len(self._watched) - before} quiet pools tracked"
        # These identifiers alone mean a pool had no lookup scheduled.
        # Failed price reads, changed listings and held pools do not qualify.
        attempted = set(mints).union(watch, top_quotes, quiet, flow_ids)
        now = time.time()
        # At a 61s cadence the second scheduled omission is already 122s old.
        # Only the scheduling tick survives that gap, never the quote or link.
        self._resting_reviews = {m: item.identity for m, item in self._watched.items()
                                 if m not in attempted and 0 <= now - item.listed_at < WATCH_TTL}
        self.resting_pools = tuple((m, *identity) for m, identity in self._resting_reviews.items()
                                   if fresh(self._watched[m].latest_at, now, MAX_AGE))
        quotes.update(revisited)
        self._quiet_leads = _update_quiet(self._quiet_leads, self.context, quotes, time.time())
        if direct_quotes and not direct.current():
            direct_status = "expired"
        else:
            for mint, quote in direct_quotes.items():
                quotes.setdefault(mint, quote)
        detail = " / ".join(status for group, status in chunks if not group)
        status = f"{pstat} profiles / {bstat} boosts / {len(quotes)} quotes"
        if watch:
            status += f" / {len(revisited)}/{len(watch)} watch quotes"
        if direct_status:
            status += f" / Raydium USDC {direct_status}"
        if top_status:
            status += f" / Jupiter 5m {top_status}"
        if flow_ids:
            status += f" / extra flow {len(newly_ready)} ready, {warming_count} watching"
        return quotes, f"{status} / {detail}" if detail else status

    async def _inspect_batch(self, chosen, order, scan_deadline, sources):
        group = _RugBatch(chosen, order, scan_deadline)
        sources.pop("RugCheck detail", None)
        # Keep _inspect(c) unchanged for direct callers. Overlapping batches
        # can collect first reports but cannot borrow another's retry slot.
        if self._rug_active is None:
            self._rug_active = group

        async def inspect(i):
            token = _RUG_SCOPE.set((self, group, i, chosen[i]))
            try:
                return await self._inspect(chosen[i])
            finally:
                _RUG_SCOPE.reset(token)

        tasks = [asyncio.create_task(inspect(i)) for i in group.order]
        try:
            results = await asyncio.gather(*tasks)
            # Count missing reports, never attempts or recovered timeouts.
            timed_out = {c.mint for i, c in zip(group.order, results, strict=True)
                         if group.status.get(i) == "ConnectTimeout" and c.audit_at is None}
            timed_out.difference_update(c.mint for c in results if c.audit_at is not None)
            if timed_out:
                suffix = "" if len(timed_out) == 1 else "s"
                sources["RugCheck detail"] = f"{len(timed_out)} connection timeout{suffix}"
            if (self._rug_active is group and not group.spent and group.ordinary()
                    and "OK" in group.status.values()):
                # A retry cannot rearm itself. Require an ordinary success
                # in a later batch before spending another recovery request.
                self._rug_retry_blocked = False
            return results
        finally:
            group.closed = True
            group.ready.set()
            try:
                unfinished = [task for task in tasks if not task.done()]
                for task in unfinished:
                    task.cancel()
                if unfinished:
                    await asyncio.gather(*unfinished, return_exceptions=True)
            finally:
                if self._rug_active is group:
                    self._rug_active = None

    async def _risk_report(self, c):
        url = f"{RUG}/{c.mint}/report"
        first = await self._fetch(url, 600)
        scope = _RUG_SCOPE.get()
        if scope is None or scope[0] is not self or scope[3] is not c:
            return first
        _, group, i, _ = scope
        data, at, status = first
        if status == "OK" and (not fresh(at, time.time(), 600) or _map(data).get("mint") != c.mint):
            first = None, None, "invalid report"
        if status != "OK" and (data is not None or at is not None):
            first = None, None, "invalid report"
        group.status[i] = first[2]
        if len(group.status) == len(group.order):
            group.ready.set()
        if first[2] != "ConnectTimeout":
            return first
        loop = asyncio.get_running_loop()
        if (self._rug_active is not group or self._rug_retry_blocked or group.closed
                or loop.time() >= group.deadline or _report_mint(url) != c.mint):
            return first
        try:
            async with asyncio.timeout_at(group.deadline):
                await group.ready.wait()
                if (group.closed or group.spent or self._rug_active is not group
                        or self._rug_retry_blocked or not group.ordinary()
                        or next(j for j in group.order if group.status[j] == "ConnectTimeout") != i
                        or self.cooldown.get(httpx.URL(url).host, 0) > time.monotonic()
                        or not fresh(c.observed_at, time.time(), MAX_AGE)
                        or loop.time() >= group.deadline):
                    return first
                # Reserve synchronously before the await, in inspection order.
                group.spent = self._rug_retry_blocked = True
                data, at, status = await self._fetch(url, 600, recovery=True)
                if status == "OK" and (not fresh(at, time.time(), 600)
                                       or _map(data).get("mint") != c.mint):
                    status = "invalid report"
                # A local deadline is not a new provider verdict. Never accept
                # late data, and never hide an actual refusal such as HTTP 429.
                if (group.closed or loop.time() >= group.deadline) and status in ("OK", "TimeoutError"):
                    return first
                group.status[i] = status
                if status == "OK":
                    return data, at, status
                return None, None, status
        except TimeoutError:
            pass
        return first

    async def _inspect(self, c):
        async with prefetch_tape(self.client, c) as pending:
            data, at, status = await self._risk_report(c)
            if status == "OK" and fresh(at, time.time(), 600) and _map(data).get("mint") == c.mint:
                c = _audit(c, data, at)
            else:
                data = None
                detail = "invalid report" if status == "OK" else status
                c = replace(c, audit_at=None, notes=c.notes + (f"RugCheck: {detail}",))
            try:
                async with asyncio.timeout(9):
                    return await enrich(self.client, c, data, c.pair, pending)
            except Exception as exc:  # optional feeds can't erase quotes or veto evidence
                return replace(c, notes=c.notes + (f"Auxiliary: {type(exc).__name__}",))

    async def reprice(self, held: list[str], *, entry: bool = False) -> Batch:
        """Refresh held prices or request a revalidated single buy-side reference."""
        if entry and (len(held) != 1 or not _address(held[0])):
            raise ValueError("Expected a single entry reference")
        tokens = list(dict.fromkeys(m for m in held if _address(m)))[:3]
        quotes, status = await self._quotes(tokens, entry=True) if entry else await self._quotes(tokens)
        quotes = {m: c for m, c in quotes.items() if c.liquidity_usd}
        return Batch(marks={m: c.price for m, c in quotes.items()},
                     source="live", quote_times={m: c.observed_at for m, c in quotes.items()},
                     depths={m: c.liquidity_usd for m, c in quotes.items()},
                     pairs={m: c.pair for m, c in quotes.items()},
                     marks_at=min((c.observed_at for c in quotes.values()), default=None),
                     sources={"Held": status})

    async def scan(self, held: list[str], limit: int = 3) -> Batch:
        scan_deadline = asyncio.get_running_loop().time() + 35
        # Held positions have an independent quote request, even if profile discovery fails.
        held = list(dict.fromkeys(m for m in held if _address(m)))[:30]
        (quotes, status), (positions, pstatus), macros = await asyncio.gather(
            self._market(held), self._quotes(held), self._macros())
        (btc, bsrc, bchart), (sol, ssrc, schart) = macros
        batch = Batch(source="live", sources={
            "DexScreener": status, "GeckoTerminal": self.gecko_status, "Held": pstatus,
            "Binance Web3": self.context.status,
            "BTC": bsrc, "SOL": ssrc,
        })
        macro = {}
        if btc and sol:
            macro = dict(btc_change_pct=btc[0], sol_change_pct=sol[0],
                         volatility_pct=max(btc[1], sol[1]), macro_at=min(btc[2], sol[2]))
        # Warm every exact pool before ranking, even when no inspection is due.
        # A new HTTP snapshot advances history, a repeated timestamp does not.
        now = time.time()
        pool = []
        # A rotating batch can omit a watched pool for two scans. Retain
        # only its exact price series inside the usual 100s gap limit. A
        # missing scan adds no bar and never makes an old price actionable.
        history = {key: points for key, points in self.history.items()
                   if key[0] not in quotes and key[0] in self._watched
                   and key[1:] == self._watched[key[0]].identity and points
                   and 0 <= now - points[-1][0] <= 100}
        for c in quotes.values():
            if c.source != "live" or not fresh(c.observed_at, now, MAX_AGE):
                continue
            key = c.mint, c.pair, c.dex_id, c.quote_mint
            series = self.history.get(key, [])
            if series and not 0 <= c.observed_at - series[-1][0] <= 100:
                series = []
            if not series or c.observed_at - series[-1][0] >= 20:
                series.append((c.observed_at, c.price))
            history[key] = [point for point in series[-30:] if point[0] >= c.observed_at - 900]
            pool.append(replace(c, closes=tuple(p for _, p in history[key]),
                                **record_volume(self.client, c, now)))
        self.history = history
        batch.research_quotes = tuple(pool) + tuple(positions.values())
        offset = self.cursor % max(len(pool), 1)
        self.cursor += 1
        ordered = pool[offset:] + pool[:offset]
        usable = [c for c in ordered if c.dex_id in ("raydium", "pumpswap")
                  and c.quote_mint in (USDC, WSOL)]
        # Reprice everything for display. Spend scarce audit and trade-history
        # calls on potentially executable venues first. An identifier alone
        # cannot prove pool identity or replace the signer's on-chain checks.
        full = usable if len(usable) >= limit else ordered
        # These are public discovery leads only. Never feed a group-supplied
        # mint into token discovery or ranking. A vote rechecks the live listing.
        # The voter independently checks the same public link on the actual
        # ballot. A missing link never creates a public group. Direct opt-ins
        # can reference only a live market from this scanner, not a user tip.
        from data.tg_guest import direct_mode
        linked, other, cooling = [], [], []
        direct_on = direct_mode()
        previous_active, self._direct_recent = self._direct_recent, {}
        for c in full:
            listing = self.context.apply(c)
            if listing.tg_link:
                linked.append(listing)
            elif direct_on:
                key = (c.mint, c.pair, c.dex_id, c.quote_mint)
                if _active_pool(c, now):
                    other.append(c)
                    self._direct_recent[key] = c.observed_at
                elif (_watch_snapshot(c, now) and key in previous_active
                      and previous_active[key] <= c.observed_at
                      and fresh(previous_active[key], now, 600)):
                    # An existing market can go quiet mid-window and then
                    # recover. Its current two-sided quote must still exist.
                    # A quiet observation cannot renew the active timestamp.
                    cooling.append(c)
                    self._direct_recent[key] = previous_active[key]
        self.telegram_leads = tuple((linked + other + cooling)[:128])
        retries = creator_rechecks(self.client, foreground=True)
        funded_search = self.funded_search and not held
        if funded_search and limit >= 3:
            from data.x_window import take_revisit
            # Preserve the leader, existing creator retries and rotating slot.
            # The suggestion is consumed once, even on an empty or stale scan.
            retries += take_revisit(self.client, (c for c in full if _entry_hint(c, now)
                                                and entry_signal(c)[0] == ENTRY_READY), now)
            retries += origin_rechecks(self.client)
        # A deferred inspection or scheduled gap preserves only the exact
        # pool's recency. Removal, failed lookups and identity changes reset it.
        present = self._resting_reviews | {c.mint: (c.pair, c.dex_id, c.quote_mint) for c in full}
        for mint in list(self.reviewed):
            if mint not in present or present[mint] != self._reviewed_identity.get(mint, present[mint]):
                del self.reviewed[mint]
        remaining, rotated = _rotate(full, min(limit, 6), self.prior_reviews, retries,
                                     time.time(), self.reviewed, funded_search=funded_search,
                                     sol_price=self.search_sol_price if funded_search else None)
        saved = self.reviewed.copy()
        ranked = _shortlist(remaining, limit, self.cursor, self.reviewed, rechecks=retries,
                            funded_search=funded_search,
                            sol_price=self.search_sol_price if funded_search else None)
        replacement = ""
        if funded_search and limit >= 3:
            balanced = rotate_weak_lead(ranked, full, self.prior_reviews, saved, retries,
                                        self.cursor, time.time())
            if balanced is ranked:
                balanced = rotate_warned_lead(ranked, remaining, self.issuer_warnings,
                                               saved, self.prior_reviews, retries,
                                               self.cursor, time.time(),
                                               migration_only=self.migration_priority,
                                               sol_price=self.search_sol_price)
                if balanced is not ranked:
                    prior = next(old for old, new in zip(ranked, balanced, strict=True)
                                 if old.mint != new.mint)
                    replacement = ("one issuer warning rotated" if prior.mint in self.issuer_warnings
                                   else "one repeat outside migration coverage rotated")
            if balanced is not ranked:
                for old, new in zip(ranked, balanced, strict=True):
                    if new.mint != old.mint:
                        self.reviewed.pop(old.mint, None)
                        self.reviewed[new.mint] = self.cursor
                        rotated += 1
                ranked = balanced
        for mint, tick in saved.items():
            self.reviewed.setdefault(mint, tick)
        self._reviewed_identity = {m: present[m] for m in self.reviewed}
        batch.sources["Repeat checks"] = f"{rotated} recent rejections deprioritized"
        if replacement:
            batch.sources["Repeat checks"] += " · " + replacement
        # Report the discovery funnel separately from verified routes and votes.
        active = [c for c in usable if _active_pool(c, now)]
        batch.sources["Flow search"] = _flow_summary(active, ranked, now)
        direct_count = sum(c.quote_mint == USDC for c in active)
        batch.sources["Pool search"] = (f"{len(active)} active · {direct_count} direct USDC"
                                        f" · {rotated} repeats deferred")
        claim_rechecks(self.client, ranked)
        watch_pools(self.client, ranked)
        batch.sources["Route coverage"] = f"{len(usable)}/{len(ordered)} compatible pool labels"
        # Begin inspection with the original quote. Revalidate the same-pool
        # baseline in enrich(), without copying ranking hints into a ballot.
        chosen = [replace(quotes[c.mint], closes=c.closes, **macro) for c in ranked]
        order = (_inspection_order(ranked, time.time(), reviewed=saved, rechecks=retries,
                                   client=self.client)
                 if funded_search else list(range(len(chosen))))
        results = await self._inspect_batch(chosen, order, scan_deadline, batch.sources)
        inspected = list(chosen)
        for index, result in zip(order, results, strict=True):
            inspected[index] = result
        if queued := continue_history(self.client, pool, chosen):
            batch.sources["Repeat checks"] += f" · {queued} longer creator checks queued"
        batch.sources["Shrine"] = shrine_status(self.client)
        now = time.time()
        # Display data is collected from these same snapshots, independently of entry eligibility.
        for symbol, trend, chart in (("BTC", btc, bchart), ("SOL", sol, schart)):
            if trend and chart and 0 <= now - trend[2] <= 600:
                batch.charts[symbol] = chart
        ticker_pool = (c for c in [*pool, *positions.values()] if 0 <= now - c.observed_at <= MAX_AGE)
        ticker_rank = sorted(ticker_pool, key=lambda c: (c.liquidity_usd or 0, c.volume_5m or 0),
                             reverse=True)
        fields = ("mint", "symbol", "price", "change_5m", "change_1h", "liquidity_usd", "volume_5m")
        batch.ticker = [{name: getattr(c, name) for name in fields} for c in ticker_rank[:15]]
        batch.candidates = [self.context.apply(c) for c in inspected if 0 <= now - c.observed_at <= MAX_AGE]
        if len(batch.candidates) < len(chosen):
            batch.sources["DexScreener"] += " / expired quotes dropped"
        ready = [c for c in batch.candidates if c.audit_at is not None]
        batch.sources["RugCheck"] = f"{len(ready)}/{len(chosen)} reports"
        cs = batch.candidates
        batch.sources["Auxiliary"] = (
            f"{sum(c.wash_pct is not None for c in cs)} tape / "
            f"{sum(c.dev_rugs is not None and c.dev_dumps is not None for c in cs)} dev / "
            f"{sum(c.social_mentions is not None for c in cs)} social")
        marks = [c for c in positions.values()
                 if c.liquidity_usd and 0 <= now - c.observed_at <= MAX_AGE] + cs
        batch.marks = {c.mint: c.price for c in marks}
        batch.pairs = {c.mint: c.pair for c in marks}
        batch.depths = {c.mint: c.liquidity_usd for c in marks if c.liquidity_usd}
        batch.quote_times = {c.mint: c.observed_at for c in marks}
        batch.marks_at = min((c.observed_at for c in marks), default=None)
        return batch
