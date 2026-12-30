"""Identify the signer of a direct Pump create_v2, never a fee recipient.

Mint-specific Mayhem state is account 13 even for ordinary non-Mayhem
launches. Its signatures provide a bounded lead, not an assertion of origin.
Only the finalized Pump instruction, direct signatures and inner mint
initialization together can establish a launch identity. No voting here.

https://github.com/pump-fun/pump-public-docs/blob/main/docs/instructions/COIN_CREATION.md
https://github.com/pump-fun/pump-public-docs/blob/main/docs/instructions/CREATOR_FEE_SHARING.md
https://github.com/pump-fun/pump-public-docs/blob/main/idl/pump.json
"""
from __future__ import annotations

from dataclasses import dataclass

from solders.pubkey import Pubkey
from solders.token.associated import get_associated_token_address

from live.tokens import TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL

_PUMP = Pubkey.from_string("6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P")
_MAYHEM = Pubkey.from_string("MAyhSmzXzV1pTf7LsNkrNwkWKTo4ougAJ1PPg47MD4e")
_FEES = Pubkey.from_string("pfeeUxB6jkeY1Hxd7CsFCAjcbHA9rWtchMGdZ6VojVZ")
_ASSOCIATED = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
_V2 = bytes((214, 144, 76, 236, 95, 139, 49, 180))
_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
PAGE = 16


@dataclass(frozen=True, slots=True)
class Origin:
    signer: str
    signature: str
    slot: int
    block_time: int
    # Exact mint, pool, quote, reported owner and provider detection time.
    scope: tuple[str, str, str, str, str]


def _require(value):
    if not value:
        raise ValueError("unverified Pump launch")


def _pda(program, seed: bytes, *others: bytes) -> Pubkey:
    return Pubkey.find_program_address([seed, *others], program)[0]


def sharing_address(mint: str) -> str:
    return str(_pda(_FEES, b"sharing-config", bytes(Pubkey.from_string(mint))))


def discovery_address(mint: str) -> str:
    return str(_pda(_MAYHEM, b"mayhem-state", bytes(Pubkey.from_string(mint))))


def _accounts(mint: str, signer: str, quote: str) -> list[str]:
    token = Pubkey.from_string(mint)
    program = Pubkey.from_string(TOKEN_2022)
    curve = _pda(_PUMP, b"bonding-curve", bytes(token))
    vault = _pda(_MAYHEM, b"sol-vault")
    keys = [mint, _pda(_PUMP, b"mint-authority"), curve,
            get_associated_token_address(curve, token, program), _pda(_PUMP, b"global"),
            signer, Pubkey.default(), TOKEN_2022, _ASSOCIATED, _MAYHEM,
            _pda(_MAYHEM, b"global-params"), vault, discovery_address(mint),
            get_associated_token_address(vault, token, program),
            _pda(_PUMP, b"__event_authority"), _PUMP]
    if quote:
        _require(quote in (WSOL, USDC))
        keys += [quote, get_associated_token_address(curve, Pubkey.from_string(quote)),
                 TOKEN_PROGRAM]
    return list(map(str, keys))


def _data(value: str) -> bytes:
    # Public Solana RPC encodes the instruction data in base58. The create_v2
    # discriminator never starts with a zero byte, so reject leading padding.
    _require(isinstance(value, str) and 1 <= len(value) <= 1500 and value[0] != "1")
    n = 0
    for ch in value:
        n = n * 58 + _ALPHABET.index(ch)
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def _creator(data: bytes) -> str:
    _require(data.startswith(_V2))
    pos = len(_V2)
    for maximum in (32, 13, 200):
        length = int.from_bytes(data[pos:pos + 4], "little")
        pos += 4
        _require(0 < length <= maximum * 4 and pos + length <= len(data))
        _require(len(data[pos:pos + length].decode("utf-8")) <= maximum)
        pos += length
    tail = data[pos + 32:]
    # Known ordinary SOL and USDC encodings only. No Mayhem, cashback,
    # custom creator fees, holder rewards or undocumented extra arguments.
    _require(len(tail) in (1, 2, 10, 11) and not any(tail))
    return str(Pubkey.from_bytes(data[pos:pos + 32]))


def launch_signer(tx: dict, mint: str, quote: str, block_time: int) -> str:
    """Inspect the Pump-specific evidence. Caller also runs its full tx parser."""
    _require(type(block_time) is int and block_time > 0
             and type(tx["blockTime"]) is int and tx["blockTime"] == block_time
             and quote in (WSOL, USDC))
    message, meta = tx["transaction"]["message"], tx["meta"]
    keys, outer = message["accountKeys"], message["instructions"]
    _require(isinstance(outer, list) and 0 < len(outer) <= 256
             and isinstance(keys, list) and 2 <= len(keys) <= 256)
    # One unambiguous direct creation. A fee payer or a creator argument
    # alone is never enough, nor is a program signing on behalf of a PDA.
    hits = []
    for index, ix in enumerate(outer):
        if ix["programId"] == str(_PUMP) and ix["accounts"][:1] == [mint]:
            hits.append((index, ix))
    _require(len(hits) == 1)
    index, ix = hits[0]
    accounts = ix["accounts"]
    depth = ix.get("stackHeight", 1)
    _require(type(depth) is int and depth == 1 and isinstance(accounts, list)
             and len(accounts) in (16, 19) and (len(accounts) == 19 or quote == WSOL))
    signer = _creator(_data(ix["data"]))
    _require(signer not in (mint, str(Pubkey.default())) and Pubkey.from_string(signer).is_on_curve()
             and Pubkey.from_string(mint).is_on_curve()
             and accounts == _accounts(mint, signer, quote if len(accounts) == 19 else ""))
    _require(len(tx["transaction"]["signatures"]) == 2
             and [k["pubkey"] for k in keys if k["signer"] is True] == [signer, mint]
             and all(k["writable"] is True for k in keys[:2])
             and set(accounts) <= {k["pubkey"] for k in keys})
    # Reject closes, re-creation ambiguity and mint initialization from a
    # different outer instruction. Slot, success, signatures and balances
    # must independently pass the normal finalized creator-history parser.
    before, after = meta["preBalances"], meta["postBalances"]
    _require(isinstance(before, list) and isinstance(after, list)
             and len(before) == len(after) == len(keys) and type(before[1]) is int
             and before[1] == 0 and type(after[1]) is int and 0 < after[1] < 2**64)
    groups = meta["innerInstructions"]
    _require(isinstance(groups, list) and len(groups) <= len(outer))
    seen, matched = set(), 0
    for group in groups:
        parent = group["index"]
        _require(type(parent) is int and 0 <= parent < len(outer) and parent not in seen
                 and isinstance(group["instructions"], list))
        seen.add(parent)
        for child in group["instructions"]:
            if child["programId"] not in (TOKEN_PROGRAM, TOKEN_2022):
                continue
            parsed = child["parsed"]
            if parsed["type"] not in ("initializeMint", "initializeMint2"):
                continue
            info = parsed["info"]
            _require(parent == index and child["programId"] == TOKEN_2022
                     and type(child.get("stackHeight")) is int and child["stackHeight"] == 2
                     and parsed["type"] == "initializeMint2"
                     and info["mint"] == mint and info["mintAuthority"] == accounts[1]
                     and type(info["decimals"]) is int and info["decimals"] == 6
                     and info.get("freezeAuthority") is None)
            matched += 1
    _require(matched == 1)
    return signer
