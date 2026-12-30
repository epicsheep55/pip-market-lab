"""Optional read-only Solana mainnet cross-check. Never replaces RugCheck.

RPC reports token accounts, not distinct people. A wallet can own many such
accounts. Count even possible LP vaults, then keep the higher concentration
of this screen and the separate owner-grouped audit. A trusted mainnet RPC
endpoint must be supplied explicitly. No wallet or signing key is involved.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import replace
from email.utils import parsedate_to_datetime

import httpx

from core.models import MAX_AGE, Candidate

_PUBLIC_KEY = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
_TOKEN_PROGRAM = {
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA": {"spl-token"},
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb": {"spl-token-2022", "spl-token2022"},
}
_COOLDOWN: dict[str, float] = {}  # host only, never store the URL or its key
_TIMEOUT = 5.0


class _Rejected(Exception):
    """Messages here are constants, never provider-controlled text."""


def _check(condition: bool, reason: str = "invalid response") -> None:
    if not condition:
        raise _Rejected(reason)


def _amount(raw: str) -> int:
    _check(isinstance(raw, str) and re.fullmatch(r"0|[1-9][0-9]{0,19}", raw) is not None)
    value = int(raw)
    _check(value < 2**64)
    return value


def _cool_down(host: str, retry: str = "") -> None:
    try:
        delay = int(retry) if retry.isdecimal() else parsedate_to_datetime(retry).timestamp() - time.time()
    except (TypeError, ValueError, OverflowError, OSError):
        delay = 60
    _COOLDOWN[host] = max(_COOLDOWN.get(host, 0), time.monotonic() + max(5, min(86400, delay)))


async def _read(client: httpx.AsyncClient, url: httpx.URL, mint: str,
                method: str) -> tuple[int, object]:
    _check(time.monotonic() >= _COOLDOWN.get(url.host, 0), "provider on cooldown")
    config = {"commitment": "finalized"}
    if method == "getAccountInfo":
        config["encoding"] = "jsonParsed"
    # Match each response to both the mint and RPC method; never follow redirects.
    identifier = f"{mint}/{method}"
    payload = {"jsonrpc": "2.0", "id": identifier, "method": method, "params": [mint, config]}
    async with client.stream("POST", url, json=payload, follow_redirects=False,
                             timeout=_TIMEOUT) as response:
        if response.status_code in (403, 429):
            _cool_down(url.host, response.headers.get("retry-after", ""))
        _check(response.status_code == 200, f"HTTP {response.status_code}")
        now = time.time()
        if "date" in response.headers:
            stamp = parsedate_to_datetime(response.headers["date"]).timestamp()
            _check(-30 <= now - stamp <= MAX_AGE, "stale response")
        _check(0 <= int(response.headers.get("age", 0)) <= MAX_AGE, "stale response")
        buf = bytearray()
        async for chunk in response.aiter_bytes(16384):
            buf.extend(chunk)
            _check(len(buf) <= 131072, "oversize response")
    reply = json.loads(buf)
    _check(isinstance(reply, dict) and reply.get("jsonrpc") == "2.0" and reply.get("id") == identifier)
    if "error" in reply:
        if isinstance(reply["error"], dict) and reply["error"].get("code") in (429, -32005):
            _cool_down(url.host)
        raise _Rejected("provider error")
    result = reply["result"]
    slot = result["context"]["slot"]
    _check(type(slot) is int and 0 < slot < 2**64)
    return slot, result["value"]


def _validate(account: dict, supply: dict, rows: list) -> tuple[bool, bool, float, float]:
    parsed = account["data"]["parsed"]
    _check(account["executable"] is False and parsed["type"] == "mint"
           and account["data"]["program"] in _TOKEN_PROGRAM[account["owner"]], "invalid mint")
    info = parsed["info"]
    _check(info["isInitialized"] is True, "uninitialized mint")
    for key in ("mintAuthority", "freezeAuthority"):
        if info[key] is not None:
            _check(_PUBLIC_KEY.fullmatch(info[key]) is not None, "invalid authority")
    extensions = info.get("extensions", [])
    _check(isinstance(extensions, list)
           and all(x["extension"] in ("metadataPointer", "tokenMetadata") for x in extensions),
           "unreviewed mint extension")
    total, decimals = _amount(supply["amount"]), supply["decimals"]
    _check(total > 0 and total == _amount(info["supply"]) and type(decimals) is int
           and 0 <= decimals <= 255 and type(info["decimals"]) is int
           and decimals == info["decimals"], "inconsistent token supply")
    _check(isinstance(rows, list) and 10 <= len(rows) <= 20, "incomplete holder list")
    balances = {}
    for row in rows:
        address = row["address"]
        _check(_PUBLIC_KEY.fullmatch(address) is not None and address not in balances
               and type(row["decimals"]) is int and row["decimals"] == decimals,
               "invalid token account")
        balances[address] = _amount(row["amount"])
    ranked = sorted(balances.values(), reverse=True)
    _check(ranked[9] > 0 and sum(ranked) <= total and (len(rows) == 20 or sum(ranked) == total),
           "inconsistent token balances")
    return (info["mintAuthority"] is None, info["freezeAuthority"] is None,
            100 * ranked[0] / total, 100 * sum(ranked[:10]) / total)


def _fail(c: Candidate, reason: str) -> Candidate:
    return replace(c, contract_safe=False, notes=(*c.notes, f"Solana RPC: {reason}"))


async def cross_check(client: httpx.AsyncClient, c: Candidate) -> Candidate:
    """Add a second check if configured. A missing audit cannot be upgraded."""
    endpoint = os.getenv("SOLANA_RPC_URL", "").strip()
    if not endpoint or c.source != "live":
        return c
    try:
        url = httpx.URL(endpoint)
        _check(url.scheme == "https" and url.host and not url.userinfo and not url.fragment,
               "invalid HTTPS endpoint")
        _check(_PUBLIC_KEY.fullmatch(c.mint) is not None, "invalid mint")
        _check(c.contract_safe is True and c.mint_disabled is True and c.freeze_disabled is True
               and all(type(x) in (int, float) and 0 < x <= 100 for x in (c.largest_pct, c.top10_pct))
               and c.largest_pct <= c.top10_pct <= 10 * c.largest_pct + 1e-8,
               "primary audit did not clear")
        async with asyncio.timeout(_TIMEOUT):
            a, account = await _read(client, url, c.mint, "getAccountInfo")
            b, supply = await _read(client, url, c.mint, "getTokenSupply")
            d, holders = await _read(client, url, c.mint, "getTokenLargestAccounts")
        _check(max(a, b, d) - min(a, b, d) <= 32, "inconsistent slots")
        mint, freeze, largest, top10 = _validate(account, supply, holders)
        reason = ("mint or freeze authority active" if not mint or not freeze
                  else f"largest account {largest:.2f}%, top 10 {top10:.2f}% (vaults included)")
        return replace(c, mint_disabled=mint, freeze_disabled=freeze, contract_safe=mint and freeze,
                       largest_pct=max(c.largest_pct, largest), top10_pct=max(c.top10_pct, top10),
                       notes=(*c.notes, f"Solana RPC: {reason}"))
    except _Rejected as exc:
        return _fail(c, str(exc))
    except (TimeoutError, httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, TypeError,
            KeyError, AttributeError, OverflowError, RecursionError):
        # Never propagate exceptions containing the endpoint, key or server data.
        return _fail(c, "unavailable or malformed response")
