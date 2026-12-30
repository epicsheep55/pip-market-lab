"""Unapplied, single-batch public observations. Caller supplies a guarded, paced client."""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import replace
from email.utils import format_datetime, parsedate_to_datetime
from fractions import Fraction

import httpx

from agents.common import fresh, number
from agents.risk import rug_issues
from agents.proof import recent_sale
from core.models import Candidate, MAX_AGE
from data import evidence, gecko_window
from data.feeds import _trend, _DEFAULT_RESPONSE_BYTES
from data.market_checks import mint_address
from live.tokens import USDC, WSOL

_KRAKEN = "https://api.kraken.com/0/public/OHLC?pair={}&interval=5"
_MACRO = dict(btc_change_pct=None, sol_change_pct=None, volatility_pct=None, macro_at=None)
_SALE = dict(flow_at=None, sale_at=None, seller_wallets=None)
_DATA_ERRORS = (ValueError, TypeError, KeyError, IndexError, OverflowError, ArithmeticError,
                OSError, RecursionError, httpx.HTTPError, TimeoutError)


def _require(condition):
    if not condition:
        raise ValueError("unavailable public evidence")


def _within(stamp, ttl, wall, now, elapsed):
    # Keep sub-microsecond overruns separate from the much larger UTC timestamp.
    return fresh(stamp, now, ttl) and 0 <= elapsed and wall - stamp + elapsed <= ttl


def _stamp(headers, wall):
    dates, ages = headers.get_list("date"), headers.get_list("age")
    _require(len(dates) == 1 and len(ages) <= 1)
    parsed = parsedate_to_datetime(dates[0])
    _require(parsed.tzinfo and parsed.utcoffset().total_seconds() == 0
             and format_datetime(parsed, usegmt=True) == dates[0])
    _require(not ages or re.fullmatch(r"[0-9]{1,16}", ages[0]))
    date = parsed.timestamp()
    _require(date <= wall)
    at = min(date, wall - (int(ages[0]) if ages else 0))
    _require(fresh(at, wall, 600))
    return at


