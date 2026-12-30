"""Keyless market observations and narrow, unsigned Jupiter swap preparation."""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from decimal import Decimal
from email.utils import parsedate_to_datetime

import httpx

from agents.common import fresh, number
from live.admission import Blocked, Intent, check_debit, require, validate_route_price
from live.preflight import RENT_CAP, Prepared, preflight
from live.provider_notice import refusal, exit_refusal
from live.routes import DEXES, WSOL, Route, parse_build
from live.rpc import ata
from live.tokens import PROGRAMS, TOKEN_PROGRAM, USDC, MintInfo, ata_size

BUILD = "https://api.jup.ag/swap/v2/build"
KRAKEN = "https://api.kraken.com/0/public/Ticker"
SLIPPAGE = 75  # basis points, <= 1% entry tolerance
MAX_BODY = 250_000


def _unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "Duplicate market response fields")
    return d


async def _get(client, url, params, age):
    try:
        async with asyncio.timeout(6):
            async with client.stream("GET", url, params=params, follow_redirects=False,
                                     headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"},
                                     timeout=5) as response:
                if response.status_code != 200:
                    service = "Jupiter" if url == BUILD else "Kraken" if url == KRAKEN else None
                    raise Blocked(refusal(service, response.status_code))
                require(response.headers.get("content-encoding", "identity") == "identity"
                        and 0 <= int(response.headers.get("content-length", 0)) <= MAX_BODY
                        and 0 <= int(response.headers.get("age", 0)) <= age, "Market response unavailable")
                at = parsedate_to_datetime(response.headers["date"]).timestamp()
                require(-5 <= time.time() - at <= age, "Stale market response")
                data = bytearray()
                async for chunk in response.aiter_bytes(16384):
                    require(len(data) + len(chunk) <= MAX_BODY, "Oversized market response")
                    data.extend(chunk)
        return json.loads(data, object_pairs_hook=_unique)
    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, TimeoutError, RecursionError):
        raise Blocked("Market provider unavailable or response malformed") from None


async def reference_prices(client) -> tuple[float, float]:
    data = await _get(client, KRAKEN, {"pair": "SOLUSD,USDCUSD"}, 30)
    try:
        require(data["error"] == [], "USD settlement price unavailable")
        closes = [data["result"][p]["c"] for p in ("SOLUSD", "USDCUSD")]
        require(all(isinstance(v, list) and v and isinstance(v[0], str)
                    and re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,20})?", v[0]) for v in closes),
                "Missing USD ticker values")
        sol, usdc = (float(v[0]) for v in closes)
    except (TypeError, KeyError, IndexError, ValueError, OverflowError):
        raise Blocked("Malformed USD settlement prices") from None
    require(number(sol, .01, 100_000) and number(usdc, .995, 1.005),
            "SOL price unavailable or USDC outside the USD tolerance")
    return sol, usdc


async def measure_rent(rpc, program: str) -> int:
    """Reserve both a candidate account and a possible wrapped SOL bridge.

    Only fixed byte counts are sent. The later preflight independently prices
    the actual account creations and verifies the simulated wallet movements.
    """
    require(program in PROGRAMS, "Unsupported token account type")
    sizes = (ata_size(TOKEN_PROGRAM), ata_size(program))
    amounts = {}
    async with asyncio.timeout(6):
        for size in sorted(set(sizes)):
            value = await rpc.call("getMinimumBalanceForRentExemption",
                                   [size, {"commitment": "confirmed"}])
            require(type(value) is int and 0 < value <= RENT_CAP, "Invalid token account cost")
            amounts[size] = value
    reserve = sum(amounts[n] for n in sizes)
    require(amounts[sizes[0]] <= amounts[sizes[1]] and reserve <= RENT_CAP,
            "Account cost outside supported limits")
    return reserve


_BUILD_REASONS = {
    "Invalid slippage threshold": "The minimum output did not match the slippage limit.",
    "Quote does not match the order": "The quote did not match the requested order.",
    "Order differs from encoded Jupiter instruction": "The swap did not match the order.",
    "Unsupported Jupiter swap venue or version": "Unsupported venue or route version.",
    "Unsupported venue": "Unsupported venue.",
    "Only exact-input route_v2 instructions are supported": "Unsupported route format.",
    "Token-2022 requires a supported non-shared route": "Unsupported shared Token-2022 route.",
    "Unsupported Token-2022 venue or instruction": "Unsupported Token-2022 swap format.",
    "Token-2022 requires a single candidate leg": "Unsupported split Token-2022 route.",
    "Closing a Pump account is not allowed": "The route tried to close an account.",
    "Unexpected token account setup": "Unexpected token account setup.",
    "Only idempotent ATA creation allowed": "Unsupported token account setup.",
    "Unexpected account or privileges in Jupiter route": "The route failed account checks.",
    "Extra Jupiter instructions refused": "Unexpected extra instructions.",
    "Inconsistent route plan amounts": "The route amounts did not match.",
    "Split amounts do not match the encoded basis points": "The split amounts did not match.",
    "Malformed Jupiter build": "Malformed response.",
}


