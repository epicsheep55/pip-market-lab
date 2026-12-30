"""Compare actual rolling DEX volumes, never a fraction of an hourly total."""
from __future__ import annotations

from collections import OrderedDict, deque
from decimal import Decimal, localcontext
from math import inf, nextafter
from statistics import median

from core.models import MAX_AGE, Candidate

WINDOW = 300
MIN_WINDOWS = 3
HORIZON = 3600
MAX_POOLS = 1024
MAX_SAMPLES = 240


def _valid(value: object, low: float, high: float) -> bool:
    # Range checks also reject NaN and infinities without converting huge ints.
    return type(value) in (int, float) and low <= value <= high


def unavailable(reason: str, windows: int | None = None) -> dict:
    return dict(volume_median_5m=None, volume_windows=windows, volume_status=reason)


class VolumeWindows:
    """Bounded history for one market client. Timestamps refer to HTTP snapshots.

    Choose observations from newest to oldest using timestamps only. For each
    rolling five-minute total, skip every observation overlapping that interval.
    Missing intervals stay absent. Nothing is interpolated, including zeroes.
    """

    def __init__(self):
        self._pools: OrderedDict[tuple[str, str], deque[tuple[float, float | None]]] = OrderedDict()

    def observe(self, c: Candidate, now: float) -> dict:
        at = c.observed_at
        if c.source != "live" or not c.pair or not c.mint:
            return unavailable("No live pool quote")
        if not _valid(at, now - MAX_AGE, now):
            return unavailable("Stale or invalid pool quote")
        if not _valid(c.age_minutes, WINDOW / 60, 1e8):
            return unavailable("Pool age does not establish a full 5m window")
        if not _valid(c.volume_5m, 0, 1e16):
            return unavailable("Missing or invalid 5m volume")
        key = c.mint, c.pair
        if key not in self._pools:
            if len(self._pools) >= MAX_POOLS:
                self._pools.popitem(last=False)
            self._pools[key] = deque(maxlen=MAX_SAMPLES)
        points = self._pools[key]
        self._pools.move_to_end(key)
        if points and at < points[-1][0]:
            return unavailable("Out-of-order pool quote")
        if points and at == points[-1][0]:
            if points[-1][1] != c.volume_5m:
                # Two contradictory totals for the same instant invalidate both.
                points[-1] = (at, None)
                return unavailable("Conflicting 5m volume")
        else:
            points.append((at, c.volume_5m))
        # The earliest baseline interval must lie fully inside the last hour
        # and after this pool was created. Its end must precede the current one.
        start = at - min(HORIZON, c.age_minutes * 60)
        while points and points[0][0] < start + WINDOW:
            points.popleft()
        cutoff = at - WINDOW
        prior = []
        for end, volume in reversed(points):
            if end <= cutoff and volume is not None:
                prior.append(volume)
                cutoff = end - WINDOW
        count = len(prior)
        if count < MIN_WINDOWS:
            return unavailable(f"Collecting prior 5m windows ({count}/{MIN_WINDOWS})", count)
        # Even sample counts average the middle two observations. Adding
        # floats first can shift an exact 1.5x comparison across its boundary.
        with localcontext(prec=50):
            exact = median([Decimal(str(total)) for total in prior])
            baseline = float(exact)
            # The serialized median is a float. Do not let an odd half-unit
            # round down and manufacture an exact-threshold approval.
            if Decimal(str(baseline)) < exact:
                baseline = nextafter(baseline, inf)
        if baseline <= 0:
            return unavailable("Prior 5m median is zero", count)
        return dict(volume_median_5m=baseline, volume_windows=count,
                    volume_status=f"Median of {count} separate 5m windows on this pool")
