"""Indicative Jupiter quotes for a single screening plan. Never assemble a swap.

https://developers.jup.ag/docs/api-reference/swap/order
https://developers.jup.ag/docs/portal/setup
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
from weakref import WeakKeyDictionary

from agents.proof import impact_text as _impact_text
from core.limits import MAX_ENTRY
from core.models import MAX_SLIPPAGE_PCT, Candidate, Plan
from data import route_preview
from data.market_checks import QUOTE, Unavailable, _COOL, _request, mint_address
from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL

_GAP = 2.1  # Keyless traffic is limited to 0.5 requests per second.
_BATCH_SECONDS = 20
_LEG_SECONDS = 4.5  # data.market_checks._request timeout
_SLIP = 74  # Leave one bp for Jupiter's integer rounding. Enforce 75 below.
_RAYDIUM = ("Raydium", "Raydium CLMM", "Raydium CP")
_DEXES = {"raydium": _RAYDIUM, "pumpswap": ("Pump.fun Amm",)}
# /order only honours exclusions. These routing hints from /program-id-to-label
# reduce off-venue responses without a discovery call. Always check every leg.
_EXCLUDE = (
    "1DEX,Aldrin,AlphaQ,Aquifer,Archer,BinaryFi,BisonFi,BisonFi Predict,Bonkswap,Boop.fun,"
    "Byreal,Carrot,Denali,Deriverse,DexLab,Dynamic Bonding Curve,Flint,Flux,FluxBeam,Gavel,"
    "GoonFi V2,Guacswap,Hadron,Heaven,Helium Network,Huma,HumidiFi,Hylo Exchange,Invariant,"
    "JupLend AMM,Jupiter Lend Earn,Jupiter Lend Referral,JupiterRfqV2,Kipseli,M Swap,Manifest,"
    "MemeFun,Mercurial,MetaDAO,Meteora,Meteora DAMM v2,Meteora DLMM,Meteora DLMM Pro,Moonit,"
    "Obsidian,Omnipair,OpenBook V2,Orca V1,Orca V2,PancakeSwap,Penguin,Perena,Perena Star V2,"
    "Perps,Pump.fun,Quantum,Quay,Raydium Launchlab,Riptide,Rise,Saber,Saber (Decimals),Sanctum,"
    "Sanctum Infinity,Sanctum Prop S,Sanctum Reserve V2,Sanctum SOLS,Saros,Saros DLMM,Scale Amm,"
    "Scale Vmm,Scorch,SolFi V2,Solayer,Stabble Stable Swap,Stabble Weighted Swap,Stableswap,"
    "StepN,TaurusFi,TesseraV,The Fantastical Finance Factory,The Fantastical Finance Factory Vault,"
    "Token Swap,Trench,Trends,VaultLiquidUnstake,Virtuals,Voltr,WhaleStreet,Whirlpool,XOrca,"
    "ZeroFi,send.fun AMM,send.fun Launchpad"
)


@dataclass
class _Pace:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    due: float = 0
    next_alternate: float = 0


_PACING: WeakKeyDictionary = WeakKeyDictionary()


class _BridgeMismatch(Unavailable):
    """A rejected bridge on an otherwise consistent PumpSwap quote."""

    def __init__(self, reason: str, *, clmm_detour: bool):
        super().__init__(reason)
        self.clmm_detour = clmm_detour


async def public_leads(client, fetch, url, *, max_age):
    """Yield to the actual Jupiter quote queue and respect shared cooldowns."""
    from data.jupiter_leads import URL

    host = "api.jup.ag"
    if (url != URL or client.params or client.auth is not None
            or any(h in client.headers for h in ("authorization", "x-api-key", "cookie"))
            or "cookie" in client.build_request("GET", URL).headers):
        return None, None, "public scanner only"
    pace = _PACING.setdefault(client, _Pace())
    shared = _COOL.setdefault(client, {})
    if pace.lock.locked() or max(pace.due, shared.get(host, 0)) > time.monotonic():
        return None, None, "busy"
    async with pace.lock:
        pace.due = time.monotonic() + _GAP
        payload, at, status = await fetch(url, max_age=max_age)
        if status in {"HTTP 418", "HTTP 429", "HTTP 401", "HTTP 403", "HTTP 451"}:
            until = time.monotonic() + (60 if status == "HTTP 429" else 600)
            shared[host] = max(shared.get(host, 0), until)
        return payload, at, status


def _raw(value) -> int:
    if not (type(value) is str and 0 < len(value) <= 20 and value.isascii()
            and value.isdecimal() and value[0] != "0" and int(value) < 2**64):
        raise Unavailable("invalid quote amount")
    return int(value)


def _impact(data: dict) -> float:
    # Swap V2 priceImpact is signed percentage points. Only the deprecated
    # priceImpactPct string is a decimal fraction.
    value = data.get("priceImpact")
    if "priceImpact" not in data:
        ratio = data.get("priceImpactPct")
        if (type(ratio) is not str or not 0 < len(ratio) <= 40
                or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", ratio)):
            raise Unavailable("missing price impact")
        with localcontext(prec=48):
            exact = Decimal(ratio).copy_abs() * 100
            value = exact
    if type(value) is Decimal:
        if not value.is_finite() or value.copy_abs() > 100:
            raise Unavailable("invalid price impact")
        exact = value.copy_abs()
        value = float(exact)
        if exact > Decimal(str(MAX_SLIPPAGE_PCT)) and value <= MAX_SLIPPAGE_PCT:
            raise Unavailable(_impact_text(exact))
    if type(value) not in (float, int) or not -100 <= value <= 100:
        raise Unavailable("invalid price impact")
    return abs(float(value))


def _reject_split_detour(c: Candidate, items: list, other: str, raw: int, out: int,
                         fee: int, asset: str | None) -> None:
    """Classify a four-leg *rejection* for the single spare quote attempt.

    Jupiter may split USDC into a direct SOL branch and another via a
    third asset. Resolve both branches and the one audited token hop.
    The detour always fails, even if its amounts reconcile exactly.
    """
    issue = "unsupported intermediate asset"
    if not mint_address(other) or other in (c.mint, c.pair, USDC, WSOL):
        raise Unavailable(issue)
    edges = ((USDC, WSOL), (USDC, other), (other, WSOL), (WSOL, c.mint))
    amounts = []
    pools = set()
    for i, (leg, edge) in enumerate(zip(items, edges, strict=True)):
        info = leg["swapInfo"]
        pool, bps = info["ammKey"], leg["bps"]
        if ((info["inputMint"], info["outputMint"]) != edge
                or type(bps) is not int or not 0 < bps <= 10_000
                or (i >= 2 and bps != 10_000) or leg.get("candidateSwaps") not in (None, [])):
            raise Unavailable(issue)
        if i == 3:
            if pool != c.pair or info["label"] != "Pump.fun Amm":
                raise Unavailable("route misses audited pool")
        elif (info["label"] != "Raydium CLMM" or not mint_address(pool)
              or pool in (c.pair, c.mint, USDC, WSOL, other) or pool in pools):
            raise Unavailable(issue)
        pools.add(pool)
        amounts.append((_raw(info["inAmount"]), _raw(info["outAmount"]), bps))
    direct, branch, join, token = amounts
    debit = direct[0] + branch[0]
    charged_in = debit != raw
    if (charged_in and (asset != USDC or debit != raw - raw * fee // 10_000)
            or direct[2] + branch[2] != 10_000
            or any(abs(n * 10_000 - b * debit) > 10_000 for n, _, b in (direct, branch))
            or branch[1] != join[0] or direct[1] + join[1] != token[0]
            or out != (token[1] if charged_in else token[1] - token[1] * fee // 10_000)):
        raise Unavailable("partial or inconsistent route")
    raise _BridgeMismatch(issue, clmm_detour=True)


def _route(c: Candidate, data: dict, src: str, dst: str, raw: int, out: int) -> None:
    items = data.get("routePlan")
    if not isinstance(items, list) or not 1 <= len(items) <= 6:
        raise Unavailable("missing or unsupported route")
    # A split is allowed only on the USDC/WSOL bridge. The entire candidate
    # amount must use one pool, in the required direction, on the audited DEX.
    path = (src, WSOL, dst) if c.quote_mint == WSOL else (src, dst)
    bridge_issue = ""
    extra = {step["swapInfo"][key] for step in items
             for key in ("inputMint", "outputMint") if step["swapInfo"][key] not in path}
    split_detour = (len(extra) == 1 and len(items) == 4 and src == USDC and dst == c.mint
                    and c.dex_id == "pumpswap" and c.quote_mint == WSOL)
    if extra and not split_detour:
        # A rejected three-hop route is never evidence. Check its accounting
        # and candidate pool solely to distinguish a routing hint problem
        # from a malformed reply or an unaudited pool. Only retry a simple
        # USDC <-> other <-> WSOL bridge with a different venue filter.
        bridge_issue = "unsupported intermediate asset"
        if (c.dex_id != "pumpswap" or c.quote_mint != WSOL or len(extra) != 1
                or len(items) != 3):
            raise Unavailable(bridge_issue)
        other = next(iter(extra))
        path = (src, other, WSOL, dst) if src == USDC else (src, WSOL, other, dst)
        if (not mint_address(other) or other == c.pair
                or any((s["swapInfo"]["inputMint"], s["swapInfo"]["outputMint"]) != edge
                       for s, edge in zip(items, zip(path, path[1:])))):
            raise Unavailable(bridge_issue)
    fee = data.get("feeBps", 0)
    asset = data.get("feeMint")
    platform = data.get("platformFee")
    if (type(fee) is not int or not 0 <= fee < 10_000 or (fee and asset not in (src, dst))
            or (platform is not None and (not isinstance(platform, dict)
                or type(platform.get("feeBps")) is not int or platform["feeBps"] != fee
                or platform.get("feeMint", asset) != asset))):
        raise Unavailable("invalid platform fee")
    if split_detour:
        _reject_split_detour(c, items, next(iter(extra)), raw, out, fee, asset)
        raise Unavailable("unsupported intermediate asset")  # never promote the rejected branch
    debit, charged_in = raw, False
    index = 0
    for start, end in zip(path, path[1:]):
        audited = c.mint in (start, end)
        portions = []
        credit = 0
        while index < len(items):
            step = items[index]
            info, bps = step["swapInfo"], step["bps"]
            if (info["inputMint"], info["outputMint"]) != (start, end):
                break
            if (type(bps) is not int or not 0 < bps <= 10_000
                    or step.get("candidateSwaps") not in (None, [])):
                raise Unavailable("unsupported route split")
            pool, label = info["ammKey"], info["label"]
            if audited:
                if portions or pool != c.pair or label not in _DEXES[c.dex_id]:
                    raise Unavailable("route misses audited pool")
            elif not mint_address(pool) or pool == c.pair or pool in path:
                raise Unavailable("unsupported SOL bridge")
            elif label not in _RAYDIUM:
                if c.dex_id != "pumpswap" or label != "Pump.fun Amm":
                    raise Unavailable("unsupported SOL bridge")
                bridge_issue = "unsupported SOL bridge"
            portions.append((_raw(info["inAmount"]), bps))
            credit += _raw(info["outAmount"])
            index += 1
        routed = sum(n for n, _ in portions)
        # Metis can quote the gross input through every hop and subtract the
        # fee from gross output, even when feeMint is the input. Accept a
        # reduced first hop only for an exact input fee. Never net it twice.
        if start == src and routed != raw and asset == src:
            debit = raw - raw * fee // 10_000
            charged_in = True
        if (not 0 < credit < 2**64 or routed != debit
                or sum(b for _, b in portions) != 10_000
                or any(abs(n * 10_000 - b * debit) > (len(portions) - 1) * 10_000
                       for n, b in portions)):
            raise Unavailable("partial or inconsistent route")
        debit = credit
    net = debit if charged_in else debit - debit * fee // 10_000
    if index != len(items) or net != out:
        raise Unavailable("inconsistent route output")
    if bridge_issue:
        # A CLMM-only detour is evidence about the venue filter, never a
        # usable quote. The v4 bridge was not used on either rejected hop.
        clmm_detour = bool(extra and src == USDC and all(
            s["swapInfo"]["label"] == "Raydium CLMM" for s in items[:2]))
        raise _BridgeMismatch(bridge_issue, clmm_detour=clmm_detour)


async def _leg(client, pace: _Pace, c: Candidate, src: str, dst: str, raw: int,
               *, plan: Plan, deadline: float, entry: tuple[float, float] | None = None,
               alternate: str = "", narrow_bridge: bool = False, preview_point: str = "",
               usdc: float | None = None):
    if time.monotonic() < _COOL.get(client, {}).get("api.jup.ag", 0):
        raise Unavailable("on cooldown")
    wait = pace.due - time.monotonic()
    if wait > 0:
        await asyncio.sleep(wait)
    endpoint = route_preview.BUILD if preview_point else QUOTE
    if (client.params or client.auth is not None
            or any(h in client.headers for h in ("authorization", "x-api-key", "cookie"))
            or "cookie" in client.build_request("GET", endpoint).headers):
        raise Unavailable("requires public market client")
    pace.due = time.monotonic() + _GAP
    at = time.time()
    if preview_point:
        if not route_preview.eligible(c, at):
            raise Unavailable("expired market evidence")
        # One request per side, under the same lock, deadline and cooldown
        # as /order. Never retry a refusal on another endpoint.
        data = await _request(client, "GET", endpoint, ttl=8, auth=None,
                              params=route_preview.params(preview_point, src, dst, raw))
        # Bind the full path and amount before interpreting any price claim.
        # The independent instruction decoder then checks account bindings.
        _route(c, data, src, dst, raw, _raw(data.get("outAmount")))
        minimum, impact = route_preview.measure(data, preview_point, c, src, dst, raw, usdc=usdc)
        return at, minimum, impact
    # USDC -> SOL liquidity can split between Raydium v4 and CLMM. On
    # the way back CLMM often adds a third asset. These are only hints.
    # _route still checks both directions and the exact audited pool.
    exclude = _EXCLUDE
    # For a deep canonical SOL pool at the upper ticket, try a v4 buy
    # and CLMM sale. Some v4 sales and CLMM buys detour via a third mint.
    # No hint can replace validation of the actual returned route.
    hint = alternate
    if narrow_bridge and not hint and c.dex_id == "pumpswap" and c.quote_mint == WSOL:
        hint = "v4" if src == USDC else "clmm"
    if hint == "v4":
        exclude += ",Raydium CLMM,Raydium CP"
    elif hint == "clmm":
        exclude += ",Raydium,Raydium CP"
    elif hint:
        # Other mismatches keep the CP fallback. Jupiter can still pick
        # PumpSwap for the bridge. Reject it again on either attempt.
        exclude += ",Raydium,Raydium CLMM"
    elif c.dex_id == "pumpswap" and c.quote_mint == USDC:
        # No bridge is needed. Exclude bridge venues in both directions.
        # Jupiter can ignore hints, so the exact pool check still applies.
        exclude += "," + ",".join(_RAYDIUM)
    elif c.dex_id == "pumpswap" and c.quote_mint == WSOL:
        exclude += ",Raydium CP" if src == USDC else ",Raydium CLMM,Raydium CP"
    elif c.dex_id == "raydium":
        exclude += ",Pump.fun Amm"
    data = await _request(client, "GET", QUOTE, ttl=8, auth=None, params={
        "inputMint": src, "outputMint": dst, "amount": str(raw), "slippageBps": str(_SLIP),
        "excludeRouters": "jupiterz,dflow,okx", "excludeDexes": exclude,
    })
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
    if (type(bps) is not int or not 0 <= bps <= 75
            or abs(minimum * 10_000 - out * (10_000 - bps)) >= 10_000
            or minimum > out or minimum * 10_000 < out * 9_925):
        raise Unavailable("invalid slippage threshold")
    impact = _impact(data)
    try:
        _route(c, data, src, dst, raw, out)
    except _BridgeMismatch as exc:
        # A single extra public request per client per batch, under the
        # existing pacing lock and timeouts. Never retry a risk failure,
        # rate limit, provider error or malformed response.
        now = time.monotonic()
        start = max(now, pace.due)
        if impact > MAX_SLIPPAGE_PCT:
            raise Unavailable(f"{exc} · {_impact_text(impact)}") from None
        if (alternate or now < pace.next_alternate
                or start + (2 if entry is None else 1) * _LEG_SECONDS > deadline):
            raise
        if entry is not None:
            entry_at, entry_impact = entry
            gas = plan.gas_usd
            latest_age = 12 - (start - now) - _LEG_SECONDS
            # Avoid a retry when this return already fails the same 5%
            # after-fee test as agents.proof.route_risk. The fresh return
            # goes through the voters' full checks independently.
            if (entry_impact > MAX_SLIPPAGE_PCT or not 0 <= time.time() - entry_at <= latest_age
                    or type(gas) not in (float, int) or not 0 <= gas <= .10
                    or Decimal(minimum) < (Decimal(str(plan.amount)) * Decimal(".95")
                                            + 2 * Decimal(str(gas))) * 1_000_000):
                raise
        pace.next_alternate = now + _BATCH_SECONDS
        retry = "v4" if exc.clmm_detour else "cp"
        if narrow_bridge:
            retry = "clmm" if src == USDC else "v4"
        return await _leg(client, pace, c, src, dst, raw, plan=plan, deadline=deadline,
                          entry=entry, alternate=retry)
    return at, minimum, impact


def clear_quote(c: Candidate, reason: str) -> Candidate:
    """Remove both legs together so a failed refresh never leaves reusable data."""
    return replace(c, quote_at=None, exit_quote_at=None, entry_quote_raw=None,
                   tokens_quote_raw=None, return_quote_raw=None, impact_pct=None,
                   quote_pool="", quote_mint_in_scope="", quote_full=False,
                   quote_usdc_price=None, quote_status=reason)


def check_preview_rate(c: Candidate, rate: float | None) -> Candidate:
    """A change during voting invalidates even an unchanged ticket size."""
    if c.quote_usdc_price is not None and (
            not route_preview.priced(c, rate) or rate != c.quote_usdc_price):
        return clear_quote(c, "USDC price changed during voting. Fresh quotes needed")
    return c


async def enrich_quotes(client, c: Candidate, plan: Plan, *, narrow_bridge=False,
                        preview=False, usdc: float | None = None) -> Candidate:
    """Quote the screening amount, then the full minimum received, in raw units.

    The return is the exit minimum before network costs or account rent.
    A failed refresh clears both legs. No stale or partial quotes are usable.
    """
    empty = clear_quote(c, "")
    if (c.source != "live" or not mint_address(c.mint) or not mint_address(c.pair)
            or c.mint in (USDC, WSOL) or c.pair in (c.mint, USDC, WSOL)):
        return replace(empty, quote_status="missing live token or pool")
    if (c.quote_mint not in (USDC, WSOL) or c.dex_id not in ("raydium", "pumpswap")
            or c.token_program not in ("", TOKEN_PROGRAM, TOKEN_2022)
            or (c.token_program == TOKEN_2022 and c.dex_id != "pumpswap")):
        return replace(empty, quote_status="unsupported venue or quote asset")
    if (not isinstance(plan, Plan) or type(plan.amount) not in (float, int)
            or not 0 < plan.amount <= float(MAX_ENTRY)):
        return replace(empty, quote_status="invalid screening amount")
    units = Decimal(str(plan.amount)) * 1_000_000
    if units != int(units):
        return replace(empty, quote_status="invalid USDC precision")
    narrow_bridge = narrow_bridge is True and c.dex_id == "pumpswap" and c.quote_mint == WSOL
    leg = "entry"
    try:
        pace = _PACING.setdefault(client, _Pace())
        # Keep both legs together even when three candidates arrive at once.
        deadline = time.monotonic() + _BATCH_SECONDS
        async with asyncio.timeout(_BATCH_SECONDS), pace.lock:
            if preview and (preview is not True or not route_preview.eligible(c, time.time())):
                raise Unavailable("unverified route preview market")
            if preview and not route_preview.priced(c, usdc):
                raise Unavailable("preview missing verified units or USD prices")
            point = route_preview.placeholder() if preview else ""
            at, tokens, impact = await _leg(client, pace, c, USDC, c.mint, int(units),
                                           plan=plan, deadline=deadline, narrow_bridge=narrow_bridge,
                                           preview_point=point, usdc=usdc)
            # Both legs must meet the cap. Once the validated buy fails it,
            # a return quote cannot help. Never publish a partial round trip.
            if impact > MAX_SLIPPAGE_PCT:
                return replace(empty, quote_status=(
                    _impact_text(impact) + " on entry · exit quote skipped"))
            leg = "exit"
            back_at, back, reverse_impact = await _leg(client, pace, c, c.mint, USDC, tokens,
                                                       plan=plan, deadline=deadline,
                                                       entry=(at, impact), narrow_bridge=narrow_bridge,
                                                       preview_point=point, usdc=usdc)
            now = time.time()
            if not at <= back_at <= now <= at + 12:
                raise Unavailable("expired round trip")
            if point and not route_preview.eligible(c, now):
                raise Unavailable("expired market evidence")
        return replace(empty, quote_at=at, exit_quote_at=back_at, entry_quote_raw=int(units),
                       tokens_quote_raw=tokens, return_quote_raw=back,
                       impact_pct=max(impact, reverse_impact), quote_pool=c.pair,
                       quote_mint_in_scope=c.mint, quote_status="verified", quote_full=True,
                       quote_usdc_price=usdc if point else None)
    except route_preview.ImpactLimit as exc:
        suffix = " on entry · exit quote skipped" if leg == "entry" else " on exit"
        return replace(empty, quote_status=f"{exc}{suffix}")
    except Unavailable as exc:
        why = "no public Jupiter quote (HTTP 400)" if str(exc) == "HTTP 400" else str(exc)
        return replace(empty, quote_status=f"{leg} {why}")
    except TimeoutError:
        return replace(empty, quote_status=f"{leg} quote timed out")
    except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
        return replace(empty, quote_status=f"{leg} malformed quote")
