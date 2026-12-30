"""Unsigned route previews for verified PumpSwap markets paired with SOL or USDC.

Jupiter /order ignores positive DEX lists. /build can mirror the wallet's
routing constraints. Give it an unrelated random public point so the
response has neither the user's address nor any signing capability. Decode
and discard the instructions. Only measurements leave the quote reader.
"""
from __future__ import annotations

import os
import re
from decimal import Decimal, localcontext

from solders.pubkey import Pubkey

from agents.common import number
from agents.proof import impact_text, migration_problem
from core.models import Candidate, MAX_SLIPPAGE_PCT
from data.market_checks import Unavailable
from data.migration import canonical_pump_address
from live.routes import DEXES, parse_build
from live.tokens import TOKEN_PROGRAM, TOKEN_2022, USDC, WSOL

BUILD = "https://api.jup.ag/swap/v2/build"
SLIP = 75  # The wallet independently requests and checks its own pair.


def eligible(c: Candidate, now: float) -> bool:
    return (c.source == "live" and c.dex_id == "pumpswap" and c.quote_mint in (WSOL, USDC)
            and not migration_problem(c, now) and canonical_pump_address(c) is True
            and ((c.token_program == TOKEN_2022 and c.mint_check == "verified · restricted routes")
                 or (c.token_program == TOKEN_PROGRAM and c.mint_check == "verified")))


def placeholder() -> str:
    """A fresh public point per pair. No secret key is generated or used."""
    for _ in range(32):
        point = Pubkey.from_bytes(os.urandom(32))
        if point.is_on_curve() and bytes(point) != bytes(32):
            return str(point)
    raise Unavailable("public preview unavailable")


def params(point: str, src: str, dst: str, raw: int) -> dict[str, str]:
    # Keep an independent parity test against live.exchange.route_for.
    return {"inputMint": src, "outputMint": dst, "amount": str(raw), "taker": point,
            "slippageBps": str(SLIP), "maxAccounts": "36", "dynamicSwap": "false",
            "transactionVersion": "0", "wrapAndUnwrapSol": "false", "dexes": DEXES}


class ImpactLimit(Unavailable):
    """An exact over-limit V2 /build measurement. No route can be returned."""


def priced(c: Candidate, usdc: float | None) -> bool:
    return (type(c.mint_decimals) is int and 0 <= c.mint_decimals <= 18
            and number(c.price, 1e-20) and number(usdc, .995, 1.005))


def measure(data: dict, point: str, c: Candidate, src: str, dst: str, raw: int,
            *, usdc: float | None) -> tuple[int, float]:
    """Require the exact audited hop, wire amounts, account bindings and mint program."""
    if (not isinstance(data, dict) or data.get("inputMint") != src or data.get("outputMint") != dst
            or data.get("inAmount") != str(raw) or (src, dst) not in ((USDC, c.mint), (c.mint, USDC))
            or data.get("swapMode") != "ExactIn" or any(key in data for key in (
                "transaction", "swapTransaction", "taker", "receiver", "payer", "error", "errorCode"))):
        raise Unavailable("invalid route preview")
    ratio = data.get("priceImpactPct")
    if (type(ratio) is not str or not 0 < len(ratio) <= 36
            or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", ratio)):
        raise Unavailable("invalid price impact")
    with localcontext(prec=48):
        percent = Decimal(ratio).copy_abs() * 100
        if percent > 100:
            raise Unavailable("invalid price impact")
        if percent > Decimal(str(MAX_SLIPPAGE_PCT)):
            # Do not classify the route as verified if the decoder would
            # refuse the impact. Exclude this report from repeat penalties.
            raise ImpactLimit("Jupiter estimate · " + impact_text(percent))
    try:
        decoded = parse_build(data, point, src, dst, raw, SLIP, token_program=c.token_program)
    except (ValueError, OverflowError) as exc:
        # Nothing from the provider's error body or instruction bytes reaches the UI.
        raise Unavailable("unsupported or inconsistent route preview") from exc
    if decoded.candidate_pools != {c.pair}:
        raise Unavailable("route misses audited pool")
    # A direct preview must not pick up a bridge or a split path. Check
    # the decoded steps independently of the public route-plan filter.
    if c.quote_mint == USDC:
        if len(decoded.plan) != 1:
            raise Unavailable("expected a direct USDC route")
        step = decoded.plan[0]
        if ((step.label, step.pool, step.src, step.dst, step.bps)
                != ("Pump.fun Amm", c.pair, src, dst, 10_000)):
            raise Unavailable("expected a direct USDC route")
    # Price both the quoted output and the guaranteed minimum at the
    # scanner's observed mark. Only the wallet can reprice a fresh order.
    # Keeping the calculation local avoids sending rates or accounts to Jupiter.
    from live.admission import Blocked, Intent, validate_route_price
    if not priced(c, usdc):
        raise Unavailable("preview missing verified units or USD prices")
    side = "BUY" if src == USDC else "SELL"
    observed = Intent(c.mint, c.symbol, side, raw, c.price, c.mint_decimals)
    try:
        validate_route_price(observed, c.mint_decimals, decoded.minimum, decoded.out_amount,
                             c.price, usdc=usdc, checking_exit=src != USDC)
    except Blocked:
        raise Unavailable("preview outside the 3% market price limit") from None
    return decoded.minimum, float(percent)
