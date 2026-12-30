"""Bounded, read-only Raydium USDC discovery. No market or risk values are reused."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import time

from agents.common import fresh, number
from core.models import Candidate, MAX_AGE
from data.discovery import SKIP
from data.market_checks import mint_address
from live.routes import DEX_PROGRAM
from live.tokens import TOKEN_PROGRAM, USDC

URL = ("https://api-v3.raydium.io/pools/info/mint"
       f"?mint1={USDC}&poolType=all&poolSortField=volume24h&sortType=desc&pageSize=120&page=1")
_PROGRAMS = tuple(DEX_PROGRAM[name] for name in ("Raydium", "Raydium CLMM", "Raydium CP"))
_TTL = 300
_TIMEOUT = 2.0
_LIMIT = 30


def _asset(row) -> str:
    # The supported Jupiter Raydium routes use the original SPL program.
    if (not isinstance(row, dict) or type(row.get("chainId")) is not int
            or row["chainId"] != 101 or row.get("programId") != TOKEN_PROGRAM):
        return ""
    mint = row.get("address")
    return mint if mint_address(mint) else ""


Pools = tuple[tuple[str, str], ...]


def pool_groups(payload, *, reserve=False) -> tuple[Pools, Pools]:
    """Keep the first 60 rows in front. Fill spare places from the next 60.

    The second group can never claim a Jupiter or flow-discovery slot. We
    reject the same pool ID used for two valid mints across the entire page.
    """
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise ValueError("Invalid discovery response")
    body = payload.get("data")
    rows = body.get("data") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Invalid discovery list")
    candidates = []
    owners = {}
    for offset, row in enumerate(rows[:120]):
        if not isinstance(row, dict) or row.get("programId") not in _PROGRAMS:
            continue
        pair, depth, day = row.get("id"), row.get("tvl"), row.get("day")
        if (not mint_address(pair) or pair in SKIP or not number(depth, 25_000, 1e16)
                or not isinstance(day, dict) or not number(day.get("volume"), 1e-12, 1e16)):
            continue
        a, b = _asset(row.get("mintA")), _asset(row.get("mintB"))
        if not a or not b or USDC not in (a, b) or len({a, b, pair}) != 3:
            continue
        mint = b if a == USDC else a
        if mint in SKIP:
            continue
        if owners.setdefault(pair, mint) != mint:
            owners[pair] = None
        candidates.append((offset < 60, depth, day["volume"], mint, pair))
    chosen = {}
    for primary, _, activity, mint, pair in sorted(candidates, reverse=True):
        if owners[pair] == mint:
            chosen.setdefault(mint, (primary, activity, pair))
    ordered = sorted(chosen, key=lambda mint: chosen[mint][:2], reverse=True)
    # The first 30 keep their original priority. Hold overflow IDs for
    # holes caused by duplicate discovery, never for new network batches.
    leading = tuple((m, chosen[m][2]) for m in ordered[:_LIMIT] if chosen[m][0])
    tail = ordered[len(leading):None if reserve else _LIMIT]
    extra = tuple((m, chosen[m][2]) for m in tail)
    return leading, extra


def direct_ids(payload) -> Pools:
    """Pool identifiers in first-page priority and daily volume order."""
    leading, extra = pool_groups(payload)
    return leading + extra


@dataclass(frozen=True, slots=True)
class Listing:
    ids: tuple[tuple[str, str], ...] = ()
    at: float = 0
    until: float = 0
    status: str = ""
    extra: Pools = ()

    def current(self) -> bool:
        return 0 <= time.time() - self.at < _TTL and time.monotonic() < self.until

    async def reprice(self, quotes, excluded: set[str]) -> tuple[dict[str, Candidate], str]:
        if not self.ids and not self.extra:
            return {}, self.status
        if not self.current():
            return {}, "expired"
        requested = {}
        for mint, pair in self.ids + self.extra:
            if mint not in excluded and mint not in SKIP:
                requested.setdefault(mint, pair)
                if len(requested) == _LIMIT:
                    break
        if not requested:
            return {}, "already covered"
        try:
            async with asyncio.timeout(_TIMEOUT):
                current, _ = await quotes(list(requested))
            if not self.current():
                return {}, "expired"
            now = time.time()
            # Reuse only the independent DEX response. Never inject a provider
            # price, depth, token program, migration flag, social link or audit.
            result = {}
            for mint, pool in requested.items():
                c = current.get(mint)
                if (isinstance(c, Candidate) and c.source == "live" and c.mint == mint
                        and c.pair == pool and c.dex_id == "raydium" and c.quote_mint == USDC
                        and fresh(c.observed_at, now, MAX_AGE) and number(c.price, 1e-20)
                        and number(c.liquidity_usd, 25_000)):
                    result[mint] = c
            return result, f"{len(result)}/{len(requested)} matched"
        except TimeoutError:
            return {}, "quote timeout"
        except Exception:
            return {}, "quotes unavailable"


class DirectPools:
    """At most one fixed public GET per five minutes, including after failures."""

    def __init__(self):
        self._next = 0.0
        self._listing = Listing()

    async def discover(self, fetch, enabled: bool) -> Listing:
        if enabled is not True:
            return Listing()
        tick = time.monotonic()
        if tick < self._next:
            if (self._listing.ids or self._listing.extra) and not self._listing.current():
                self._listing = Listing(status="expired")
            return self._listing
        self._next = tick + _TTL
        self._listing = Listing(status="unavailable")
        try:
            async with asyncio.timeout(_TIMEOUT):
                payload, at, _ = await fetch(URL, max_age=_TTL)
            now = time.time()
            if not fresh(at, now, _TTL) or now - at >= _TTL:
                return self._listing
            ids, extra = pool_groups(payload, reserve=True)
            expires = time.monotonic() + _TTL - (now - at)
            self._listing = Listing(ids, at, expires, f"{len(ids) + len(extra)} pools", extra)
        except TimeoutError:
            self._listing = Listing(status="timeout")
        except Exception:
            # This optional listing must never replace or interrupt normal
            # discovery. Do not echo provider errors, URLs or response bodies.
            pass
        return self._listing
