"""Read-only Binance spot observations for market research.

Reuse one PublicSpot per dashboard. Only the two fixed public URLs below are
requested. Metadata and cooldowns live in memory. There are no automatic
retries, fallback hosts or account requests.

https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md
https://github.com/binance/binance-spot-api-docs/blob/master/filters.md
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass
from decimal import Context, Decimal, InvalidOperation, localcontext
from email.utils import parsedate_to_datetime
from threading import Lock

import httpx

_API = "https://data-api.binance.vision/api/v3/"
_INFO = _API + "exchangeInfo?permissions=SPOT&showPermissionSets=false"
_TICKERS = _API + "ticker/24hr?type=FULL"
_INFO_LIMIT = 16 * 1024 * 1024
_TICKER_LIMIT = 6 * 1024 * 1024
_BASE = re.compile(r"[A-Za-z0-9\u3400-\u4dbf\u4e00-\u9fff]{1,32}")
_DECIMAL = re.compile(r"-?[0-9]{1,32}(?:\.[0-9]{1,32})?")
_COOLDOWN = 300
_BLOCKS = {401: 86400, 403: 86400, 451: 86400, 418: 3 * 86400}


@dataclass(frozen=True, slots=True)
class Spot:
    """One rolling 24-hour observation, with pct24 in percentage points.

    Volume and top-of-book notionals (bid_usd, ask_usd) are in the named
    stablecoin. No fiat conversion or fill is implied. The published minimum
    is informational and cannot establish order eligibility. All times are
    Unix seconds.
    """

    symbol: str
    base: str
    quote: str
    price: float
    pct24: float
    volume: float
    trades: int
    bid: float
    ask: float
    bid_usd: float
    ask_usd: float
    high: float
    low: float
    vwap: float
    at: float
    minimum: float | None


class PublicError(RuntimeError):
    """Display-safe failure. retry_at is the earliest next read in Unix seconds."""

    def __init__(self, message: str, retry_at: float):
        super().__init__(message)
        self.retry_at = retry_at


def _retry_at(code: int, header: str, now: float) -> float:
    until = now + _BLOCKS.get(code, _COOLDOWN)
    value = header.strip()
    if re.fullmatch("[0-9]{1,10}", value):
        return max(until, now + int(value))
    if 0 < len(value) <= 64:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is not None:
                return max(until, date.timestamp())
        except (ValueError, OverflowError, OSError, TypeError):
            pass
    return until


def _distinct_fields(pairs):
    # A repeated field inside one JSON object is ambiguous even when there
    # is only one ticker row. Never let the last price or minimum silently win.
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Repeated public data field")
    return value


def _json_decimal(raw: str) -> Decimal | None:
    # Keep unusable numbers local to the affected field. In particular,
    # Decimal can raise InvalidOperation on extreme JSON exponents.
    if len(raw) <= 96:
        try:
            value = Decimal(raw)
            if value.is_finite():
                return value
        except InvalidOperation:
            pass
    return None


def _download(url: str, limit: int, now: float) -> object:
    # A fresh client per GET keeps cookies and connection state isolated.
    started = time.monotonic()
    with httpx.stream(
        "GET", url, headers={"Accept": "application/json", "Accept-Encoding": "gzip, identity"},
        timeout=httpx.Timeout(6, connect=4), trust_env=False, follow_redirects=False,
    ) as response:
        if response.status_code != 200:
            code = response.status_code
            received = now + (time.monotonic() - started)
            until = _retry_at(code, response.headers.get("retry-after", ""), received)
            raise PublicError(f"Public spot feed returned HTTP {code}", until)
        media = response.headers.get("content-type", "").split(";")[0].strip().lower()
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        if media != "application/json" or encoding not in ("identity", "gzip"):
            raise ValueError
        if not 0 <= int(response.headers.get("content-length", "0")) <= limit:
            raise ValueError
        body = bytearray()
        # Content-Length bounds the advertised transfer. Enforce the cap again
        # for chunked transfers and for the decompressed JSON.
        for chunk in response.iter_bytes(chunk_size=65536):
            if time.monotonic() - started > 20:
                raise TimeoutError
            if response.num_bytes_downloaded > limit or len(body) + len(chunk) > limit:
                raise ValueError
            body.extend(chunk)
    # Preserve decimal JSON numbers as well as the exchange's usual quoted strings.
    return json.loads(body.decode("utf-8"), parse_float=_json_decimal,
                      object_pairs_hook=_distinct_fields, parse_constant=lambda _: None)


def _number(value: object, *, percent: bool = False) -> float:
    if isinstance(value, str):
        if not _DECIMAL.fullmatch(value):
            raise ValueError
    elif isinstance(value, Decimal):
        if not value.is_finite() or len(value.as_tuple().digits) > 64:
            raise ValueError
    elif type(value) not in (int, float):
        raise ValueError
    number = float(value)
    if not math.isfinite(number) or (number < -100 if percent else number <= 0):
        raise ValueError
    if percent and number in (-100, 0):
        exact = Decimal(str(value))
        if exact < -100 or (number == 0 and exact != 0):
            raise ValueError
    # Bound numeric JSON values to the same scale as the accepted decimal
    # strings. Ratios computed downstream must also stay finite.
    if number and not 1e-32 <= abs(number) <= 1e32:
        raise ValueError
    if abs(number) in (1e-32, 1e32):
        exact = Decimal(str(value)).copy_abs()
        if not Decimal("1e-32") <= exact <= Decimal("1e32"):
            raise ValueError
    # The market-risk floors are inclusive. Rounding a slightly worse
    # reported change up onto a floor must not create an approval.
    if percent and Decimal(str(number)) > Decimal(str(value)):
        number = math.nextafter(number, -math.inf)
    return number


def _minimum(filters: object) -> float | None:
    if not isinstance(filters, list):
        return None
    floors = []
    for item in filters:
        if isinstance(item, dict) and item.get("filterType") in ("MIN_NOTIONAL", "NOTIONAL"):
            try:
                raw = item.get("minNotional")
                minimum = _number(raw)
                # Do not make a minimum look affordable by rounding it down.
                if Decimal(str(minimum)) < Decimal(str(raw)):
                    minimum = math.nextafter(minimum, math.inf)
                floors.append(minimum)
            except (ValueError, OverflowError):
                return None
    return max(floors, default=None)


_Market = tuple[str, str, float | None]


def _markets(info: object) -> dict[str, _Market]:
    if not isinstance(info, dict) or "code" in info or not isinstance(info.get("symbols"), list):
        raise ValueError
    markets = {}
    ambiguous = set()
    for row in info["symbols"]:
        if not isinstance(row, dict):
            continue
        base, quote = row.get("baseAsset"), row.get("quoteAsset")
        symbol = row.get("symbol")
        if not isinstance(symbol, str):
            continue
        # An active definition must not override a simultaneous suspension,
        # unknown trading permission, or conflicting asset identity.
        if (row.get("status") != "TRADING" or row.get("isSpotTradingAllowed") is not True
                or quote not in ("USDT", "USDC") or not isinstance(base, str)
                or not _BASE.fullmatch(base) or base == quote or symbol != base + quote):
            ambiguous.add(symbol)
            continue
        metadata = (base, quote, _minimum(row.get("filters")))
        if symbol in markets and markets[symbol] != metadata:
            ambiguous.add(symbol)
        markets[symbol] = metadata
    for symbol in ambiguous:
        markets.pop(symbol, None)
    if not markets:
        raise ValueError
    return markets


def _quote_amount(price, units=1):
    """Use the source decimals before comparing depth and volume with whole-quote thresholds."""
    # Both factors have already passed _number. Each has at most 64 digits.
    with localcontext(Context(prec=128)):
        exact = Decimal(str(price)) * Decimal(str(units))
        value = float(exact)
        if value.is_integer() and Decimal.from_float(value) > exact:
            value = math.nextafter(value, -math.inf)
    return _number(value)


def _spot(row: dict, market: _Market, at: float) -> Spot:
    base, quote, minimum = market
    price, high, low, vwap, bid, ask, _bid_qty, _ask_qty, _volume = (
        _number(row.get(key)) for key in (
            "lastPrice", "highPrice", "lowPrice", "weightedAvgPrice",
            "bidPrice", "askPrice", "bidQty", "askQty", "quoteVolume",
        )
    )
    trades = row.get("count")
    if type(trades) is not int or not 0 < trades < 2**63:
        raise ValueError
    if bid >= ask or not low <= price <= high or not low <= vwap <= high:
        raise ValueError
    pct24 = _number(row.get("priceChangePercent"), percent=True)
    if pct24 <= -100:
        raise ValueError
    return Spot(row["symbol"], base, quote, price, pct24, _quote_amount(row["quoteVolume"]),
                trades, bid, ask, _quote_amount(row["bidPrice"], row["bidQty"]),
                _quote_amount(row["askPrice"], row["askQty"]), high, low, vwap, at, minimum)


class PublicSpot:
    """Synchronous reader with one-hour metadata and one-minute ticker cadence.

    A malformed, empty or wholly stale snapshot, a transport failure or HTTP
    429 pauses reads for five minutes. Access denials pause them for a day,
    HTTP 418 for three days. Longer Retry-After values take precedence.
    Individual bad rows are excluded. stale_count counts eligible ticker rows
    outside the allowed close-time window in the last processed response.
    """

    def __init__(self):
        self._lock = Lock()
        self._markets: dict[str, _Market] = {}
        self._expires = 0.0
        self._conflicts: dict[str, float] = {}
        self.retry_at = 0.0
        self.stale_count = 0

    def read(self, now: float) -> tuple[Spot, ...]:
        """Use current Unix seconds. Early reads raise without any network I/O."""
        with self._lock:
            if type(now) not in (float, int) or not 0 < now < 253402300800:
                raise PublicError("Invalid spot feed clock", max(self.retry_at, time.time() + 60))
            if now < self.retry_at:
                raise PublicError("Public spot feed is cooling down", self.retry_at)
            started = time.monotonic()
            try:
                ticker_at = now
                if now >= self._expires:
                    self._markets = _markets(_download(_INFO, _INFO_LIMIT, now))
                    ticker_at += time.monotonic() - started
                    self._expires = ticker_at + 3600
                # Count from the ticker request, even on a slow metadata refresh.
                self.retry_at = ticker_at + 60
                rows = _download(_TICKERS, _TICKER_LIMIT, ticker_at)
                return self._observations(rows, now + (time.monotonic() - started))
            except PublicError as exc:
                self.retry_at = exc.retry_at
                raise
            except (httpx.HTTPError, httpx.InvalidURL, httpx.StreamError, OSError):
                message = "Public spot feed unavailable"
            except (ValueError, OverflowError, RecursionError):
                message = "Public spot feed contained no usable snapshot"
            self.retry_at = now + (time.monotonic() - started) + _COOLDOWN
            raise PublicError(message, self.retry_at)

    def _observations(self, rows: object, now: float) -> tuple[Spot, ...]:
        if not isinstance(rows, list):
            raise ValueError
        self.stale_count = 0
        found: dict[str, Spot] = {}
        ambiguous: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            symbol = row.get("symbol")
            if not isinstance(symbol, str) or symbol not in self._markets:
                continue
            stamp = row.get("closeTime")
            if type(stamp) is not int:
                continue
            if not (now - 120) * 1000 <= stamp <= now * 1000:
                self.stale_count += 1
                continue
            try:
                spot = _spot(row, self._markets[symbol], stamp / 1000)
            except (ValueError, OverflowError):
                continue
            if symbol not in found or spot.at > found[symbol].at:
                found[symbol] = spot
                ambiguous.discard(symbol)
            elif spot.at == found[symbol].at and spot != found[symbol]:
                ambiguous.add(symbol)
        # A replay of either conflicting quote cannot resolve the disagreement.
        self._conflicts = {k: t for k, t in self._conflicts.items() if now - t <= 120}
        for symbol in ambiguous:
            self._conflicts[symbol] = max(found[symbol].at, self._conflicts.get(symbol, -math.inf))
        found = {k: s for k, s in found.items() if s.at > self._conflicts.get(k, -math.inf)}
        if not found:
            raise ValueError
        return tuple(found.values())
