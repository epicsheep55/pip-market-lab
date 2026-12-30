"""Public Jupiter top-traded discovery. Only identifiers survive the listing.

https://developers.jup.ag/docs/tokens
https://developers.jup.ag/docs/portal/rate-limits
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import time

from agents.common import fresh, number
from core.models import Candidate, MAX_AGE
from data.discovery import SKIP
from data.market_checks import mint_address
from data.migration import canonical_pump_address
from live.tokens import PROGRAMS, USDC, WSOL

URL = "https://api.jup.ag/tokens/v2/toptraded/5m?limit=100"
_TTL = 300
_BATCH = 30


def _both_sides(buys, sells) -> bool:
    return (type(buys) is int and type(sells) is int and 0 < buys <= 10**9
            and 0 < sells <= 10**9 and buys + sells >= 20)


def _rank(row, now):
    """Heuristics to choose IDs for DEX discovery. No age preference or clearance."""
    stats = row.get("stats5m")
    depth = row.get("liquidity")
    if (row.get("launchpad") != "pump.fun" or row.get("tokenProgram") not in PROGRAMS
            or not number(depth, 25_000, 1e16) or not isinstance(stats, dict)):
        return None
    if "updatedAt" in row:
        try:
            stamp = datetime.fromisoformat(row["updatedAt"])
            if stamp.tzinfo is None or not fresh(stamp.timestamp(), now, _TTL):
                return None
        except (ValueError, TypeError, OverflowError, OSError):
            return None
    buys, sells = stats.get("numBuys"), stats.get("numSells")
    usd_in, usd_out = stats.get("buyVolume"), stats.get("sellVolume")
    if (not _both_sides(buys, sells) or not number(usd_in, 1e-12, 1e16)
            or not number(usd_out, 1e-12, 1e16) or usd_in + usd_out < 1000):
        return None
    # Compare count, dollars and breadth separately. A large number of
    # tiny buys can otherwise hide a sell-heavy market. Unknown breadth
    # keeps the old discovery path but earns no preference. Never copy
    # listing totals onto the DEX candidate or into the wallet sample.
    traders = stats.get("numTraders")
    n, gross = buys + sells, usd_in + usd_out
    directional = 52 * n <= 100 * buys <= 85 * n
    broad = type(traders) is int and 10 <= traders <= n
    dollars = 52 * gross <= 100 * usd_in <= 90 * gross
    overlap = directional and broad and dollars and usd_in >= 750
    return (number(stats.get("priceChange"), 0, 25), directional,
            depth >= 100_000, overlap, overlap and usd_in - usd_out >= 750,
            min(usd_in, usd_out), depth)


def lead_ids(payload, now: float) -> tuple[str, ...]:
    if not isinstance(payload, list) or len(payload) > 100:
        raise ValueError("Invalid Jupiter listing")
    seen, ranked = set(), {}
    for row in payload:
        mint = row.get("id") if isinstance(row, dict) else None
        if not mint_address(mint) or mint in SKIP:
            continue
        if mint in seen:
            ranked.pop(mint, None)
            continue
        seen.add(mint)
        score = _rank(row, now)
        if score is not None:
            ranked[mint] = score
    # Filter overlap with other sources before spending the 30-ID batch.
    return tuple(sorted(ranked, key=ranked.get, reverse=True))


def _market(c, mint, now):
    """Allow a quiet pool to build a baseline only with a fresh, real DEX observation."""
    return (isinstance(c, Candidate) and c.source == "live" and c.mint == mint
            and c.dex_id == "pumpswap" and c.quote_mint in (WSOL, USDC)
            and fresh(c.observed_at, now, MAX_AGE) and number(c.price, 1e-20)
            and number(c.liquidity_usd, 25_000) and number(c.age_minutes, 10)
            and number(c.volume_5m, 1e-12)
            and all(type(n) is int and 0 < n <= 10**9 for n in (c.buys_5m, c.sells_5m))
            and canonical_pump_address(c) is True)


def _usable(c, mint, now):
    return (_market(c, mint, now) and c.volume_5m >= 1000
            and _both_sides(c.buys_5m, c.sells_5m))


@dataclass(frozen=True, slots=True)
class Listing:
    ids: tuple[str, ...] = ()
    at: float = 0
    until: float = 0
    status: str = ""

    def current(self) -> bool:
        return 0 <= time.time() - self.at < _TTL and time.monotonic() < self.until

    async def reprice(self, quotes, excluded: set[str], *,
                      quiet: dict[str, Candidate] | None = None) -> tuple[dict[str, Candidate], str]:
        if not self.ids:
            return {}, self.status
        if not self.current():
            return {}, "expired"
        requested = [m for m in self.ids if m not in excluded and m not in SKIP][:_BATCH]
        if not requested:
            return {}, "already covered"
        try:
            async with asyncio.timeout(2.0):
                current, _ = await quotes(requested)
            if not self.current():
                return {}, "expired"
            now = time.time()
            # quotes() picks the deepest DEX pair per mint. Never fall back to
            # a thinner pair, manufacture migration proof or copy any listing fields.
            matches = {m: c for m in requested if _usable(c := current.get(m), m, now)}
            if quiet is not None:
                quiet.update({m: c for m in requested if m not in matches
                              and _market(c := current.get(m), m, now)})
            return matches, f"{len(matches)}/{len(requested)} matched"
        except TimeoutError:
            return {}, "quote timeout"
        except Exception:
            return {}, "quotes unavailable"


class JupiterLeads:
    """Use the scanner's shared paced reader at most once in five minutes."""

    def __init__(self):
        self._next = 0.
        self._listing = Listing()

    async def discover(self, fetch, enabled: bool) -> Listing:
        if enabled is not True:
            self._listing = Listing()
            return self._listing
        tick = time.monotonic()
        if tick < self._next:
            if self._listing.ids and not self._listing.current():
                self._listing = Listing(status="expired")
            return self._listing
        # Claim the single slot before yielding. Cancellation, errors and
        # toggling the feed off cannot produce another request in this window.
        self._next = tick + _TTL
        pending = self._listing = Listing(status="unavailable")
        try:
            async with asyncio.timeout(2.5):
                payload, at, _ = await fetch(URL, max_age=_TTL)
            now = time.time()
            if self._listing is pending and fresh(at, now, _TTL) and now - at < _TTL:
                ids = lead_ids(payload, now)
                until = time.monotonic() + _TTL - (now - at)
                self._listing = Listing(ids, at, until, f"{len(ids)} leads")
        except TimeoutError:
            if self._listing is pending:
                self._listing = Listing(status="timeout")
        except Exception:
            # Network error details may contain unrelated request metadata.
            pass
        return self._listing
