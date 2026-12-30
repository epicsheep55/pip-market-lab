"""Read-only, rolling price observations. A market screen is never an order."""
from __future__ import annotations

import json
import os
import re
import stat
import time
from pathlib import Path
from typing import NamedTuple

from agents.strength import ORIGINAL
from core.models import MAX_AGE
from core.storage import fingerprint
from dashboard.health import current_roles, market_screen

_DAY = 86_400
_SEGMENT = 8 * 1024 * 1024  # Four segments as written by core.storage.append.
_MAX_LINE = 128 * 1024
_ADDRESS = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
_SYMBOL = re.compile(r"[a-zA-Z0-9.$_-]{1,15}")


class _Quote(NamedTuple):
    mint: str
    pool: str
    at: float
    reviewed: float
    price: float
    symbol: str
    yes: int | None
    market_yes: int | None


def _segment(path: Path) -> tuple[bytes, bool]:
    """Release the Windows file handle before any JSON parsing or sorting."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        return b"", True  # Exclude symlinks and Windows reparse points.
    with path.open("rb", buffering=0) as f:
        actual = os.fstat(f.fileno())
        if not os.path.samestat(info, actual):
            return b"", True
        size = actual.st_size
        start = max(0, size - _SEGMENT)
        f.seek(start)
        raw = f.read(size - start)
    if start:
        raw = raw.partition(b"\n")[2]  # The first line may be an incomplete tail.
    return raw, bool(start or len(raw) != size)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Ambiguous decision fields")
    return result


def _price(row: dict, now: float, roster: str = ORIGINAL) -> _Quote | None:
    if (not isinstance(row, dict) or row.get("event") not in ("skip", "approval", "buy")
            or row.get("mode") != "live" or row.get("source") != "live" or not current_roles(row)
            or row.get("roster", ORIGINAL) != roster):
        return None
    ev = row.get("evidence")
    if not isinstance(ev, dict) or ev.get("source") != "live":
        return None
    mint, pool = ev.get("mint"), ev.get("pair")
    if (not isinstance(mint, str) or not _ADDRESS.fullmatch(mint) or mint != row.get("mint")
            or not isinstance(pool, str) or not _ADDRESS.fullmatch(pool) or mint == pool
            or row.get("pair", pool) != pool):
        return None
    at, reviewed, price = ev.get("observed_at"), row.get("at"), ev.get("price")
    if (any(type(v) not in (float, int) for v in (at, reviewed, price, row.get("price")))
            or not 0 < at <= reviewed <= now or reviewed - at > MAX_AGE
            or not 1e-20 <= price <= 1e10 or price != row["price"]):
        return None
    if "evidence_hash" in row and row["evidence_hash"] != fingerprint(ev):
        return None
    name = row.get("symbol")
    if not isinstance(name, str) or not _SYMBOL.fullmatch(name) or name != ev.get("symbol"):
        name = mint[:7]

    # A later negative ballot still supplies an observed price. Requiring a
    # second successful screen would hide some of the adverse price changes.
    yes = market = None
    if (isinstance(row.get("faults"), list) and isinstance(row.get("vetoes"), list)
            and (screen := market_screen(row))["met"]):
        yes, market = row["yes"], screen["yes"]
    return _Quote(mint, pool, float(at), float(reviewed), float(price), name, yes, market)


def _points(raw: bytes, now: float, roster: str = ORIGINAL):
    start = 0
    while start < len(raw):
        end = raw.find(b"\n", start)
        if end < 0:
            end = len(raw)
        if 0 < end - start <= _MAX_LINE:
            try:
                point = _price(json.loads(raw[start:end], object_pairs_hook=_unique), now, roster)
                if point is not None:
                    yield point
            except (ValueError, OverflowError, TypeError, RecursionError):
                pass  # Skip torn writes and malformed records without echoing them.
        start = end + 1


def observations(state: Path, now: float | None = None, *, roster: str = ORIGINAL) -> dict:
    """First passing screen per mint, followed only on the original pool."""
    now = time.time() if now is None else now
    cutoff = now - _DAY
    limited = covered = False
    points = {}
    for part in ("", ".1", ".2", ".3"):
        try:
            raw, cut = _segment(state / f"decisions{part}.jsonl")
        except FileNotFoundError:
            continue
        except OSError:
            limited = True
            continue
        limited |= cut or part == ".3"
        for point in _points(raw, now, roster):
            covered |= point.at <= cutoff
            if point.at < cutoff:
                continue
            key = (point.mint, point.pool, point.at)
            old = points.get(key, point)
            if old is None or old.price != point.price:
                # No choice of the more favorable quote on a timestamp conflict.
                points[key] = None
            elif old.yes is None or point.yes is not None and point.reviewed < old.reviewed:
                points[key] = point
            else:
                points[key] = old
        del raw

    ordered = sorted((p for p in points.values() if p is not None),
                     key=lambda p: (p.at, p.reviewed, p.mint, p.pool))
    chosen = {}
    for p in ordered:
        if p.mint not in chosen:
            if p.yes is not None:
                chosen[p.mint] = (p, {"symbol": p.symbol, "mint": p.mint, "at": p.at,
                                      "price": p.price, "yes": p.yes, "market_yes": p.market_yes,
                                      "first": None, "last": None, "samples": 0})
            continue
        anchor, row = chosen[p.mint]
        elapsed = p.at - anchor.at
        if p.pool != anchor.pool or p.at <= anchor.reviewed or not 60 <= elapsed <= 3600:
            continue
        sample = {"seconds": elapsed, "price": p.price,
                  "change_pct": (p.price - anchor.price) * 100 / anchor.price}
        row["samples"] += 1
        row["first"] = row["first"] or sample
        row["last"] = sample
    # Dict insertion order is the chronological order of first qualifying prices.
    return {"as_of": now, "reviews": len(ordered), "qualified": len(chosen),
            "followed": sum(row["samples"] > 0 for _, row in chosen.values()),
            "rows": [chosen[mint][1] for mint in list(chosen)[-8:][::-1]],
            "truncated": limited and not covered}
