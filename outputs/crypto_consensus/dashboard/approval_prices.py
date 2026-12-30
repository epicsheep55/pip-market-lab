"""On-demand price observations after a verified vote. No quotes, wallet or I/O on the scan path."""
from __future__ import annotations

import json
import time
from pathlib import Path

from agents.strength import MARKET, ORIGINAL
from dashboard.approval_archive import _LIMIT, _SEGMENTS, _approved
from dashboard.observations import _ADDRESS, _MAX_LINE, _price, _segment, _unique

WINDOWS = (300, 900, 3600)


def _market(row, point):
    # Same-priced tickers or a reused mint at a different pool never match.
    ev = row["evidence"]
    quote, venue = ev.get("quote_mint"), ev.get("dex_id")
    if (venue not in ("pumpswap", "raydium") or type(quote) is not str
            or not _ADDRESS.fullmatch(quote) or not row.get("evidence_hash")):
        return None
    return point.mint, point.pool, venue, quote


def _changes(marks, anchor, now):
    """Use the first observation received during each fixed minute, even on a NO."""
    out = []
    for offset in WINDOWS:
        start = anchor.reviewed + offset
        end = start + 60
        sample = {"seconds": offset, "state": "pending" if now < end else "missing"}
        if now >= end:
            eligible = [p for p in marks if start <= p.at <= p.reviewed < end]
            if eligible:
                first = min(eligible, key=lambda p: (p.reviewed, p.at))
                if all(p.price == first.price for p in eligible if p.at == first.at):
                    sample.update(state="observed", elapsed=first.at - anchor.reviewed,
                                  change_pct=100 * (first.price / anchor.price - 1))
                else:
                    sample["state"] = "conflict"
        out.append(sample)
    return out


def _range(marks, anchor, now):
    """Give context for sparse samples without calling observed extremes tradable."""
    end = anchor.reviewed + 900
    if now < end:
        return None
    seen = {}
    for p in marks:
        if anchor.reviewed < p.at <= p.reviewed < end:
            if seen.get(p.at, p.price) != p.price:
                return None
            seen[p.at] = p.price
    if not seen:
        return {"count": 0}
    return dict(count=len(seen), low=100 * (min(seen.values()) / anchor.price - 1),
                high=100 * (max(seen.values()) / anchor.price - 1))


def prices_after_approval(state: Path, project, now=None) -> dict:
    """Read a bounded snapshot once. No future marks, interpolation or backfill from later winners."""
    now = time.time() if now is None else now
    segments, anchors = [], {}
    def capture(row, point):
        key = row["at"], row["mint"], row["cycle"], row["roster"]
        stamp = _market(row, point), point
        if stamp[0] is None or anchors.get(key, stamp) != stamp:
            anchors[key] = None
        else:
            anchors[key] = stamp

    for name in _SEGMENTS:
        try:
            path = state / name
            if path.lstat().st_nlink != 1:
                continue
            raw, _ = _segment(path)
        except OSError:
            continue
        segments.append(raw)
        _approved(raw, project, now, capture=capture)
    chosen = [k for k in sorted(anchors, reverse=True) if anchors[k]][:_LIMIT]
    marks = {anchors[k][0]: [] for k in chosen}
    if not marks:
        return {"rows": []}
    wanted = {k[0].encode("ascii") for k in marks}
    for raw in segments:
        for line in raw.split(b"\n")[:-1]:
            if len(line) > _MAX_LINE or not any(m in line for m in wanted):
                continue
            try:
                row = json.loads(line, object_pairs_hook=_unique)
                if not isinstance(row, dict) or row.get("roster") not in (MARKET, ORIGINAL):
                    continue
                point = _price(row, now, row["roster"])
                if point and (market := _market(row, point)) in marks:
                    marks[market].append(point)
            except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
                continue
    rows = []
    for key in chosen:
        at, mint, cycle, roster = key
        market, anchor = anchors[key]
        rows.append(dict(at=at, mint=mint, cycle=cycle, roster=roster,
                         sample=_range(marks[market], anchor, now),
                         marks=_changes(marks[market], anchor, now)))
    return {"rows": rows}
