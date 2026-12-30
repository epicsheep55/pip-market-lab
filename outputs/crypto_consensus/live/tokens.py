"""Narrow mint and wallet-account support for SPL Token and Token-2022.

Use finalized *raw* account bytes even if a vendor already reports a mint safe.
Unknown or malformed TLVs, delegated metadata and external pointers are refused.
No metadata strings or URLs are used as evidence or fetched.

Layouts: https://www.solana-program.com/docs/token-2022
https://github.com/solana-program/token-2022/blob/main/interface/src/extension/mod.rs
https://github.com/solana-program/token-metadata/blob/main/interface/src/state.rs
https://solana.com/docs/tokens/extensions/immutable-owner
"""
from __future__ import annotations

import base64
import struct
from dataclasses import dataclass

from solders.pubkey import Pubkey
from solders.token import ID as SPL_ID
from solders.token.state import Mint

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WSOL = "So11111111111111111111111111111111111111112"
TOKEN_PROGRAM = str(SPL_ID)
TOKEN_2022 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
PROGRAMS = (TOKEN_PROGRAM, TOKEN_2022)
MINT_SIZE = 82
MAX_MINT = 4096
SPL_SIZE = 165
# Account type 2, extension 7 ImmutableOwner, length zero, no other TLVs.
IMMUTABLE_OWNER = bytes.fromhex("0207000000")
ATA_2022_SIZE = SPL_SIZE + len(IMMUTABLE_OWNER)


@dataclass(frozen=True, slots=True)
class MintInfo:
    program: str
    decimals: int
    supply: int


def _require(condition, reason="Malformed mint account"):
    if not condition:
        raise ValueError(reason)


def program_for(mint: str, candidate_program: str) -> str:
    """USDC and the allowed wrapped SOL bridge always use original SPL."""
    _require(candidate_program in PROGRAMS, "Unsupported token program")
    return TOKEN_PROGRAM if mint in (USDC, WSOL) else candidate_program


def ata_size(program: str) -> int:
    _require(program in PROGRAMS, "Unsupported token program")
    return ATA_2022_SIZE if program == TOKEN_2022 else SPL_SIZE


def _metadata(raw: bytes, mint: bytes) -> None:
    # Borsh TokenMetadata. Even a self-pointer may identify mutable metadata.
    _require(raw[:64] == bytes(32) + mint, "Metadata must be immutable and self-bound")
    pos = 64

    def uint32():
        nonlocal pos
        _require(pos + 4 <= len(raw))
        value = int.from_bytes(raw[pos:pos+4], "little")
        pos += 4
        return value

    def string():
        nonlocal pos
        length = uint32()
        _require(pos + length <= len(raw))
        data = raw[pos:pos + length]
        pos += length
        return data.decode("utf-8")

    for _ in range(3):  # Name, symbol and URI. Validate only, never use or emit.
        string()
    count = uint32()
    _require(count <= 64)
    names = set()
    for _ in range(count):
        key = string()
        _require(key not in names)
        names.add(key)
        string()
    _require(pos == len(raw))


def _extensions(raw: bytes, mint: bytes) -> None:
    if len(raw) == MINT_SIZE:
        return
    # A multisig-sized buffer is not an unambiguous extended mint.
    _require(len(raw) > SPL_SIZE + 1 and len(raw) != 355
             and not any(raw[MINT_SIZE:SPL_SIZE]) and raw[SPL_SIZE] == 1)
    pos = SPL_SIZE + 1
    seen = set()
    while pos < len(raw):
        _require(pos + 4 <= len(raw))
        tag, length = struct.unpack_from("<HH", raw, pos)
        pos += 4
        _require(tag in (18, 19) and tag not in seen and pos + length <= len(raw),
                 "Unsupported or duplicate Token-2022 extension")
        value = raw[pos:pos + length]
        seen.add(tag)
        pos += length
        if tag == 18:  # MetadataPointer, no update authority and no external pointer.
            _require(value == bytes(32) + mint, "Mutable or external metadata pointer")
        else:
            _metadata(value, mint)
    _require(seen == {18, 19}, "Incomplete Token-2022 metadata")


def inspect_mint(mint: str, account: dict) -> MintInfo:
    """Validate a full base64 RPC account and return only trusted numeric fields."""
    try:
        _require(type(mint) is str and 32 <= len(mint) <= 44 and mint.isascii())
        address = Pubkey.from_string(mint)
        _require(str(address) == mint and type(account) is dict)
        program = account["owner"]
        _require(type(program) is str and program in PROGRAMS and account["executable"] is False
                 and type(account["lamports"]) is int and 0 < account["lamports"] < 2**64,
                 "Unsupported token program or invalid account")
        _require(program == program_for(mint, program))
        data = account["data"]
        _require(type(data) is list and len(data) == 2 and data[1] == "base64"
                 and type(data[0]) is str and len(data[0]) <= 4 * ((MAX_MINT + 2) // 3))
        raw = base64.b64decode(data[0], validate=True)
        _require(type(account["space"]) is int and MINT_SIZE <= len(raw) == account["space"] <= MAX_MINT
                 and base64.b64encode(raw).decode("ascii") == data[0])
        if program == TOKEN_PROGRAM:
            _require(len(raw) == MINT_SIZE, "Unexpected SPL mint extensions")
        else:
            _extensions(raw, bytes(address))
        parsed = Mint.from_bytes(raw[:MINT_SIZE])
        _require(parsed.mint_authority is None and parsed.freeze_authority is None
                 and parsed.is_initialized and parsed.supply > 0 and parsed.decimals <= 18,
                 "Mint controlled, uninitialized, empty or unsupported units")
        return MintInfo(program, parsed.decimals, parsed.supply)
    except (KeyError, TypeError, OverflowError, UnicodeError, struct.error):
        raise ValueError("Malformed mint account") from None
