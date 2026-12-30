"""Finalized mint veto and unsigned, illustrative Jupiter research for the scanner.

A quote cannot upgrade a vote. This module never accepts a taker address, a
transaction or a URL from a caller. Actual swaps have a separate /build policy.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import time
from time import monotonic_ns as _response_clock
from dataclasses import replace
from decimal import Decimal
from email.utils import parsedate_to_datetime
from weakref import WeakKeyDictionary

import httpx
from solders.pubkey import Pubkey

from agents.risk import rug_issues
from core.limits import MIN_ENTRY
from core.models import Candidate
from live.tokens import inspect_mint, TOKEN_PROGRAM, TOKEN_2022, USDC, WSOL

SOLANA = "https://api.mainnet-beta.solana.com"
PRICE = "https://api.jup.ag/price/v3"
QUOTE = "https://api.jup.ag/swap/v2/order"
PREVIEW_UNITS = int(MIN_ENTRY * 1_000_000)
LABELS = {TOKEN_PROGRAM: "SPL", TOKEN_2022: "Token-2022"}
_COOL: WeakKeyDictionary = WeakKeyDictionary()
_LIMIT = 196_608


class Unavailable(Exception):
    """Only constant local messages may be put in the public report."""


def mint_address(value) -> bool:
    if type(value) is not str or not 32 <= len(value) <= 44 or not value.isascii():
        return False
    try:
        return str(Pubkey.from_string(value)) == value
    except (ValueError, TypeError):
        return False


def _unique(rows):
    obj = dict(rows)
    if len(obj) != len(rows):
        raise ValueError
    return obj


async def _request(client, method, url, *, ttl, **kwargs):
    try:
        parsed = httpx.URL(url)
        if parsed.scheme != "https" or not parsed.host or parsed.userinfo or parsed.fragment:
            raise Unavailable("invalid endpoint")
        state = _COOL.setdefault(client, {})
        if time.monotonic() < state.get(parsed.host, 0):
            raise Unavailable("on cooldown")
        async with asyncio.timeout(4.5), client.stream(
                method, parsed, timeout=4, follow_redirects=False,
                headers={"Cache-Control": "no-cache", "Accept-Encoding": "identity"}, **kwargs) as r:
            if r.status_code == 429:
                wait = r.headers.get("retry-after", "")
                try:
                    delay = int(wait) if wait.isdecimal() else parsedate_to_datetime(wait).timestamp() - time.time()
                except (TypeError, ValueError, OverflowError, OSError):
                    delay = 60
                state[parsed.host] = time.monotonic() + min(86_400, max(10, delay))
                raise Unavailable("rate limited")
            if r.status_code != 200:
                if r.status_code in (401, 403, 451):
                    state[parsed.host] = time.monotonic() + 600
                raise Unavailable(f"HTTP {r.status_code}")
            headers_ns = _response_clock()
            age = int(r.headers.get("age", "0"))
            if not (0 <= age <= ttl
                    and 0 <= int(r.headers.get("content-length", "0")) <= _LIMIT
                    and r.headers.get("content-encoding", "identity") == "identity"
                    and -5 <= (date_age := time.time() - parsedate_to_datetime(r.headers["date"]).timestamp()) <= ttl):
                raise Unavailable("stale or invalid response")
            body = bytearray()
            async for chunk in r.aiter_bytes(16384):
                body.extend(chunk)
                if len(body) > _LIMIT:
                    raise Unavailable("oversized response")
            # Age and Date measure the same message. Count the body transfer once,
            # including the wait for EOF, even if the wall clock moves meanwhile.
            elapsed_ns = _response_clock() - headers_ns
            if elapsed_ns < 0 or max(age, date_age) + elapsed_ns / 1_000_000_000 > ttl:
                raise Unavailable("stale or invalid response")
        # /order priceImpact is an unquoted number. Retain its exact
        # decimal digits until the threshold has been checked.
        data = json.loads(body, object_pairs_hook=_unique,
                          parse_float=Decimal if url == QUOTE else float)
        if not isinstance(data, dict):
            raise Unavailable("invalid response")
        return data
    except Unavailable:
        raise
    except (httpx.HTTPError, httpx.InvalidURL, TypeError, KeyError, ValueError, OSError,
            RecursionError, AttributeError, ArithmeticError, TimeoutError):
        raise Unavailable("unavailable") from None


def _blocked(c: Candidate, why: str, program: str = "") -> Candidate:
    return replace(c, token_program=program or c.token_program, mint_check=why, mint_decimals=None,
                   contract_safe=False, notes=(*c.notes, "Mint check: " + why))


async def verify_mints(client, candidates):
    """Read mint accounts in one batch. A second source can only add a veto."""
    mints = [c.mint for c in candidates]
    issue = "invalid or duplicate mint"
    if (0 < len(mints) <= 6 and all(mint_address(m) for m in mints)
            and len(set(mints)) == len(mints)):
        uid = os.urandom(10).hex()
        payload = {"jsonrpc": "2.0", "id": uid, "method": "getMultipleAccounts",
                   "params": [mints, {"encoding": "base64", "commitment": "finalized"}]}
        try:
            reply = await _request(client, "POST", os.getenv("SOLANA_RPC_URL") or SOLANA, ttl=30, json=payload)
            values = reply["result"]["value"]
            slot = reply["result"]["context"]["slot"]
            if (reply.get("id") != uid or reply.get("jsonrpc") != "2.0" or "error" in reply
                    or type(slot) is not int or slot <= 0 or not isinstance(values, list)
                    or len(values) != len(candidates)):
                raise Unavailable("inconsistent RPC response")
            out = []
            for c, account in zip(candidates, values):
                owner = account.get("owner") if isinstance(account, dict) else None
                try:
                    info = inspect_mint(c.mint, account)
                except (ValueError, OverflowError, TypeError, KeyError):
                    why = ("blocked mint or extensions" if owner == TOKEN_2022 else "blocked mint")
                    out.append(_blocked(c, why, owner if isinstance(owner, str) and owner in LABELS else ""))
                    continue
                if c.token_program and info.program != c.token_program:
                    out.append(_blocked(c, "program mismatch", info.program))
                elif c.quote_mint not in (USDC, WSOL):
                    out.append(_blocked(c, "unsupported quote asset", info.program))
                elif (info.program == TOKEN_2022 and c.dex_id != "pumpswap") or c.dex_id not in ("pumpswap", "raydium"):
                    out.append(_blocked(c, "unsupported trading venue", info.program))
                else:
                    out.append(replace(c, token_program=info.program, mint_decimals=info.decimals,
                                       mint_check="verified" if info.program == TOKEN_PROGRAM
                                       else "verified · restricted routes"))
            return out, f"{sum(c.mint_check.startswith('verified') for c in out)}/{len(out)} verified", slot
        except Unavailable as exc:
            issue = str(exc)
        except (ValueError, TypeError, AttributeError, KeyError):
            issue = "invalid RPC response"
    return [_blocked(c, issue) for c in candidates], issue, None


async def usd_quotes(client, mints):
    ids = list(dict.fromkeys([WSOL, USDC, *mints]))
    if len(ids) > 10 or not all(mint_address(m) for m in ids):
        raise Unavailable("invalid mint list")
    prices = await _request(client, "GET", PRICE, ttl=60, params={"ids": ",".join(ids)})
    out = {}
    for m in ids:
        item = prices.get(m)
        if not isinstance(item, dict):
            continue
        price = item.get("usdPrice")
        if (type(price) not in (float, int) or not 1e-20 <= price <= 1e10
                or not math.isfinite(price)):
            continue
        # Jupiter createdAt is the *token's* creation date, not a quote time.
        slot = item.get("blockId")
        if type(slot) is int and 0 < slot < 2**64:
            out[m] = (price, slot)
    return out


async def _leg(client, token_in, token_out, raw):
    data = await _request(client, "GET", QUOTE, ttl=15, params={
        "inputMint": token_in, "outputMint": token_out, "amount": str(raw), "slippageBps": "75"})
    amount = data.get("outAmount")
    if (data.get("transaction") not in (None, "") or data.get("taker") not in (None, "")
            or data.get("inputMint") != token_in or data.get("outputMint") != token_out
            or data.get("inAmount") != str(raw) or type(amount) is not str
            or not (amount.isascii() and amount.isdecimal() and 0 < len(amount) <= 20)
            or not 0 < int(amount) < 2**64):
        raise Unavailable("inconsistent quote")
    return int(amount)


async def round_trip(client, mint):
    """Fixed-size observation. No user query can supply a wallet, slippage or amount."""
    if not mint_address(mint) or mint == USDC:
        raise Unavailable("invalid Solana mint")
    start = time.time()
    tokens = await _leg(client, USDC, mint, PREVIEW_UNITS)
    back = await _leg(client, mint, USDC, tokens)
    if not 0 <= time.time() - start <= 12:
        raise Unavailable("expired round trip")
    return {"mint": mint, "input_usdc": PREVIEW_UNITS / 1_000_000, "quoted_return_usdc": back / 1_000_000,
            "gap_pct": float((Decimal(PREVIEW_UNITS) - back) * 100 / PREVIEW_UNITS),
            "at": int(start), "source": "Jupiter Swap V2 /order · indicative only",
            "executed": False, "includes_wallet_fees": False}


async def screen(client, candidates, cycle, wallet_active, plan_quotes=False):
    """Run before voting. Keep read-only observations away from the live signer."""
    if not candidates:
        return [], {"Solana mint": "waiting", "Jupiter": "waiting for candidates"}

    async def prices():
        if wallet_active:
            return {}, "wallet session · execution uses /build"
        try:
            values = await usd_quotes(client, [c.mint for c in candidates])
            return values, ""
        except Unavailable as exc:
            return {}, str(exc)

    (checked, state, slot), (raw_marks, label) = await asyncio.gather(verify_mints(client, candidates), prices())
    # A processed price may lead a finalized RPC slot. Never infer recency
    # from a fresh HTTP response alone or upgrade a risk vote with this mark.
    marks = {m: price for m, (price, block) in raw_marks.items()
             if slot is not None and -180 <= block - slot <= 96}
    if not label:
        label = (f"{len(marks)}/{len(set([WSOL, USDC, *(c.mint for c in candidates)]))} USD marks"
                 if slot is not None else "waiting for finalized slot")
    checked = [replace(c, quote_check=(f"Jupiter USD {marks[c.mint]:.7g}" if c.mint in marks
                       else "wallet preflight only" if wallet_active else "no Jupiter USD mark"))
               for c in checked]
    viable = [i for i, c in enumerate(checked) if not rug_issues(c, time.time())]
    if viable and not wallet_active and not plan_quotes:
        idx = viable[cycle % len(viable)]
        c = checked[idx]
        try:
            preview = await round_trip(client, c.mint)
            note = f"{MIN_ENTRY:.2f} → {preview['quoted_return_usdc']:.6f} USDC · indicative"
            label += " · two-way quote"
        except Unavailable as exc:
            note = "quote " + str(exc)
        checked[idx] = replace(c, quote_check=note)
    return checked, {"Solana mint": state, "Jupiter": label}