def _route_notice(src, exc, payload, *, checking_exit=False):
    """Only return fixed local phrases. Never log payloads or print exception text."""
    direction = "Buy" if src == USDC else "Sell"
    key = exc.args[0] if len(exc.args) == 1 and type(exc.args[0]) is str else ""
    detail = _BUILD_REASONS.get(key, "Unsupported or inconsistent route.")
    if key == "Invalid or excessive price impact":
        # Only distinguish a numeric excess from an unreadable estimate after
        # the decoder rejected it. This code cannot authorize an instruction.
        raw = payload.get("priceImpactPct") if type(payload) is dict else None
        over = (type(raw) is str and 0 < len(raw) <= 36
                and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", raw)
                and Decimal(raw).copy_abs() > Decimal("0.01"))
        detail = "Estimated impact above 1%." if over else "Invalid price impact estimate."
    if checking_exit:
        return "Buy blocked. Exit quote failed. " + detail
    return direction + " route blocked. " + detail


async def route_for(client, owner, m_in, m_out, amount, *, token_program=TOKEN_PROGRAM,
                    checking_exit=False):
    params = {
        "inputMint": m_in, "outputMint": m_out, "amount": str(amount), "taker": owner,
        "slippageBps": str(SLIPPAGE), "maxAccounts": "36", "dynamicSwap": "false",
        "transactionVersion": "0", "wrapAndUnwrapSol": "false", "dexes": DEXES,
    }
    try:
        payload = await _get(client, BUILD, params, age=10)
    except Blocked as exc:
        if not checking_exit:
            raise
        key = exc.args[0] if len(exc.args) == 1 and type(exc.args[0]) is str else ""
        why = {
            "Market provider refused this request": "The provider refused the exit quote.",
            "Stale market response": "The exit quote expired.",
        }.get(key, exit_refusal(key))
        raise Blocked("Buy blocked. " + why) from None
    try:
        return parse_build(payload, owner, m_in, m_out, amount, SLIPPAGE, token_program=token_program)
    except ValueError as exc:
        raise Blocked(_route_notice(m_in, exc, payload, checking_exit=checking_exit)) from None


@dataclass(frozen=True)
class Checked:
    prepared: Prepared
    minimum: int
    decimals: int
    started: float
    reference: float
    order: Intent
    reference_at: float
    token_program: str = TOKEN_PROGRAM
    # Quoted minimum in USDC atomic units for selling the entry's minimum
    # output at quote time. Exits never depend on a new buy quote.
    reverse_minimum: int | None = None
    # Preserve the source USD mark for trigger boundaries. The USDC conversion
    # in reference is not reversible at every floating-point price.
    reference_usd: float | None = None


def _check_return_accounts(owner: str, balances: dict, forward: Route, reverse: Route):
    """Never assume a second account creation can be paid for on the way out.

    The decoder permits only USDC and owner WSOL setup on a return. The buy
    already spends the USDC account and cannot close it. A non-shared bridge
    also writes the owner's WSOL account, even if Jupiter omitted its setup.
    The buy simulation below independently verifies existing and created ATAs.
    """
    wrapped = ata(owner, WSOL)
    if not any(a.is_writable and str(a.pubkey) == wrapped for a in reverse.swap.accounts):
        return
    tokens = balances.get("tokens")
    quarantine = balances.get("quarantined", {})
    require(type(tokens) is dict and type(quarantine) is dict
            and wrapped not in quarantine and WSOL not in quarantine.values(),
            "Cannot verify the return route's wrapped SOL account")
    if WSOL in tokens:
        account = tokens[WSOL]
        require(type(account) is dict and account.get("account") == wrapped
                and account.get("program", TOKEN_PROGRAM) == TOKEN_PROGRAM
                and type(account.get("decimals")) is int and account["decimals"] == 9
                and type(account.get("raw")) is int and 0 <= account["raw"] < 2**64,
                "Invalid wrapped SOL account for the return route")
        return
    require(any(str(ix.accounts[1].pubkey) == wrapped for ix in forward.setup)
            and any(a.is_writable and str(a.pubkey) == wrapped for a in forward.swap.accounts),
            "Return route requires unbudgeted wrapped SOL account rent")


