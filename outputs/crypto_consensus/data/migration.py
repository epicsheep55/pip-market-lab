"""Read-only Pump → PumpSwap migration evidence in one finalized Solana bank.

The Pump signer, canonical pool address and completed curve prove migration
state. The slot clock dates the observation, not the historical migration.
Layouts and PDA seeds: https://github.com/pump-fun/pump-public-docs/tree/main/idl
"""
from __future__ import annotations

import base64
import os
import struct
import time
from dataclasses import replace

import httpx
from solders.pubkey import Pubkey
from solders.sysvar import CLOCK
from solders.token.associated import get_associated_token_address
from solders.token.state import TokenAccount, TokenAccountState

from agents.common import fresh
from core.models import MAX_AGE, Candidate
from data.market_checks import SOLANA, Unavailable, _request, mint_address
from live.tokens import IMMUTABLE_OWNER, SPL_SIZE, TOKEN_PROGRAM, TOKEN_2022, USDC, WSOL, inspect_mint

_PUMP = Pubkey.from_string("6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P")
_SWAP = Pubkey.from_string("pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA")
_CONFIG = Pubkey.find_program_address([b"global_config"], _SWAP)[0]
_SYSVAR = "Sysvar1111111111111111111111111111111111111"
_CURVE_DISC = bytes.fromhex("17b7f83760d8ac60")
_POOL_DISC = bytes.fromhex("f19a6d0411b16dbc")
_CONFIG_DISC = bytes.fromhex("95089ccaa0fcb0d9")
_BUY_SELL_DISABLED = (1 << 3) | (1 << 4)
_SOURCE = "Solana finalized · PumpSwap"
MIGRATION_TTL = 90


class _Rejected(Exception):
    """A confirmed mismatch. Missing or malformed data instead stays unknown."""


def _pump_pool(base: Pubkey, quote: Pubkey) -> tuple[Pubkey, Pubkey, int]:
    authority = Pubkey.find_program_address([b"pool-authority", bytes(base)], _PUMP)[0]
    pool, bump = Pubkey.find_program_address(
        [b"pool", bytes(2), bytes(authority), bytes(base), bytes(quote)], _SWAP)
    return authority, pool, bump


def canonical_pump_address(c: Candidate) -> bool | None:
    """Address comparison for scheduling only. This does not establish migration."""
    if (c.dex_id != "pumpswap" or c.quote_mint not in (WSOL, USDC) or c.mint in (WSOL, USDC)
            or not mint_address(c.mint) or not mint_address(c.pair)):
        return None
    _, pool, _ = _pump_pool(Pubkey.from_string(c.mint), Pubkey.from_string(c.quote_mint))
    return str(pool) == c.pair


def _raw(name: str, account: dict, owner: str, minimum: int, discriminator: bytes = b"") -> bytes:
    if not isinstance(account, dict):
        raise Unavailable(f"{name} unavailable")
    data = account["data"]
    if (account["executable"] is not False or type(account["lamports"]) is not int
            or not 0 < account["lamports"] < 2**64 or type(account["space"]) is not int
            or not minimum <= account["space"] <= 4096 or not isinstance(data, list)
            or len(data) != 2 or data[1] != "base64" or not isinstance(data[0], str)):
        raise Unavailable(f"invalid {name} account")
    raw = base64.b64decode(data[0], validate=True)
    if len(raw) != account["space"] or base64.b64encode(raw).decode("ascii") != data[0]:
        raise Unavailable(f"invalid {name} length or encoding")
    if account["owner"] != owner or not raw.startswith(discriminator):
        raise _Rejected(f"{name} owner or type mismatch")
    return raw


def _reserve(name: str, account: dict, program: str, mint: Pubkey, pool: Pubkey) -> None:
    raw = _raw(name, account, program, SPL_SIZE)
    if raw[SPL_SIZE:] != (IMMUTABLE_OWNER if program == TOKEN_2022 else b""):
        raise Unavailable(f"unsupported {name} format")
    token = TokenAccount.from_bytes(raw[:SPL_SIZE])
    if token.mint != mint or token.owner != pool:
        raise _Rejected(f"{name} mint or authority mismatch")
    if token.state != TokenAccountState.Initialized or not token.amount:
        raise _Rejected(f"{name} empty, frozen or inactive")


