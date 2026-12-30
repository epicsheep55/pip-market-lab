"""Two observation-only market features for a one-for-one research comparison.

Pass the unmodified public review and its corresponding public one-minute archive
to evaluate(). No credentials, network access, platform imports or order APIs.
Only Reading.state describes evidence archived by the time of the decision.
Reading.replay may include bars retrieved later, but never bars that closed later.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from math import isfinite
import re


VERSION = "social-replacements-v1"
SLOTS = {"X_SENTIMENT": "DOWNSIDE_RECOVERY", "TG_SCANNER": "ACTIVITY_SPREAD"}
_ADDRESS = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


@dataclass(frozen=True)
class Reading:
    state: str
    replay: str
    note: str
    metrics: dict[str, int | float | None]


def _missing(reason):
    return Reading("unknown", "unknown", reason, {})


def _number(x, low, high):
    return type(x) in (int, float) and low <= x <= high and isfinite(x)


def _matches(row, archive):
    identity = tuple(row.get(k) for k in ("mint", "pair", "quote_mint"))
    return (all(type(v) is str and _ADDRESS.fullmatch(v) for v in identity)
            and len(set(identity)) == 3
            and identity == tuple(archive.get(k) for k in ("mint", "pair", "quote"))
            and type(row.get("dex_id")) is str and bool(row["dex_id"].strip())
            and row["dex_id"] == archive.get("venue")
            and type(archive.get("interval")) is int and archive["interval"] == 1)


def _candle(row):
    if (len(row) != 6 or not all(_number(v, 1e-20, 1e12) for v in row[1:5])
            or not _number(row[5], 0, 1e16)):
        return None
    _, op, hi, lo, close, volume = row
    if not lo <= min(op, close) <= max(op, close) <= hi:
        return None
    if not volume and hi != lo:
        return None
    return tuple(Decimal(str(v)) for v in (lo, close, volume))


def _recovery(chunk):
    # A previous close must precede each low. An OHLC bar cannot tell us which
    # of its own high or low traded first. Keep the earliest tie deterministically.
    if any(v <= 0 for low, close, v in chunk):
        return None, "A price bar has no recorded turnover.", {}
    high_close = chunk[0][1]
    peak = trough = high_close
    for low, close, _ in chunk[1:]:
        if low * peak < trough * high_close:
            peak, trough = high_close, low
        high_close = max(high_close, close)
    drop = peak - trough
    bounce = chunk[-1][1] - trough
    ok = peak <= 100 * drop <= 5 * peak and 2 * bounce >= drop
    return ok, "Require a 1–5% decline and at least half recovered.", {
        "drawdown_pct": float(100 * drop / peak),
        "recovered_pct": float(100 * bounce / drop) if drop else None,
    }


def _spread(chunk):
    volumes = [v for _, _, v in chunk]
    total = sum(volumes)
    active = sum(v > 0 for v in volumes)
    top = max(volumes)
    ok = active >= 8 and 10 * top <= 3 * total
    return ok, "Require at least 8 active minutes and at most 30% in any one.", {
        "active_minutes": active,
        "largest_minute_pct": float(100 * top / total) if total else None,
    }


def _read(bars, end, minutes, at, received, rule):
    if received < end:
        return _missing("The file predates the end of the required window.")
    window = [bars.get(t) for t in range(end - 60 * minutes, end, 60)]
    if any(b is None for b in window):
        return _missing("A required minute is missing, duplicated or invalid.")
    with localcontext(prec=64):
        passed, note, metrics = rule(window)
    if passed is None:
        return _missing(note)
    replay = "pass" if passed else "fail"
    metrics.update(end_utc=end, received_utc=received, receipt_lag_s=received - at)
    if received > at:
        return Reading("unknown", replay, "Fetched after the review. " + note, metrics)
    return Reading(replay, replay, note, metrics)


def evaluate(row, archive):
    """Score separate 5m price and preceding 10m volume windows, in UTC.

    Row fields are at, mint, pair, dex_id, quote_mint. Archive fields are
    fetched_at, mint, pair, venue, quote, interval (1), and bars [t,o,h,l,c,v].
    A missing minute stays unknown even in sparse feeds. A real zero-volume
    minute with a flat price is accepted for the volume window only.
    """
    def absent(reason):
        return {key: _missing(reason) for key in SLOTS.values()}

    if not (isinstance(row, dict) and isinstance(archive, dict) and _matches(row, archive)):
        return absent("Missing or mismatched one-minute market identity.")
    at, received = row.get("at"), archive.get("fetched_at")
    if not (_number(at, 901, 10**11) and _number(received, 1, 10**11)):
        return absent("Unusable review time or receipt time.")
    raw = archive.get("bars")
    if not isinstance(raw, (tuple, list)):
        return absent("Missing minute archive.")
    end = int(at) // 60 * 60
    bars = {}
    for b in raw:
        if not isinstance(b, (list, tuple)) or not b or type(b[0]) is not int:
            return absent("Unlocatable bar.")
        t = b[0]
        if not end - 900 <= t < end:
            continue
        if t % 60:
            return absent("Unaligned minute in the lookback period.")
        bars[t] = None if t in bars else _candle(b)
    return {
        "DOWNSIDE_RECOVERY": _read(bars, end, 5, at, received, _recovery),
        "ACTIVITY_SPREAD": _read(bars, end - 300, 10, at, received, _spread),
    }


def evaluate_history(row, archives):
    """Select by receipt time alone, independently for each required window.

    Use the newest matching receipt between window close and review, inclusive.
    If none exists, use the earliest later snapshot for replay only. Never join
    partial files or skip an unfavorable or incomplete reading for a better one.
    """
    if not isinstance(row, dict) or not _number(row.get("at"), 901, 10**11):
        return evaluate(row, None)
    at = row["at"]
    end = int(at) // 60 * 60
    candidates = [a for a in archives if isinstance(a, dict) and _matches(row, a)
                  and _number(a.get("fetched_at"), 1, 10**11)]
    results = {}
    for name, cutoff in (("DOWNSIDE_RECOVERY", end), ("ACTIVITY_SPREAD", end - 300)):
        receipts = [a["fetched_at"] for a in candidates if a["fetched_at"] >= cutoff]
        if not receipts:
            results[name] = _missing("No matching receipt after the window closed.")
            continue
        stamp = max((t for t in receipts if t <= at), default=min(receipts))
        files = [a for a in candidates if a["fetched_at"] == stamp]
        if len(files) != 1:
            results[name] = _missing("Ambiguous receipt time.")
        else:
            results[name] = evaluate(row, files[0])[name]
    return results
