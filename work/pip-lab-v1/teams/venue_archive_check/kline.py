"""Offline UTC calendar and KuCoin hourly kline decoder. No collector dependencies."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal


BEGIN = datetime(2025, 7, 25, tzinfo=UTC)
END = datetime(2026, 12, 28, tzinfo=UTC)
HOUR = 3600
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", re.ASCII)


def require(condition: bool, detail: str) -> None:
    if not condition:
        raise ValueError(detail)


def identify(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decoded(data: bytes) -> object:
    """Reject duplicate JSON object keys, NaN and infinities."""
    def object_map(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError("bad JSON number")

    return json.loads(data.decode("utf-8"), object_pairs_hook=object_map, parse_constant=invalid)


def utc(stamp: int) -> str:
    return datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True, slots=True)
class Window:
    start: int
    stop: int  # exclusive

    @property
    def ticks(self) -> range:
        return range(self.start, self.stop, HOUR)


def calendar() -> tuple[Window, ...]:
    """Count UTC starts from dates independently of the operator's request ledger."""
    result = []
    cursor = BEGIN
    while cursor < END:
        boundary = min(END, cursor + timedelta(days=60))
        result.append(Window(int(cursor.timestamp()), int(boundary.timestamp())))
        cursor = boundary
    require([len(w.ticks) for w in result] == [1440] * 8 + [984], "wrong page lengths")
    require(result[0].start == 1753401600 and result[-1].stop == 1798416000, "wrong UTC dates")
    return tuple(result)


def holes(missing: set[int]) -> list[list]:
    """Compress unavailable hours into [first UTC, last UTC inclusive, hours] spans."""
    spans = []
    for hour in sorted(missing):
        if spans and hour == spans[-1][1] + HOUR:
            spans[-1][1] = hour
        else:
            spans.append([hour, hour])
    return [[utc(a), utc(b), 1 + (b - a) // HOUR] for a, b in spans]


def envelope(raw: bytes, expected: str) -> list:
    require(identify(raw) == expected, "changed response bytes")
    obj = decoded(raw)
    require(isinstance(obj, dict), "unexpected response shape")
    require(obj.get("code") == "200000", "unsuccessful response code")
    rows = obj.get("data")
    require(isinstance(rows, list), "missing response rows")
    return rows


@dataclass(frozen=True, slots=True)
class Kline:
    at: int
    opening: str
    closing: str
    high: str
    low: str
    quantity: str
    turnover: str

    @property
    def turnover_bounded(self) -> bool:
        # Preserve possible rounding differences as diagnostics, never alter OHLC.
        return (Decimal(self.low) * Decimal(self.quantity)
                <= Decimal(self.turnover)
                <= Decimal(self.high) * Decimal(self.quantity))


def candle(row: list) -> Kline:
    require(isinstance(row, list) and len(row) == 7, "wrong kline width")
    require(all(type(x) is str for x in row), "expected decimal strings")
    timestamp, *fields = row
    require(re.fullmatch("[1-9][0-9]{9}", timestamp) is not None, "wrong epoch unit")
    require(int(timestamp) % HOUR == 0, "unaligned hour")
    require(all(NUMBER.fullmatch(s) for s in fields), "bad numeric format")
    opening, closing, high, low, quantity, turnover = map(Decimal, fields)
    require(0 < low <= opening <= high and low <= closing <= high, "inconsistent OHLC")
    require(quantity >= 0 and turnover >= 0, "negative volume")
    return Kline(int(timestamp), *fields)


def strict_page(rows: list, slot: Window) -> dict[int, Kline]:
    result = {}
    for row in rows:
        bar = candle(row)
        require(bar.at in slot.ticks, "outside page")
        require(bar.at not in result, "duplicate hour")
        result[bar.at] = bar
    return result
