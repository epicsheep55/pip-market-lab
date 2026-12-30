"""Isolated anonymous Order-only study. No built-in transport or retry.

The coordinator must guard the original enrollment, user stop, unchanged
$10 reference plan, whole-phase clocks, shared provider tape and actual send times.
Each injected request receives the fixed public Order URL only.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from decimal import Decimal, localcontext

from data.entry_quotes import (
    _BATCH_SECONDS, _COOL, _EXCLUDE, _GAP, _PACING, _Pace, _RAYDIUM, _SLIP,
    _impact, _impact_text, _raw, _reference_check, _route, clear_quote, mint_address,
    route_preview, Candidate, MAX_ENTRY, MAX_SLIPPAGE_PCT, Plan, QUOTE, TOKEN_2022,
    TOKEN_PROGRAM, USDC, WSOL, Unavailable,
)
from live.admission import Blocked, Intent, validate_route_price


def _order_params(c, src, dst, raw):
    exclude = _EXCLUDE
    if c.dex_id == "pumpswap" and c.quote_mint == USDC:
        exclude += "," + ",".join(_RAYDIUM)
    elif c.dex_id == "pumpswap" and c.quote_mint == WSOL:
        exclude += ",Raydium CP" if src == USDC else ",Raydium CLMM,Raydium CP"
    else:
        raise Unavailable("unsupported venue or quote asset")
    return {
        "inputMint": src, "outputMint": dst, "amount": str(raw), "slippageBps": str(_SLIP),
        "excludeRouters": "jupiterz,dflow,okx", "excludeDexes": exclude,
    }


def _order_measure(c, data, src, dst, raw):
    if any(data.get(k) not in (None, "") for k in (
            "transaction", "swapTransaction", "swapInstruction", "taker", "receiver", "payer")):
        raise Unavailable("unexpected transaction or account")
    if (data.get("errorCode") is not None or data.get("error") or data.get("errorMessage")
            or data.get("router") != "metis" or data.get("swapMode") != "ExactIn"):
        raise Unavailable("no supported Jupiter route")
    if (data.get("inputMint") != src
            or data.get("outputMint") != dst or data.get("inAmount") != str(raw)):
        raise Unavailable("wrong asset or amount")
    out = _raw(data.get("outAmount"))
    minimum = _raw(data.get("otherAmountThreshold"))
    bps = data.get("slippageBps")
    # The minimum must match reported slippage to within one raw unit.
    if (type(bps) is not int or bps != 74
            or abs(minimum * 10_000 - out * (10_000 - bps)) >= 10_000
            or minimum > out or minimum * 10_000 < out * 9_925):
        raise Unavailable("invalid slippage threshold")
    impact = _impact(data)
    # A mismatch is terminal. The usual _BridgeMismatch retry is deliberately absent.
    _route(c, data, src, dst, raw, out)
    return minimum, impact


def _match_impacts(data):
    # The two provider fields use percentage points and a ratio respectively.
    # A second conflicting estimate must not disappear behind field precedence.
    if "priceImpact" in data and "priceImpactPct" in data:
        primary = _impact({"priceImpact": data["priceImpact"]})
        alternate = _impact({"priceImpactPct": data["priceImpactPct"]})
        if max(primary, alternate) > MAX_SLIPPAGE_PCT:
            raise Unavailable(_impact_text(max(primary, alternate)))
        with localcontext(prec=96):
            points = Decimal(str(data["priceImpact"])).copy_abs()
            ratio = Decimal(data["priceImpactPct"]).copy_abs()
            if points != ratio * 100:
                raise Unavailable("inconsistent price impact")


def _public_headers(headers):
    allowed = {"accept", "host", "user-agent", "accept-encoding", "connection",
               "cache-control", "content-length", "content-type"}
    if not callable(getattr(headers, "items", None)):
        return False
    items = headers.multi_items() if hasattr(headers, "multi_items") else headers.items()
    seen = set()
    for key, value in items:
        if type(key) is not str or type(value) is not str:
            return False
        name = key.lower()
        if (name not in allowed or name in seen or name == "host" and value != "api.jup.ag"
                or name == "content-length" and value != "0"):
            return False
        seen.add(name)
    return True


def _public_client(client):
    params, cookies = getattr(client, "params", None), getattr(client, "cookies", None)
    if (client is None or not callable(getattr(params, "items", None)) or len(params)
            or not callable(getattr(cookies, "items", None)) or len(cookies)
            or client.auth is not None
            or getattr(client, "follow_redirects", None) is not False
            or not _public_headers(client.headers)):
        raise Unavailable("requires public market client")


def _preflight(client, c, usdc):
    if (type(QUOTE) is not str or QUOTE != "https://api.jup.ag/swap/v2/order"
            or type(route_preview.BUILD) is not str
            or route_preview.BUILD != "https://api.jup.ag/swap/v2/build"):
        raise Unavailable("invalid comparison endpoints")
    _public_client(client)
    for endpoint in (QUOTE, route_preview.BUILD):
        prepared = client.build_request("GET", endpoint)
        if (getattr(prepared, "method", None) != "GET" or str(getattr(prepared, "url", "")) != endpoint
                or not _public_headers(getattr(prepared, "headers", None))):
            raise Unavailable("requires public market client")
    if (route_preview.eligible(c, time.time()) is not True
            or route_preview.priced(c, usdc) is not True):
        raise Unavailable("expired market evidence")
    if time.monotonic() < _COOL.get(client, {}).get("api.jup.ag", 0):
        raise Unavailable("on cooldown")


def _current(c, at):
    # Recheck wall bounds after synchronous work. The proof guard additionally
    # verifies elapsed monotonic time since both public observations.
    if (c.contract_safe is not True or c.migration_verified is not True
            or any(type(t) not in (int, float) or not 0 < t <= at <= t + 90
                   for t in (c.observed_at, c.migration_at))):
        raise Unavailable("expired market evidence")


_NS = 1_000_000_000
_GAP_NS = 2_125_000_000


def _stamp():
    wall, tick, mono = time.time_ns(), time.monotonic_ns(), time.monotonic()
    if (type(wall) is not int or wall <= 0 or type(tick) is not int or tick < 0
            or type(mono) not in (int, float) or not 0 <= mono < float("inf")):
        raise Unavailable("invalid quote clock")
    return wall, tick, mono


class _Window:
    """Local ceilings include lock and callback time. The outer batch can end earlier."""
    def __init__(self):
        self.origin = self.last = _stamp()
        self.entry = None
        self.deadline = self.origin[2] + _BATCH_SECONDS

    def sample(self):
        t = _stamp()
        if any(now < prior for now, prior in zip(t, self.last)):
            raise Unavailable("invalid quote clock")
        self.last = t
        if (t[2] >= self.deadline or t[0] >= self.origin[0] + 20*_NS
                or t[1] >= self.origin[1] + 20*_NS):
            raise TimeoutError
        if self.entry is not None and (
                t[2] > self.entry[2]+12 or t[0] > self.entry[0]+12*_NS or t[1] > self.entry[1]+12*_NS):
            raise Unavailable("expired round trip")
        return t

    def spare(self, t, wait):
        # A residual computed from two floats can exceed an exact integer
        # boundary by a fraction of a nanosecond. Round only this scheduling
        # estimate. All actual send and completion bounds remain unrounded.
        wait_ns = round(wait*_NS)
        room = min(self.origin[0]+20*_NS-t[0], self.origin[1]+20*_NS-t[1])
        if wait_ns >= room:
            raise TimeoutError
        if self.entry is not None:
            room = min(room, self.entry[0]+12*_NS-t[0], self.entry[1]+12*_NS-t[1])
            if wait_ns > room:
                raise Unavailable("expired round trip")
        return max(0., room/_NS - wait)


def _wait(pace, t):
    return max(pace.due-t[2], (getattr(pace, "_control_due_ns", 0)-t[1])/_NS,
               (getattr(pace, "_control_wall_due_ns", 0)-t[0])/_NS)


async def _space(pace, window):
    # A single bounded correction after two measured early timer returns.
    # No extension of a clock limit, no busy loop and no extra market read.
    t = window.sample()
    wait = _wait(pace, t)
    if wait <= 0:
        return
    window.spare(t, wait)
    await asyncio.sleep(wait)
    first = window.sample()
    remaining = _wait(pace, first)
    if remaining > 0:
        window.spare(first, remaining)
        await asyncio.sleep(remaining)
        second = window.sample()
        residual = _wait(pace, second)
        if (0 < residual < remaining and first[1] < second[1] and first[2] < second[2]):
            spare = window.spare(second, residual)
            tick = time.get_clock_info("monotonic").resolution
            if type(tick) in (int, float) and 0 < tick < float("inf"):
                padding = min(.016, tick, spare/2)
                await asyncio.sleep(residual + padding)
                window.sample()


async def _leg(client, pace, c, src, dst, raw, *, point, usdc, reference_guard, request, window):
    _preflight(client, c, usdc)
    await _space(pace, window)
    # Build is a local shape preflight only. Never hand it to the transport.
    order = _order_params(c, src, dst, raw)
    build = route_preview.params(point, src, dst, raw)
    if (order["slippageBps"] != "74" or build["slippageBps"] != "75"
            or not point or build["taker"] != point or build["dynamicSwap"] != "false"
            or any(order[k] != build[k] for k in ("inputMint", "outputMint", "amount"))):
        raise Unavailable("invalid comparison parameters")
    _preflight(client, c, usdc)
    _reference_check(reference_guard, c, usdc, window.deadline)
    _public_client(client)
    t = window.sample()
    at = t[0]/_NS
    _current(c, at)
    if t[2] < _COOL.get(client, {}).get("api.jup.ag", 0):
        raise Unavailable("on cooldown")
    if _wait(pace, t) > 0:
        raise Unavailable("reference pacing incomplete")
    if window.entry is None:
        window.entry = t
        pace.reference_until = t[2] + 12
        pace._control_until_ns = t[1] + 12*_NS
    pace.due = t[2] + max(_GAP, _GAP_NS/_NS)
    pace._control_due_ns = t[1] + _GAP_NS
    pace._control_wall_due_ns = t[0] + _GAP_NS
    data = await request(client, "GET", QUOTE, ttl=8, auth=None, params=order)
    window.sample()
    minimum, impact = _order_measure(c, data, src, dst, raw)
    _match_impacts(data)
    if type(impact) not in (float, int) or not 0 <= impact <= 100:
        raise Unavailable("invalid price impact")
    if impact > MAX_SLIPPAGE_PCT:
        raise Unavailable(_impact_text(impact))
    # Require the nominal and guaranteed 3% bounds on both directions.
    observed = Intent(c.mint, c.symbol, "BUY" if src == USDC else "SELL",
                      raw, c.price, c.mint_decimals)
    try:
        validate_route_price(observed, c.mint_decimals, minimum, _raw(data.get("outAmount")),
                             c.price, usdc=usdc, checking_exit=src != USDC)
    except Blocked:
        raise Unavailable("outside the 3% market price limit") from None
    _reference_check(reference_guard, c, usdc, window.deadline)
    window.sample()
    request.__self__.confirm_leg(c, data, src, dst, raw, usdc, minimum, impact)
    window.sample()
    return at, minimum, impact


async def dispatch(client, c: Candidate, plan: Plan, *, method, usdc, reference_guard,
                   request) -> Candidate:
    """One preassigned pair, no retry. The caller must retain the review guard."""
    empty = clear_quote(c, "")
    leg = "entry"
    try:
        window = _Window()
        if (type(method) is not str or method != "Order"
                or not callable(request) or not callable(reference_guard)
                or type(usdc) not in (int, float) or not .995 <= usdc <= 1.005):
            raise Unavailable("invalid comparison preflight")
        if (c.source != "live" or c.contract_safe is not True or c.migration_verified is not True
                or not mint_address(c.mint) or not mint_address(c.pair)
                or c.mint in (USDC, WSOL) or c.pair in (c.mint, USDC, WSOL)
                or c.quote_mint not in (USDC, WSOL) or c.dex_id != "pumpswap"
                or c.token_program not in (TOKEN_PROGRAM, TOKEN_2022)):
            raise Unavailable("unverified route preview market")
        if (not isinstance(plan, Plan) or type(plan.amount) not in (float, int)
                or plan.amount != .50 or not .50 <= plan.amount <= float(MAX_ENTRY)
                or round(plan.amount, 2) != plan.amount):
            raise Unavailable("invalid screening amount")
        units = Decimal(str(plan.amount)) * 1_000_000
        if units != 500000 or units != int(units):
            raise Unavailable("invalid USDC precision")
        pace = _PACING.setdefault(client, _Pace())
        async with asyncio.timeout(_BATCH_SECONDS), pace.lock:
            window.sample()
            _reference_check(reference_guard, c, usdc, window.deadline)
            _preflight(client, c, usdc)
            point = route_preview.placeholder()
            if type(point) is not str or not point:
                raise Unavailable("public preview unavailable")
            shared = dict(point=point, usdc=usdc, reference_guard=reference_guard,
                          request=request, window=window)
            at, tokens, impact = await _leg(client, pace, c, USDC, c.mint, int(units), **shared)
            leg = "exit"
            back_at, back, reverse = await _leg(client, pace, c, c.mint, USDC, tokens, **shared)
            _preflight(client, c, usdc)
            _reference_check(reference_guard, c, usdc, window.deadline)
            finish = window.sample()
            now = finish[0]/_NS
            _current(c, now)
            if not 0 < at <= back_at <= now <= at + 12:
                raise Unavailable("expired round trip")
        return replace(empty, quote_at=at, exit_quote_at=back_at, entry_quote_raw=int(units),
                       tokens_quote_raw=tokens, return_quote_raw=back, impact_pct=max(impact, reverse),
                       quote_pool=c.pair, quote_mint_in_scope=c.mint, quote_status="verified",
                       quote_full=True, quote_usdc_price=usdc)
    except (route_preview.ImpactLimit, Unavailable) as exc:
        why = "no public Jupiter quote (HTTP 400)" if str(exc) == "HTTP 400" else str(exc)
    except TimeoutError:
        why = "quote timed out"
    except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
        why = "malformed quote"
    except Exception:
        why = "quote unavailable"
    return replace(empty, quote_status=f"{leg} {why}")