def _exact(value):
    # Kraken prices are decimal strings. Bound work before exact boundary checks.
    s = str(value)
    _require(len(s) <= 80 and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", s))
    price = Fraction(s)
    _require(Fraction(1, 100000) <= price <= 10**16)
    return price


def _validated(payload, symbol, at):
    trend, spread, stamp = _trend(payload, "Kraken", symbol, at)
    rows = payload["result"]["XXBTZUSD" if symbol == "BTC" else "SOLUSD"]
    _require(all(b[0] > a[0] for a, b in zip(rows, rows[1:])))
    bars = rows[-289:]
    _require(all(b[0] - a[0] == 300 for a, b in zip(bars, bars[1:])))
    _require(payload["error"] == [] and all(type(row[0]) is int and row[0] % 300 == 0 for row in bars))
    _require(bars[-1][0] <= at)
    prices = [(_exact(r[3]), _exact(r[2]), _exact(r[4])) for r in bars]
    _require(all(lo <= close <= hi for lo, hi, close in prices))
    old = prices[0][2]
    change = 100 * (prices[-1][2] - old) / old
    extent = 100 * (max(r[1] for r in prices[1:]) - min(r[0] for r in prices[1:])) / old
    # Keep both original and exact thresholds conservative, including 100 -> 90.
    change = min(trend, evidence._flow_number(change))
    extent = max(spread, evidence._flow_number(extent))
    _require(number(change, -100, 1000) and number(extent, 0, 1000))
    return change, extent, stamp, bars[-1][0]


async def _asset(client, code, symbol, deadline):
    end = min(deadline, time.monotonic() + 5)
    _require(time.monotonic() < end)
    url = _KRAKEN.format(code)
    async with asyncio.timeout(end - time.monotonic()), client.stream("GET", url, headers={"Accept-Encoding": "identity"}, timeout=5) as response:
        _require(response.status_code == 200)
        header_tick, wall = time.monotonic(), time.time()
        h = response.headers
        at = _stamp(h, wall)
        _require("content-range" not in h and h.get("content-encoding", "identity").lower() == "identity")
        length = int(h["content-length"]) if "content-length" in h else None
        _require(length is None or 0 <= length <= _DEFAULT_RESPONSE_BYTES)
        body = bytearray()
        async for chunk in response.aiter_bytes(65536):
            _require(len(body) + len(chunk) <= _DEFAULT_RESPONSE_BYTES)
            body.extend(chunk)
        if length is not None:
            _require(length == len(body))
    data = json.loads(body, object_pairs_hook=evidence._unique, parse_float=str,
                      parse_constant=evidence._invalid_number)
    result = _validated(data, symbol, at)
    elapsed = time.monotonic() - header_tick
    _require(0 <= elapsed and time.monotonic() < end and time.time() >= wall)
    _require(wall - result[2] + elapsed <= 600)
    return result


async def _macros(client, deadline):
    try:
        start, wall = time.monotonic(), time.time()
        btc = await _asset(client, "XBTUSD", "BTC", deadline)
        sol = await _asset(client, "SOLUSD", "SOL", deadline)
        at = min(btc[2], sol[2])
        tick, now = time.monotonic(), time.time()
        _require(start <= tick < deadline and now >= wall and btc[3] == sol[3]
                 and _within(at, 600, wall, now, tick - start))
        return dict(btc_change_pct=btc[0], sol_change_pct=sol[0],
                    volatility_pct=max(btc[1], sol[1]), macro_at=at)
    except _DATA_ERRORS:
        return {}


def _with_sales(c, rows, now):
    """Reduce one response with the original pool, execution, signer and creator tests."""
    result = replace(c, **_SALE)
    try:
        creator_sales = {}
        metrics, _ = evidence._tape(rows, c.mint, c.creator, set(), now, creator_sales,
                                    pool=c.pair, quote=c.quote_mint)
        if metrics.get("dev_dumps"):
            result = replace(result, dev_dumps=max(c.dev_dumps or 0, metrics["dev_dumps"]))
        # A creator disposal lost to an event or signer conflict cannot provide
        # a clean page. Do not choose one disputed amount or add a false warning.
        for row in rows:
            t = row.get("attributes") if type(row) is dict else None
            if (type(t) is dict and t.get("tx_from_address") == c.creator
                    and t.get("from_token_address") == c.mint and row.get("id") not in creator_sales
                    and evidence._trades([row], c.pair, "GeckoTerminal",
                                         mint=c.mint, quote=c.quote_mint, now=now)[0]):
                return result
        if fresh(c.observed_at, now, MAX_AGE):
            return replace(result, **{key: metrics.get(key) for key in _SALE})
    except _DATA_ERRORS:
        pass
    return result


def _ready(c, now):
    ids = (c.mint, c.pair, c.creator, c.quote_mint)
    return (c.source == "live" and c.dex_id == "pumpswap" and c.quote_mint in (USDC, WSOL)
            and number(c.price, 1e-20, 1e10) and all(mint_address(v) and v != "1"*32 for v in ids)
            and len(set(ids)) == 4 and not rug_issues(c, now))


async def observe(client, candidates, *, cycle_started):
    """Only Execution's ready rows, in discovery order. No client, retry or fallback created."""
    if type(candidates) not in (list, tuple) or len(candidates) > 3 or not all(
            type(c) is Candidate for c in candidates):
        raise ValueError("expected at most three ready candidates")
    clean = tuple(replace(c, **_MACRO, **_SALE) for c in candidates)
    start, wall = time.monotonic(), time.time()
    if (not number(cycle_started, 0, start) or start - cycle_started >= 30
            or not number(wall) or not any(_ready(c, wall) for c in clean)
            or gecko_window.budget(client) is None):
        return clean
    deadline = cycle_started + 30
    macros = await _macros(client, deadline)
    if not macros:
        return clean

    def valid(c):
        tick, now = time.monotonic(), time.time()
        return (start <= tick < deadline and now >= wall and _ready(c, wall)
                and _within(c.observed_at, MAX_AGE, wall, now, tick - start)
                and _within(c.audit_at, 600, wall, now, tick - start)
                and _within(macros["macro_at"], 600, wall, now, tick - start))

    out = list(clean)
    seen = set()
    if (macros["btc_change_pct"] > -6 and macros["sol_change_pct"] > -10
            and macros["volatility_pct"] < 20):
        for i, c in enumerate(clean):
            if not valid(c) or c.pair in seen:
                continue
            seen.add(c.pair)
            try:
                end = min(deadline, time.monotonic() + 6)
                async with asyncio.timeout(end - time.monotonic()):
                    rows, status = await evidence._fetch(client, c.pair)
            except _DATA_ERRORS:
                break
            if status != "ok":
                break
            out[i] = _with_sales(c, rows, time.time())
            if time.monotonic() >= end:
                out[i] = replace(out[i], **_SALE)
                break
    for i, c in enumerate(out):
        if not valid(clean[i]):
            out[i] = replace(clean[i], dev_dumps=c.dev_dumps)
            continue
        c = replace(c, **macros)
        now, elapsed = time.time(), time.monotonic() - start
        if c.seller_wallets and not (recent_sale(c, now)
                                    and _within(c.sale_at, MAX_AGE, wall, now, elapsed)):
            c = replace(c, **_SALE)
        out[i] = c
    return tuple(out)
