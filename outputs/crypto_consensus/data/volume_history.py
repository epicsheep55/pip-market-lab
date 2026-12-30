"""Restart support for recent raw DEX volume windows in the same scanner directory.

The checkpoint is a local performance cache. It includes no account, position,
price, trade, vote, creator, social data or computed baseline. A checksum catches
damage, not malicious edits by someone with local write access. Only a NEW
same-mint, same-pool DEX snapshot can turn raw values into a comparison.
"""
from __future__ import annotations

import json
from collections import deque
from pathlib import Path

from solders.pubkey import Pubkey

from agents.common import fresh, number
from core.models import MAX_AGE, Candidate
from core.storage import encode, fingerprint, write_text
from data.volume_windows import HORIZON, MAX_POOLS, MAX_SAMPLES, WINDOW, VolumeWindows

_CACHE = "dex-volume-v1.json"
_SCHEMA = "dexscreener-solana-m5-v1"
_MAX_BYTES = 2_000_000
_MAX_POINTS = 36_000
_TAIL_BYTES = 1_600_000
_INVALID = (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError)


def _address(value) -> bool:
    if type(value) is not str or not 32 <= len(value) <= 44:
        return False
    try:
        return str(Pubkey.from_string(value)) == value
    except ValueError:
        return False


def _identity(mint, pair):
    return mint != pair and _address(mint) and _address(pair)


def save_windows(folder: Path, windows: VolumeWindows, now: float) -> bool:
    """Persist only the last hour of eligible observations from the public feed."""
    if not number(now) or not windows._pools:
        return False
    try:
        pools = []
        remaining = _MAX_POINTS
        for (mint, pair), ticks in reversed(windows._pools.items()):
            if not _identity(mint, pair):
                continue
            values = [(t, v) for t, v in ticks if fresh(t, now, HORIZON - WINDOW)]
            if not values:
                continue
            if len(values) > remaining or len(pools) >= MAX_POOLS:
                break
            remaining -= len(values)
            pools.append((mint, pair, values))
        if not pools:
            return False
        payload = {"schema": _SCHEMA, "at": now, "pools": pools[::-1]}
        data = encode({"data": payload, "checksum": fingerprint(payload)})
        if len(data) > _MAX_BYTES:
            return False
        write_text(folder / _CACHE, data)
        return True
    except _INVALID:
        return False


def _checkpoint(path: Path, now: float) -> VolumeWindows:
    with path.open("rb") as f:
        raw = f.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError
    doc = json.loads(raw)
    payload = doc["data"]
    if (type(payload) is not dict or payload.get("schema") != _SCHEMA
            or not fresh(payload.get("at"), now, HORIZON - WINDOW)
            or fingerprint(payload) != doc["checksum"]):
        raise ValueError
    result = VolumeWindows()
    pools = payload["pools"]
    if type(pools) is not list or len(pools) > MAX_POOLS:
        raise ValueError
    remaining = _MAX_POINTS
    for row in pools:
        if type(row) is not list or len(row) != 3:
            raise ValueError
        mint, pair, points = row
        if (not _identity(mint, pair) or (mint, pair) in result._pools
                or type(points) is not list or not 0 < len(points) <= min(remaining, MAX_SAMPLES)):
            raise ValueError
        remaining -= len(points)
        previous = -1
        ticks = deque(maxlen=MAX_SAMPLES)
        for point in points:
            if type(point) is not list or len(point) != 2:
                raise ValueError
            t, value = point
            # Keep contradictions as empty ticks. Never resuscitate a prior
            # value after the provider reported two totals at the same time.
            if (not fresh(t, payload["at"], HORIZON - WINDOW) or t <= previous
                    or (value is not None and not number(value, 0, 1e16))):
                raise ValueError
            if fresh(t, now, HORIZON - WINDOW):
                ticks.append((t, value))
            previous = t
        if ticks:
            result._pools[mint, pair] = ticks
    return result


def _previous_scans(folder: Path, now: float) -> VolumeWindows:
    """First upgrade only. Read raw m5 totals from verified local market snapshots."""
    result = VolumeWindows()
    for name in ("decisions.1.jsonl", "decisions.jsonl"):
        try:
            with (folder / name).open("rb") as handle:
                start = max(0, handle.seek(0, 2) - _TAIL_BYTES)
                handle.seek(start)
                lines = handle.read(_TAIL_BYTES).splitlines()
        except OSError:
            continue
        for line in lines[int(start > 0):]:
            if len(line) > 32768:
                continue
            try:
                row = json.loads(line)
                e = row["evidence"]
                if (type(e) is not dict or row["source"] != "live" or row["mode"] != "live"
                        or row["roster"] != "flip12-v1" or e["source"] != "live"
                        or row["event"] not in ("skip","approval") or row["mint"] != e["mint"]
                        or not _identity(e["mint"], e["pair"])
                        or not fresh(row["at"], now, HORIZON)
                        or not fresh(e["observed_at"], row["at"], MAX_AGE)
                        or not fresh(e["observed_at"], now, HORIZON - WINDOW)
                        or row["evidence_hash"] != fingerprint(e)):
                    continue
                # Restore the tick only. No historical plan or approval can
                # be reused and no historical price enters a live signal.
                tick = Candidate(mint=e["mint"], pair=e["pair"], source="live", symbol="",
                                 price=0, observed_at=e["observed_at"],
                                 age_minutes=e["age_minutes"], volume_5m=e["volume_5m"])
                result.observe(tick, row["at"])
            except _INVALID:
                continue
    return result


def load_windows(folder: Path, now: float) -> VolumeWindows:
    if not number(now):
        return VolumeWindows()
    try:
        path = folder / _CACHE
        if not path.exists():
            return _previous_scans(folder, now)
        return _checkpoint(path, now)
    except _INVALID:
        return VolumeWindows()
