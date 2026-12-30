"""Bound anonymous GeckoTerminal reads in the continuous scanner.

All requests share one monotonic window, including failed HTTP calls.
https://api.geckoterminal.com/docs/index.html
"""
from __future__ import annotations

import asyncio
from collections import deque
import time
from weakref import WeakKeyDictionary

WINDOW = 60.05
CALLS = 7
GAP = .35
WAIT = 2.
RESERVE_HORIZON = 50.
# Keep the reduced budget for this client after a rate-limit response.
# A rolling burst is shorter than the 30s scan so small timing shifts
# cannot put two successive scans in the same fixed bucket.
REDUCED_CALLS = 4
REDUCED_DISCOVERY = 180.
BURST_WINDOW = 20.
LIMITED = "local request limit"
COOLING = "HTTP 429 cooldown"


class GeckoWindow:
    """No reusable responses, no pending retries and no background jobs."""

    def __init__(self):
        self._starts = deque()
        self._lock = asyncio.Lock()
        self._queued = 0
        self._discovery_at = self._trending_at = float("-inf")
        self._reduced = False
        self._listing_waiting = float("-inf")

    def throttled(self):
        """Do not reset outstanding starts, deadlines or cooldowns."""
        self._reduced = True

    @property
    def reduced(self) -> bool:
        """A selection hint only. Requests still require trade() admission."""
        return self._reduced

    def _prune(self, now):
        while self._starts and now - self._starts[0] >= WINDOW:
            self._starts.popleft()

    def discover(self, kind):
        """One optional listing. Avoid taking the last slots after a burst."""
        now = time.monotonic()
        self._prune(now)
        # The previous scan's DEX reads can shift trade requests several
        # seconds relative to discovery. Protect recent bursts, but allow a
        # discovery slot even when older calls have yet to expire. Both
        # request types always enforce the complete rolling window.
        interval = REDUCED_DISCOVERY if self._reduced else WINDOW
        if (self._lock.locked() or now - self._discovery_at < interval
                or (self._starts and now - self._starts[-1] < GAP)):
            return False
        trending = now - self._trending_at >= 300
        if kind != ("trending_pools" if trending else "new_pools"):
            return False
        if self._reduced:
            # Leave one slot for the first trade, including a slot that
            # will free up within its bounded wait. When discovery is due
            # but full, relinquish at most the second read on this scan.
            if (len(self._starts) >= REDUCED_CALLS
                    or (len(self._starts) == REDUCED_CALLS - 1
                        and now - self._starts[0] < WINDOW - WAIT + GAP)
                    or (self._starts and now - self._starts[-1] < BURST_WINDOW)):
                self._listing_waiting = now
                return False
        elif (len(self._starts) >= CALLS
              or sum(now - t < RESERVE_HORIZON for t in self._starts) + 1 + 3 > CALLS):
            return False
        self._listing_waiting = float("-inf")
        self._discovery_at = now
        if trending:
            self._trending_at = now
        self._starts.append(now)
        return True

    def _burst_full(self, now, waiting=0):
        if not self._reduced:
            return False
        burst = 1 if now - self._listing_waiting < BURST_WINDOW else 2
        return waiting + sum(now - t < BURST_WINDOW for t in self._starts) >= burst

    async def trade(self, cooling):
        """Do not queue a third read behind a wait for the first two."""
        now = time.monotonic()
        if self._burst_full(now, self._queued):
            return COOLING if cooling() else LIMITED
        self._queued += 1
        try:
            return await self._reserve(cooling, now + WAIT)
        finally:
            self._queued -= 1

    async def _reserve(self, cooling, until):
        """Give a returning slot a moment to free up. Never bypass Retry-After."""
        async with self._lock:
            while True:
                if cooling():
                    return COOLING
                now = time.monotonic()
                self._prune(now)
                limit = REDUCED_CALLS if self._reduced else CALLS
                if self._burst_full(now):
                    return LIMITED
                earliest = self._starts[-1] + GAP if self._starts else now
                if len(self._starts) >= limit:
                    # A short Retry-After may leave more than four original
                    # starts on the clock. All of them still count.
                    earliest = max(earliest, self._starts[-limit] + WINDOW)
                if max(earliest, now) > until:
                    return LIMITED
                if earliest <= now and len(self._starts) < limit:
                    self._starts.append(now)
                    return ""
                # Round the sleep up to avoid a loop at a floating point boundary.
                await asyncio.sleep(max(.001, earliest - now))


_clients = WeakKeyDictionary()


def enable(client):
    if client not in _clients:
        _clients[client] = GeckoWindow()


def budget(client) -> GeckoWindow | None:
    return _clients.get(client)