async def check_order(client, rpc, feeds, book, order: Intent, balances: dict, usdc: float) -> Checked:
    """Reject a route unless the swap and resulting account changes can be verified."""
    require(order.mint not in (USDC, WSOL, book.owner) and number(usdc, .995, 1.005),
            "Unsupported asset or USDC rate")
    started = time.time()
    if order.buy:
        require(isinstance(order.audited_pool, str) and order.audited_pool
                and fresh(order.observed_at, started, 90), "Missing or stale entry evidence")
    src, dst = order.pair
    async with asyncio.timeout(22):
        info = await rpc.mint_info(order.mint, min_slot=balances["slot"])
        require(type(info) is MintInfo and info.program in PROGRAMS
                and type(info.decimals) is int and 0 <= info.decimals <= 18
                and type(info.supply) is int and 0 < info.supply < 2**64
                and (order.decimals is None or order.decimals == info.decimals),
                "Token units or mint controls changed")
        expected = order.token_program
        require(type(expected) is str and (expected or TOKEN_PROGRAM) == info.program,
                "Token program differs from approval")
        decimals = info.decimals
        route, quotes = await asyncio.gather(
            route_for(client, book.owner, src, dst, order.raw, token_program=info.program),
            feeds.reprice([order.mint], entry=True) if order.buy else feeds.reprice([order.mint]))
        require(route.token_program == info.program, "Route uses the wrong token program")
        require(quotes.source == "live" and fresh(quotes.quote_times.get(order.mint), time.time(), 30)
                and number(quotes.depths.get(order.mint), 25_000 if order.buy else 1)
                and number(quotes.marks.get(order.mint), 1e-20), "Missing independent price or depth")
        spot_usd = quotes.marks[order.mint]
        validate_route_price(order, decimals, route.minimum, route.out_amount, spot_usd, usdc=usdc)
        reference = spot_usd / usdc  # Checked.reference is USDC per whole token.
        reverse_minimum = None
        if order.buy:
            # LP lock and liquidity were approved for this pool only. A new
            # highest-liquidity pool must go through a new ballot first.
            require(quotes.pairs.get(order.mint) == order.audited_pool,
                    "Entry quote did not match the approved pool.")
            require(quotes.quote_times[order.mint] >= order.observed_at,
                    "Entry quote was older than the price used for the vote.")
            require(route.candidate_pools == {order.audited_pool},
                    "Entry route uses an unaudited pool")
            # A compatible exit quote does not guarantee future liquidity.
            reverse = await route_for(client, book.owner, dst, src, route.minimum,
                                      token_program=info.program, checking_exit=True)
            require(reverse.token_program == info.program
                    and reverse.candidate_pools == {order.audited_pool},
                    "Return quote uses an unaudited pool")
            _check_return_accounts(book.owner, balances, route, reverse)
            reverse_minimum = reverse.minimum
            require(type(reverse_minimum) is int and 0 < reverse_minimum < 2**64
                    and Decimal(reverse_minimum) >= Decimal(order.raw) * Decimal(".95"),
                    "Immediate return route unavailable or too expensive")
            # An otherwise affordable round trip can still fail the independent
            # sell-side price band. Check exactly the guaranteed buy output.
            sale = Intent(order.mint, order.symbol, "SELL", route.minimum, spot_usd, decimals)
            validate_route_price(sale, decimals, reverse_minimum, reverse.out_amount, spot_usd,
                                 usdc=usdc, checking_exit=True)
        prepared = await preflight(rpc, book.owner, route, balances, src, dst, order.raw,
                                   mint_info=info)
        require(fresh(started, time.time(), 20)
                and fresh(quotes.quote_times.get(order.mint), time.time(), 30), "Quote expired")
        # Reapply the return threshold now that actual network costs are known.
        check_debit(book, order, decimals, route.minimum, prepared.fee, prepared.rent, usdc,
                    reverse_minimum=reverse_minimum)
        return Checked(prepared, route.minimum, decimals, started, reference, order,
                       quotes.quote_times[order.mint], info.program, reverse_minimum,
                       reference_usd=spot_usd)
