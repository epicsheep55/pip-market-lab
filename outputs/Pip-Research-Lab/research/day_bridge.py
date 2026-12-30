"""Closed-bar study with a standard-library sampler and an optional index callback."""
from collections import Counter
from decimal import Decimal as D
from math import isfinite
from random import Random
from statistics import median
from typing import Callable

from .schema import finite
from .units import entry_test

STEP = 300
HORIZON = 3
MIN_HOURS = 20
PATHS = 10_000
SEED = 19


def index_plan(*, stop=85, target=120):
    if not (finite(stop) and finite(target) and 0 < stop < 100 < target):
        raise ValueError("The indexed start must be strictly between the boundaries")
    return dict(entry=100, stop=stop, target=target, reward_risk=(target - 100) / (100 - stop))


def validate_bars(rows, interval):
    """Index one positive-volume bar per exact UTC slot. Never fill a gap."""
    if type(interval) is not int or interval not in (60, STEP):
        raise ValueError("Unexpected bar interval")
    bars = {}
    for row in rows:
        if type(row) not in (list, tuple) or len(row) != 6 or not all(map(finite, row)):
            raise ValueError("Malformed bar")
        t, o, h, l, c, v = row
        if (type(t) is not int or t <= 0 or t % interval or t in bars
                or not 0 < l <= min(o, c) <= max(o, c) <= h < 1e12 or not v):
            raise ValueError("Unreliable bar")
        bars[t] = dict(start=t, o=o, h=h, l=l, c=c, v=v)
    return bars


def block(bars, start, n, step=STEP):
    found = [bars.get(start + i * step) for i in range(n)]
    return found if all(found) else []


def setup(chunk):
    if len(chunk) != 4:
        return None
    high = max(b["h"] for b in chunk[:3])
    low = min(b["l"] for b in chunk[:3])
    ratio = 3 * D(str(chunk[-1]["v"])) / sum(D(str(b["v"])) for b in chunk[:3])
    confirmed = chunk[-1]["c"] > high
    trigger = confirmed and ratio >= D("1.5")
    if entry_test(chunk) != trigger:
        raise ValueError("Inconsistent breakout checks")
    return dict(confirmed=confirmed, volume_ratio=float(ratio), high=high, low=low, trigger=trigger)


def _cutoff(at):
    if not finite(at, 1):
        raise ValueError("Expected a positive observation time")
    return int(at // STEP) * STEP


def time_pool(bars, cutoff):
    """Take disjoint, complete hours ending before the four-bar setup."""
    if type(cutoff) is not int or cutoff <= 0 or cutoff % STEP:
        raise ValueError("Use a completed five-minute boundary")
    end = cutoff - 4 * STEP
    earliest = min(bars, default=end)
    windows = []
    for i in range(60 * 24):
        start = end - (i + 1) * 3600
        if start < earliest:
            break
        if hour := block(bars, start, 12):
            windows.append(hour)
    return windows[::-1]


def _hit(low, high, stop, target):
    # The bar does not reveal the order of the two touches. Use the lower boundary first.
    if low <= stop:
        return "stop"
    if high >= target:
        return "target"
    return "neither"


def prior_events(blocks, stop, target):
    """At most one qualifying event per complete hour."""
    index_plan(stop=stop, target=target)
    counts = dict(target=0, stop=0, neither=0)
    moves = []
    for session in blocks:
        if len(session) != 12 or any(y["start"] != x["start"] + STEP for x, y in zip(session, session[1:])):
            raise ValueError("Expected a complete hour")
        for i in range(3, len(session) - HORIZON):
            if not setup(session[i-3:i+1])["trigger"]:
                continue
            start = session[i]["c"]
            for b in session[i+1:i+1+HORIZON]:
                result = _hit(b["l"] * 100, b["h"] * 100, stop * start, target * start)
                if result != "neither":
                    break
            counts[result] += 1
            finish = dict(target=target, stop=stop).get(result, 100 * session[i+HORIZON]["c"] / start)
            moves.append(finish - 100)
            break
    return {**counts, "n": len(moves), "median_move": median(moves) if moves else None}


def market_read(bars, at):
    """Features use only bars closed at the observation time."""
    cutoff = _cutoff(at)
    result = dict(cutoff=cutoff, setup=setup(block(bars, cutoff - 4 * STEP, 4)), atr=None, rsi=None)
    window = block(bars, cutoff - 15 * STEP, 15)
    if window:
        changes, ranges = [], []
        for previous, current in zip(window, window[1:]):
            changes.append(current["c"] - previous["c"])
            ranges.append(max(current["h"], previous["c"]) - min(current["l"], previous["c"]))
        up, down = sum(max(0, x) for x in changes), sum(max(0, -x) for x in changes)
        result["rsi"] = 100 * up / (up + down) if up + down else 50.0
        result["atr"] = 100 * sum(ranges) / len(ranges) / window[-1]["c"]
    return result


def simulate(ratios, *, stop, target, paths=PATHS, seed=SEED,
             draw_index: Callable[[int], int] | None = None):
    """Draw an index in [0, n) per step. Return aggregate results only."""
    index_plan(stop=stop, target=target)
    if (type(paths) is not int or not 1 <= paths <= 100_000 or not ratios
            or type(seed) is not int or (draw_index is not None and not callable(draw_index))):
        raise ValueError("Supply ratios, an integer seed, a bounded path count and a callable sampler")
    if not all(len(row) == 3 and all(map(finite, row)) and 0 < row[0] <= row[2] <= row[1] for row in ratios):
        raise ValueError("Each ratio must describe a positive low, high and close")
    draw = Random(seed).randrange if draw_index is None else draw_index
    counts = Counter()
    endings = []
    for _ in range(paths):
        price = 100
        for _ in range(HORIZON):
            idx = draw(len(ratios))
            if type(idx) is not int or not 0 <= idx < len(ratios):
                raise ValueError("Sampler returned an index outside the pool")
            low, high, close = ratios[idx]
            result = _hit(price * low, price * high, stop, target)
            if result != "neither":
                price = stop if result == "stop" else target
                break
            price *= close
            if not isfinite(price):
                raise ValueError("Non-finite path")
        counts[result] += 1
        endings.append(price)
    return dict(paths=paths, p_target=counts["target"] / paths, p_stop=counts["stop"] / paths,
                p_neither=counts["neither"] / paths, p_green=sum(x > 100 for x in endings) / paths,
                median_close=median(endings), avg_R=(sum(endings) / paths - 100) / (100 - stop))


def replay(bars, at, *, paths=PATHS, seed=SEED, draw_index=None, stop=85, target=120):
    """Rebuild the research window without adopting any installed calculation code."""
    info = market_read(bars, at)
    plan = index_plan(stop=stop, target=target)
    prior = time_pool(bars, info["cutoff"])
    info.update(plan=plan, hours=len(prior), draw=None, historical=prior_events(prior, stop, target))
    if len(prior) >= MIN_HOURS and info["setup"] is not None:
        ratios = [(y["l"] / x["c"], y["h"] / x["c"], y["c"] / x["c"])
                  for hour in prior for x, y in zip(hour, hour[1:])]
        info["draw"] = simulate(ratios, stop=stop, target=target, paths=paths, seed=seed, draw_index=draw_index)
    return info