async def _snapshot(client, keys):
    uid = os.urandom(10).hex()
    payload = {"jsonrpc": "2.0", "id": uid, "method": "getMultipleAccounts",
               "params": [list(map(str, keys)), {"encoding": "base64", "commitment": "finalized"}]}
    reply = await _request(client, "POST", os.getenv("SOLANA_RPC_URL") or SOLANA, ttl=30, json=payload)
    if "error" in reply:
        raise Unavailable("Solana RPC rejected the account read")
    result = reply["result"]
    slot, accounts = result["context"]["slot"], result["value"]
    if (reply.get("id") != uid or reply.get("jsonrpc") != "2.0"
            or type(slot) is not int or slot <= 0 or not isinstance(accounts, list)
            or len(accounts) != len(keys)):
        raise Unavailable("inconsistent RPC response")
    # Check the actual bank time even if the HTTP response itself looks fresh.
    try:
        clock_slot, _, _, _, stamp = struct.unpack("<QqQQq", _raw("clock", accounts[0], _SYSVAR, 40))
    except _Rejected:
        raise Unavailable("invalid Solana clock owner") from None
    if clock_slot != slot or not fresh(stamp, time.time(), MIGRATION_TTL):
        raise Unavailable("stale or inconsistent Solana clock")
    return float(stamp), accounts[1:]


async def enrich_migration(client: httpx.AsyncClient, c: Candidate) -> Candidate:
    """Bind a result to this exact mint/pair. Never reuse prior proof on failure."""
    def result(verified, status, stamp=None):
        return replace(c, migration_verified=verified, migration_at=stamp,
                       migration_source=_SOURCE if stamp is not None else "",
                       migration_status=status, migration_mint=c.mint if verified else "",
                       migration_pool=c.pair if verified else "")

    if c.source != "live" or c.dex_id != "pumpswap" or c.quote_mint not in (WSOL, USDC):
        return result(None, "outside PumpSwap coverage")
    if not mint_address(c.mint) or not mint_address(c.pair) or c.mint in (WSOL, USDC):
        return result(None, "invalid mint or pool ID")
    if not fresh(c.observed_at, time.time(), MAX_AGE):
        return result(None, "stale market data")

    base, quote = Pubkey.from_string(c.mint), Pubkey.from_string(c.quote_mint)
    curve = Pubkey.find_program_address([b"bonding-curve", bytes(base)], _PUMP)[0]
    # A permissionless pool with another creator or index is not a Pump migration.
    authority, pool, bump = _pump_pool(base, quote)
    if str(pool) != c.pair:
        return result(False, "not the canonical migration pool")
    lp = Pubkey.find_program_address([b"pool_lp_mint", bytes(pool)], _SWAP)[0]
    # Request both possible base vaults so even an unknown mint program needs
    # only one round trip. Select using the mint owner in this same bank.
    spl_vault = get_associated_token_address(pool, base)
    ext_vault = get_associated_token_address(pool, base, Pubkey.from_string(TOKEN_2022))
    quote_vault = get_associated_token_address(pool, quote)
    stamp = None
    try:
        stamp, accounts = await _snapshot(client, (
            CLOCK, curve, pool, _CONFIG, base, spl_vault, ext_vault, quote_vault))
        curve_data, pool_data, config, mint, spl, ext, other = accounts
        if not fresh(c.observed_at, time.time(), MAX_AGE):
            return result(None, "stale market data")
        flags = _raw("PumpSwap settings", config, str(_SWAP), 313, _CONFIG_DISC)[56]
        if flags & _BUY_SELL_DISABLED:
            raise _Rejected("PumpSwap buys or sells paused")
        bonding = _raw("bonding curve", curve_data, str(_PUMP), 49, _CURVE_DISC)
        if bonding[48] not in (0, 1) or (len(bonding) < 115 and len(bonding) not in (49, 81, 82, 83)):
            raise Unavailable("unknown bonding curve layout")
        if not bonding[48] or any(bonding[24:32]):
            raise _Rejected("bonding curve incomplete")
        # Legacy and SOL-denominated curves use the default (zero) quote key.
        curve_quote = bonding[83:115] or bytes(32)
        if curve_quote != (bytes(32) if c.quote_mint == WSOL else bytes(quote)):
            raise _Rejected("curve quote mismatch")
        state = _raw("pool", pool_data, str(_SWAP), 211, _POOL_DISC)
        try:
            program = inspect_mint(c.mint, mint).program
        except ValueError:
            raise Unavailable("base mint missing, invalid or unsupported") from None
        if c.token_program and c.token_program != program:
            raise _Rejected("mint program mismatch")
        vault, reserve = (ext_vault, ext) if program == TOKEN_2022 else (spl_vault, spl)
        expected = (bytes([bump]) + bytes(2)
                    + b"".join(map(bytes, (authority, base, quote, lp, vault, quote_vault))))
        if state[8:203] != expected:
            raise _Rejected("pool identity or vault mismatch")
        if not any(state[203:211]):
            raise _Rejected("empty LP supply")
        _reserve("base reserve", reserve, program, base, pool)
        _reserve("quote reserve", other, TOKEN_PROGRAM, quote, pool)
        return result(True, "completed curve and active canonical pool", stamp)
    except _Rejected as exc:
        return result(False, str(exc), stamp)
    except Unavailable as exc:
        return result(None, str(exc))
    except (ValueError, KeyError, TypeError, OverflowError, struct.error):
        return result(None, "incomplete or invalid migration evidence")
