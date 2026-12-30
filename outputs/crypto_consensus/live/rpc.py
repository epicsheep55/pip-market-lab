"""Read-only Solana JSON-RPC. Values are integer base units, never UI floats.

Call mainnet() on the configured, trusted endpoint before using it. No URL,
provider response, transaction bytes or key material appears in an error message.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import time
import uuid
from email.utils import parsedate_to_datetime

import httpx
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.token.associated import get_associated_token_address

from live.tokens import (ATA_2022_SIZE, PROGRAMS, SPL_SIZE, TOKEN_2022, TOKEN_PROGRAM, USDC,
                         WSOL as _WRAPPED_SOL, MintInfo, inspect_mint, program_for)

_TOKEN_2022 = TOKEN_2022  # Backwards-compatible import for existing callers.
_GENESIS = "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"
_READ = frozenset({
    "getGenesisHash", "getBalance", "getTokenAccountsByOwner", "getAccountInfo",
    "getMultipleAccounts", "getTokenAccountBalance", "getTokenSupply",
    "getLatestBlockhash", "getBlockHeight", "getEpochInfo", "isBlockhashValid", "getSlot",
    "getMinimumBalanceForRentExemption", "getFeeForMessage", "getRecentPrioritizationFees",
    "simulateTransaction", "getTransaction", "getSignatureStatuses", "getHealth",
})
_TIMEOUT = 7
_SLOT_DELAY = 0.4
_MAX_BYTES = 2_097_152
_BAD_SHAPE = (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError,
              RecursionError, OSError)


class RpcError(RuntimeError):
    """RPC data was unavailable, inconsistent or outside the supported subset."""


class _SlotNotReady(RpcError):
    """A matching RPC error says the node has not reached the requested slot."""


async def read_together(*reads):
    """Cancel and drain sibling reads, including any sleeping retry, on failure."""
    tasks = [asyncio.ensure_future(read) for read in reads]
    try:
        return await asyncio.gather(*tasks)
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


def _require(ok, message="Invalid Solana RPC response"):
    if not ok:
        raise RpcError(message)


def _pub(value) -> Pubkey:
    _require(isinstance(value, str) and 32 <= len(value) <= 44, "Invalid Solana address")
    try:
        key = Pubkey.from_string(value)
    except ValueError:
        raise RpcError("Invalid Solana address") from None
    _require(str(key) == value, "Invalid Solana address")
    return key


def ata(owner: str, mint: str, program: str = TOKEN_PROGRAM) -> str:
    """Derive the canonical associated token account for this exact program."""
    _require(program in PROGRAMS and program == program_for(mint, program),
             "Unsupported token program or settlement mint")
    return str(get_associated_token_address(_pub(owner), _pub(mint), _pub(program)))


def _uint(n, bits=64) -> int:
    _require(type(n) is int and 0 <= n < 2**bits)
    return n


def _amount(text) -> int:
    _require(isinstance(text, str) and re.fullmatch(r"0|[1-9][0-9]{0,19}", text))
    return _uint(int(text))


def _units(mint, token):
    decimals = _uint(token["decimals"], 8)
    _require(mint != USDC or decimals == 6, "Incorrect USDC decimals")
    _require(mint != _WRAPPED_SOL or decimals == 9, "Incorrect wrapped SOL decimals")
    return _amount(token["amount"]), decimals


def _context(result):
    slot = _uint(result["context"]["slot"])
    _require(slot > 0)
    return slot, result["value"]


def _parsed(account, program):
    data = account["data"]
    _require(program in PROGRAMS and account["owner"] == program and account["executable"] is False
             and data["program"] == ("spl-token-2022" if program == TOKEN_2022 else "spl-token")
             and data["parsed"]["type"] == "account",
             "Unsupported SPL account")
    info = data["parsed"]["info"]
    _require(isinstance(info, dict))
    if program == TOKEN_2022:
        # Parsed values are only a balance observation. Preflight also inspects
        # the raw mint and exact ImmutableOwner bytes before using an account.
        size = _uint(account["space"])
        extensions = info.get("extensions", [])
        _require(size == _uint(data["space"]) >= SPL_SIZE and type(extensions) is list
                 and all(type(ext) is dict and type(ext.get("extension")) is str and ext["extension"]
                         for ext in extensions), "Malformed Token-2022 account extensions")
        if extensions == [{"extension": "immutableOwner"}]:
            _require(size == ATA_2022_SIZE, "Invalid Token-2022 ATA size")
        else:
            _require((size == SPL_SIZE and not extensions)
                     or (size >= SPL_SIZE + 1 + 4 * len(extensions) and extensions),
                     "Inconsistent Token-2022 ATA size")
    else:
        _require(info.get("extensions", []) == [])
    return info


def _balance_rows(owner, rows, newer):
    _require(type(rows) is list and type(newer) is list)
    tokens, seen, quarantined = {}, set(), {}
    usdc = 0
    combined = ((program, row) for program, source in ((TOKEN_PROGRAM, rows), (TOKEN_2022, newer))
                for row in source)
    for program, row in combined:
        account = row["pubkey"]
        _pub(account)
        _require(account not in seen, "Duplicate token account")
        seen.add(account)
        info = _parsed(row["account"], program)
        mint = info["mint"]
        _require(info["owner"] == owner, "Wrong token account owner")
        if account != ata(owner, mint, program):
            continue  # Other accounts cannot fund the router's ATA debits.
        _require(info["state"] in ("initialized", "frozen") and info.get("delegate") is None
                 and info.get("delegatedAmount") is None and info.get("closeAuthority") is None,
                 "Uninitialized or delegated associated token account")
        _require(info["isNative"] is (mint == _WRAPPED_SOL))
        raw, decimals = _units(mint, info["tokenAmount"])
        _require(mint not in tokens, "Conflicting token program for one mint")
        if program == TOKEN_2022 and (info["state"] == "frozen"
                                      or info.get("extensions") != [{"extension": "immutableOwner"}]):
            # Anyone can deliver dust. Do not count, spend or use such an ATA
            # anywhere in a transaction. A missing managed lot still blocks
            # reconciliation, as does any malformed identity or delegation.
            quarantined[account] = mint
            continue
        _require(info["state"] == "initialized", "Frozen associated token account")
        if mint == USDC:
            usdc = raw
        else:
            tokens[mint] = {"raw": raw, "decimals": decimals, "account": account}
            if program == TOKEN_2022:
                tokens[mint]["program"] = program
    return usdc, tokens, quarantined


def _receipt(record, signature, owner):
    """Use transaction account indexes, including v0 lookup-loaded addresses."""
    slot = _uint(record["slot"])
    version = record["version"]
    _require(slot > 0 and (version == "legacy" or type(version) is int and version == 0))
    tx, meta = record["transaction"], record["meta"]
    msg = tx["message"]
    # The autonomous wallet uses one signer, who must also pay the network fee.
    _require(tx["signatures"] == [signature] and msg["accountKeys"][0] == owner
             and _uint(msg["header"]["numRequiredSignatures"], 8) == 1, "Unexpected payer or signer")
    loaded = meta.get("loadedAddresses", {} if version == "legacy" else None)
    _require(isinstance(loaded, dict))
    if version == 0:
        _require("writable" in loaded and "readonly" in loaded)
    keys = msg["accountKeys"] + loaded.get("writable", []) + loaded.get("readonly", [])
    _require(1 <= len(keys) <= 256 and len(keys) == len(set(keys)))
    for address in keys:
        _pub(address)
    before, after = meta["preBalances"], meta["postBalances"]
    _require(isinstance(before, list) and isinstance(after, list)
             and len(before) == len(after) == len(keys))
    for n in before + after:
        _uint(n)
    fee = _uint(meta["fee"])
    _require(0 < fee <= before[0])
    success = meta["err"] is None
    _require(success or (isinstance(meta["err"], (dict, str)) and bool(meta["err"])))
    delta, decimals, accounts = {}, {}, {}
    mint_programs, mint_scales = {}, {}
    own_indexes = []
    for field, sign in (("preTokenBalances", -1), ("postTokenBalances", 1)):
        rows = meta[field]
        _require(isinstance(rows, list))
        seen, own = set(), set()
        for row in rows:
            i = _uint(row["accountIndex"], 8)
            _require(0 < i < len(keys) and i not in seen)
            seen.add(i)
            mint, program, holder = row["mint"], row["programId"], row["owner"]
            _pub(mint)
            _pub(holder)
            _require(program in PROGRAMS and program_for(mint, program) == program
                     and mint_programs.setdefault(mint, program) == program,
                     "Conflicting token program in receipt")
            amount, scale = _units(mint, row["uiTokenAmount"])
            _require(mint_scales.setdefault(mint, scale) == scale, "Conflicting mint decimals")
            identity = (mint, program, holder, scale)
            _require(accounts.setdefault(i, identity) == identity, "Token account identity changed")
            if holder != owner:
                _require(all(keys[i] != ata(owner, mint, p) for p in PROGRAMS
                             if p == program_for(mint, p)), "Wallet ATA has the wrong owner")
                continue
            _require(keys[i] == ata(owner, mint, program), "Unexpected wallet token account")
            own.add(i)
            _require(decimals.setdefault(mint, scale) == scale)
            delta[mint] = delta.get(mint, 0) + sign * amount
        own_indexes.append(own)
    # A missing row is a zero balance only if the account was created or closed.
    pre, post = own_indexes
    _require(all(before[i] == 0 for i in post - pre)
             and all(after[i] == 0 for i in pre - post), "Incomplete token balance metadata")
    native = after[0] - before[0]
    _require(success or (native == -fee and not any(delta.values())),
             "Failed transaction with contradictory balance changes")
    result = {"success": success, "slot": slot, "fee": fee, "lamports_delta": native,
              "deltas": delta, "decimals": decimals}
    programs = {mint: mint_programs[mint] for mint in delta if mint_programs[mint] != TOKEN_PROGRAM}
    if programs:
        result["programs"] = programs
    if record.get("blockTime") is not None:
        result["blockTime"] = _uint(record["blockTime"], 63)
    return result


def _unique(pairs):
    values = dict(pairs)
    _require(len(values) == len(pairs), "Duplicate RPC response fields")
    return values


def _nonfinite(_):
    raise RpcError("Non-finite RPC response value")


def _endpoint(text):
    try:
        _require(isinstance(text, str) and all(ord(c) > 32 and c != "\\" for c in text))
        url = httpx.URL(text)
        host = url.host.lower().rstrip(".")
        _require(url.scheme == "https" and host and not url.userinfo and not url.fragment
                 and url.port != 0 and host != "localhost" and not host.endswith(".localhost"))
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            _require("." in host and re.fullmatch(r"[A-Za-z0-9.-]+", host)
                     and not host.replace(".", "").isdigit())
        else:
            _require(ip.is_global and not ip.is_multicast)
        return url
    except (RpcError, httpx.InvalidURL, ValueError, TypeError, UnicodeError):
        raise RpcError("A public HTTPS Solana RPC endpoint is required") from None


class Rpc:
    def __init__(self, client: httpx.AsyncClient, url: str):
        self.client = client
        self._url = _endpoint(url)

    async def call(self, method: str, params: list):
        _require(isinstance(method, str) and method in _READ and isinstance(params, list),
                 "Unsupported read-only RPC call")
        request_id = uuid.uuid4().hex
        body = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        try:
            async with asyncio.timeout(_TIMEOUT):
                async with self.client.stream("POST", self._url, json=body, timeout=_TIMEOUT,
                                              follow_redirects=False,
                                              headers={"Accept-Encoding": "identity",
                                                       "Cache-Control": "no-cache"}) as response:
                    _require(response.status_code != 429, "RPC rate limited")
                    _require(response.status_code == 200, "RPC HTTP request unsuccessful")
                    _require(response.headers.get("content-encoding", "identity").lower() == "identity")
                    _require(0 <= int(response.headers.get("content-length", "0")) <= _MAX_BYTES)
                    _require(0 <= int(response.headers.get("age", "0")) <= 30, "Stale RPC data")
                    if "date" in response.headers:
                        sent = parsedate_to_datetime(response.headers["date"]).timestamp()
                        _require(abs(time.time() - sent) <= 30, "Stale RPC data")
                    data = bytearray()
                    async for chunk in response.aiter_bytes(16384):
                        _require(len(data) + len(chunk) <= _MAX_BYTES, "Oversized RPC response")
                        data.extend(chunk)
            reply = json.loads(data, object_pairs_hook=_unique, parse_constant=_nonfinite)
            _require(isinstance(reply, dict) and reply["jsonrpc"] == "2.0"
                     and reply["id"] == request_id, "RPC call failed")
            if "error" in reply:
                # Only classify a fully correlated, error-only reply. Never
                # propagate the message, endpoint, params or provider data.
                error = reply["error"]
                _require(set(reply) == {"id", "jsonrpc", "error"} and type(error) is dict
                         and set(error) <= {"code", "message", "data"}
                         and type(error.get("code")) is int and type(error.get("message")) is str
                         and bool(error["message"].strip()), "RPC call failed")
                floor = (params[-1].get("minContextSlot")
                         if params and type(params[-1]) is dict else None)
                if error["code"] == -32016 and type(floor) is int and 0 < floor < 2**64:
                    raise _SlotNotReady("RPC minimum slot not ready")
                if error["code"] == -32005:
                    raise RpcError("RPC node unavailable")
                raise RpcError("RPC request rejected")
            return reply["result"]
        except (TimeoutError, httpx.TimeoutException):
            raise RpcError("RPC read timed out") from None
        except (httpx.HTTPError, httpx.InvalidURL, *_BAD_SHAPE):
            raise RpcError("Solana RPC unavailable or malformed") from None

    async def mainnet(self) -> bool:
        return await self.call("getGenesisHash", []) == _GENESIS

    async def balances(self, owner: str, *, min_slot: int | None = None) -> dict:
        _pub(owner)
        try:
            options = {"commitment": "finalized"}
            if min_slot is not None:
                options["minContextSlot"] = _uint(min_slot)
            first, lamports = _context(await self.call("getBalance", [owner, options]))
            # The result's aggregate slot may be newer than the SOL balance.
            # Both token reads are independently constrained to this first slot.
            _require(min_slot is None or first >= min_slot, "Stale native balance slot")

            async def accounts(program):
                args = [
                    owner, {"programId": program},
                    {"commitment": "finalized", "encoding": "jsonParsed", "minContextSlot": first}]
                # A second replica can be just behind the SOL read. Give only
                # that token read one more chance within its original budget.
                # Keep explicit-floor recovery and all other RPC methods single shot.
                try:
                    async with asyncio.timeout(_TIMEOUT):
                        try:
                            result = await self.call("getTokenAccountsByOwner", args)
                        except _SlotNotReady:
                            if min_slot is not None:
                                raise
                            await asyncio.sleep(_SLOT_DELAY)
                            result = await self.call("getTokenAccountsByOwner", args)
                        return _context(result)
                except TimeoutError:
                    raise RpcError("RPC read timed out") from None

            (slot, rows), (newer_slot, newer) = await read_together(
                accounts(TOKEN_PROGRAM), accounts(TOKEN_2022))
            _require(all(first <= s <= first + 32 for s in (slot, newer_slot)),
                     "Inconsistent balance slots")
            usdc, tokens, quarantined = _balance_rows(owner, rows, newer)
            result = {"lamports": _uint(lamports), "usdc": usdc, "tokens": tokens,
                      "slot": max(slot, newer_slot)}
            if quarantined:
                result["quarantined"] = quarantined
            return result
        except _BAD_SHAPE:
            raise RpcError("Malformed wallet balance response") from None

    async def mint_info(self, mint: str, *, min_slot: int | None = None) -> MintInfo:
        """Check raw mint bytes independently of any parsed vendor metadata."""
        _pub(mint)
        try:
            if min_slot is not None:
                _require(_uint(min_slot) > 0)
            slot, account = _context(await self.call("getAccountInfo", [
                mint, {"commitment": "finalized", "encoding": "base64", "minContextSlot": min_slot or 1}]))
            _require(min_slot is None or min_slot <= slot <= min_slot + 80,
                     "Inconsistent mint slot")
            return inspect_mint(mint, account)
        except _BAD_SHAPE:
            raise RpcError("Mint data or controls unsupported") from None

    async def mint_decimals(self, mint: str) -> int:
        """Validate a new asset and return its decimal scale."""
        return (await self.mint_info(mint)).decimals

    async def receipt(self, signature: str, owner: str) -> dict | None:
        """Return finalized own-account deltas. None means outcome is still unknown."""
        _pub(owner)
        try:
            _require(isinstance(signature, str) and 64 <= len(signature) <= 88
                     and str(Signature.from_string(signature)) == signature, "Invalid signature")
            record = await self.call("getTransaction", [
                signature, {"commitment": "finalized", "encoding": "json",
                            "maxSupportedTransactionVersion": 0}])
            return None if record is None else _receipt(record, signature, owner)
        except _BAD_SHAPE:
            raise RpcError("Malformed transaction receipt") from None
