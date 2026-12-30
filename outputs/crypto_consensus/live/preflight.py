"""Read-only preflight for a validated Jupiter route. No keys, signer or send method.

The finalized wallet observations and lookup tables must agree with a fresh
confirmed-bank simulation. A successful simulation is not a guarantee of a fill.
"""
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass

from solders.address_lookup_table_account import (
    ID as TABLE_PROGRAM, LOOKUP_TABLE_META_SIZE, LOOKUP_TABLE_MAX_ADDRESSES,
    AddressLookupTable, AddressLookupTableAccount,
)
from solders.compute_budget import set_compute_unit_limit, set_compute_unit_price
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.message import MessageV0, to_bytes_versioned
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.token.state import TokenAccount, TokenAccountState
from solders.transaction import VersionedTransaction

from live.routes import ASSOCIATED, DEX_PROGRAM, SYSTEM, Route, recheck_route
from live.rpc import Rpc, RpcError, ata
from live.tokens import (IMMUTABLE_OWNER, SPL_SIZE, TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL,
                         MintInfo, ata_size, inspect_mint, program_for)

CU_LIMIT = 800_000
CU_PRICE = 20_000  # micro-lamports per CU
FEE_CAP = 50_000
RENT_CAP = 5_000_000
GAS_RESERVE = 1_000_000
U64 = (1 << 64) - 1
MAX_TABLE_BYTES = LOOKUP_TABLE_META_SIZE + LOOKUP_TABLE_MAX_ADDRESSES * 32
# PumpSwap Pool account layouts verified for this narrow route. Identity
# fields occupy the first 203 bytes. Do not infer a price from raw reserves.
# https://github.com/pump-fun/pump-public-docs/blob/main/idl/pump_amm.json
# https://github.com/pump-fun/pump-public-docs/blob/main/docs/PUMP_SWAP_README.md
_PUMP_POOL = bytes.fromhex("f19a6d0411b16dbc")
_POOL_SIZES = (287, 301)


@dataclass(frozen=True, slots=True)
class Prepared:
    message: MessageV0
    last_height: int
    fee: int
    rent: int
    output: int
    slot: int


class PreflightError(ValueError):
    """An unsigned candidate did not meet the checks."""


def _require(ok, reason="Invalid preflight input or RPC response"):
    if not ok:
        raise PreflightError(reason)


def _u(n, minimum=0, maximum=U64):
    _require(type(n) is int and minimum <= n <= maximum)
    return n


def _pub(address):
    _require(type(address) is str and 32 <= len(address) <= 44)
    pub = Pubkey.from_string(address)
    _require(str(pub) == address)
    return pub


def _value(response, floor, ceiling):
    return _u(response["context"]["slot"], floor, ceiling), response["value"]


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _account(row, program, min_len, max_len):
    _require(row["owner"] == program and row["executable"] is False, "Unexpected account program")
    data = row["data"]
    _require(type(data) is list and len(data) == 2 and data[1] == "base64"
             and type(data[0]) is str and len(data[0]) <= 4 * ((max_len + 2) // 3))
    raw = base64.b64decode(data[0], validate=True)
    _require(min_len <= len(raw) <= max_len and _b64(raw) == data[0])
    if "space" in row:
        _require(_u(row["space"]) == len(raw))
    return _u(row["lamports"], 1), raw


def _table(key, row, slot):
    """Decode the real on-chain ALT. Reject deactivated or not-yet-warm entries."""
    _, data = _account(row, str(TABLE_PROGRAM), LOOKUP_TABLE_META_SIZE + 32, MAX_TABLE_BYTES)
    _require((len(data) - LOOKUP_TABLE_META_SIZE) % 32 == 0)
    table = AddressLookupTable.deserialize(data)
    meta = table.meta
    _require(meta.deactivation_slot == U64 and meta.last_extended_slot < slot
             and meta.last_extended_slot_start_index < len(table.addresses),
             "Inactive or unready address table")
    return AddressLookupTableAccount(_pub(key), table.addresses)


def _other_account(row, owner):
    """Cover non-ATA, newly received and delegated balances too."""
    if row is None:
        return
    _require(row["owner"] != TOKEN_2022, "Writable Token-2022 account refused")
    if row["owner"] == TOKEN_PROGRAM:
        _, raw = _account(row, TOKEN_PROGRAM, SPL_SIZE, SPL_SIZE)
        token = TokenAccount.from_bytes(raw)
        _require(owner not in (token.owner, token.delegate, token.close_authority),
                 "Additional writable token account controlled by this wallet")


def _check_loaded(message, tables, loaded):
    """Some RPC nodes also report the resolved account list after execution."""
    if loaded is None:
        return
    available = {t.key: t.addresses for t in tables}
    for role in ("writable", "readonly"):
        expected = [
            str(available[lookup.account_key][index])
            for lookup in message.address_table_lookups
            for index in getattr(lookup, role + "_indexes")
        ]
        _require(loaded[role] == expected, "Address table resolution changed")


def _checked_token(row, mint, owner, program):
    size = ata_size(program)
    lamports, data = _account(row, program, size, size)
    if program == TOKEN_2022:
        _require(data[SPL_SIZE:] == IMMUTABLE_OWNER, "Unexpected Token-2022 account extensions")
    token = TokenAccount.from_bytes(data[:SPL_SIZE])
    _require(str(token.mint) == mint and str(token.owner) == owner
             and token.state == TokenAccountState.Initialized
             and token.delegate is None and token.delegated_amount == 0
             and token.close_authority is None, "Unexpected token account control or identity")
    if mint == WSOL:
        _require(token.is_native is not None and token.is_native > 0
                 and lamports >= token.is_native + token.amount, "Underfunded wrapped SOL")
    else:
        _require(token.is_native is None)
    return token, lamports


def _spl(row, mint, owner, program=TOKEN_PROGRAM):
    """Wallet WSOL must reconcile exactly, including before and after simulation."""
    token, lamports = _checked_token(row, mint, owner, program)
    if mint == WSOL:
        _require(lamports == token.is_native + token.amount, "Unreconciled wrapped SOL")
    return token.amount, lamports


def _create(owner, mint, program=TOKEN_PROGRAM):
    keys = (owner, ata(owner, mint, program), owner, mint, SYSTEM, program)
    metas = [AccountMeta(_pub(key), i == 0, i < 2) for i, key in enumerate(keys)]
    return Instruction(_pub(ASSOCIATED), b"\x01", metas)


def _validate(owner, route, balances, src, dst, amount):
    """Re-bind a parsed route at the preparation boundary."""
    _require(type(route) is Route and _pub(owner).is_on_curve()
             and len({owner, src, dst, WSOL}) == 4 and USDC in (src, dst))
    _require(_u(route.out_amount, 1) >= _u(route.minimum, 1))
    _require(type(route.lookups) is tuple and len(set(route.lookups)) == len(route.lookups) <= 8)
    _require(type(route.setup) is tuple and len(route.setup) <= 2)
    intermediate = recheck_route(route, owner, src, dst, _u(amount, 1))
    quarantine = balances.get("quarantined", {})
    _require(type(quarantine) is dict)
    if quarantine:
        accounts = {str(meta.pubkey) for ix in (route.swap, *route.setup) for meta in ix.accounts}
        accounts.update(route.lookups)
        _require(accounts.isdisjoint(quarantine) and accounts.isdisjoint(quarantine.values()),
                 "Swap references a quarantined token or account")
    writable = {str(meta.pubkey) for meta in route.swap.accounts if meta.is_writable}
    _require(all(not a.is_signer or str(a.pubkey) == owner for a in route.swap.accounts))
    setup = set()
    for ix in route.setup:
        mint = str(ix.accounts[3].pubkey)
        program = program_for(mint, route.token_program)
        _require((mint == dst or intermediate and mint == WSOL) and mint not in setup
                 and ix == _create(owner, mint, program)
                 and ata(owner, mint, program) in writable, "Unsupported token account setup")
        setup.add(mint)
    _require(type(balances["tokens"]) is dict and USDC not in balances["tokens"])
    amounts = {USDC: _u(balances["usdc"])}
    for mint, token in balances["tokens"].items():
        program = token.get("program", TOKEN_PROGRAM)
        account = ata(owner, mint, program)
        _require(token["account"] == account)
        if mint in (src, dst, WSOL):
            _require(program == program_for(mint, route.token_program),
                     "Wallet asset and route token programs differ")
        _require(mint in (src, dst, WSOL) or account not in writable,
                 "Unexpected writable wallet token account")
        amounts[mint] = _u(token["raw"])
    _require(amounts.get(src, 0) >= amount, "Insufficient input tokens")
    return setup, amounts, writable


def _compiled(payer, route, tables, blockhash):
    instructions = [set_compute_unit_limit(CU_LIMIT), set_compute_unit_price(CU_PRICE),
                    *route.setup, route.swap]
    message = MessageV0.try_compile(payer, instructions, tables, blockhash)
    message.sanitize()
    _require(message.header.num_required_signatures == 1 and message.account_keys[0] == payer)
    tx = VersionedTransaction.populate(message, [Signature.default()])
    tx.sanitize()
    wire = bytes(tx)
    _require(len(wire) <= 1232, "Transaction exceeds the v0 packet limit")
    return message, _b64(wire)


def _pump_2022(route, candidate, keys, rows, owner):
    """The only additional Token-2022 write allowed is the inspected PumpSwap vault."""
    pool, = route.candidate_pools
    side, = [leg for leg in route.plan if candidate in (leg.src, leg.dst)]
    quote = side.src if side.dst == candidate else side.dst
    _require(quote in (USDC, WSOL) and side.pool == pool and side.label == "Pump.fun Amm")
    ancillary = dict(zip(keys, rows, strict=True))
    dex = DEX_PROGRAM[side.label]
    _, state = _account(ancillary.pop(pool), dex, min(_POOL_SIZES), max(_POOL_SIZES))
    _require(len(state) in _POOL_SIZES and state[:8] == _PUMP_POOL, "Unsupported pool state")
    base, price_mint = bytes(_pub(candidate)), bytes(_pub(quote))
    derived, bump = Pubkey.find_program_address(
        [b"pool", state[9:11], state[11:43], base, price_mint], _pub(dex))
    lp, _ = Pubkey.find_program_address([b"pool_lp_mint", bytes(derived)], _pub(dex))
    _require(str(derived) == pool and state[8] == bump
             and state[43:139] == base + price_mint + bytes(lp), "Wrong pool identity")
    for mint, program, start in ((candidate, TOKEN_2022, 139), (quote, TOKEN_PROGRAM, 171)):
        key = ata(pool, mint, program)
        _require(state[start:start+32] == bytes(_pub(key)), "Pool vault mismatch")
        vault = ancillary.pop(key)
        # Anyone can credit extra lamports before SyncNative. Require full
        # backing, never attribute the third-party excess to token liquidity.
        # https://solana.com/docs/tokens/basics/sync-native
        token, _ = _checked_token(vault, mint, pool, program)
        _require(token.amount > 0, "Empty or invalid pool vault")
    for row in ancillary.values():
        _other_account(row, owner)


async def _prepare(rpc, owner, route, balances, src, dst, amount, mint_info):
    setup, amounts, writable = _validate(owner, route, balances, src, dst, amount)
    first = _u(balances["slot"], 1)
    ceiling = first + 80  # Allow the finality gap, never arbitrarily old balances.
    mints = (src, dst, WSOL)
    candidate = dst if src == USDC else src
    programs = {m: program_for(m, route.token_program) for m in mints}
    newer = route.token_program == TOKEN_2022
    if newer or mint_info is not None:
        _require(type(mint_info) is MintInfo and mint_info.program == route.token_program,
                 "Missing or conflicting mint verification")
        if candidate in balances["tokens"]:
            _require(_u(balances["tokens"][candidate]["decimals"], 0, 18) == mint_info.decimals,
                     "Wallet decimals differ from mint")
    addresses = [owner, *(ata(owner, m, programs[m]) for m in mints)]
    ancillary = sorted(writable.difference(addresses))
    keys = [*addresses, *route.lookups, *ancillary]
    if newer:
        keys.append(candidate)
    _require(len(set(keys)) == len(keys) <= 100)
    slot, rows = _value(await rpc.call("getMultipleAccounts", [
        keys, {"encoding": "base64", "commitment": "finalized", "minContextSlot": first,
               "dataSlice": {"offset": 0, "length": MAX_TABLE_BYTES}}
    ]), first, ceiling)
    _require(type(rows) is list and len(rows) == len(keys))
    end = 4 + len(route.lookups)
    tables = [_table(key, row, slot) for key, row in zip(route.lookups, rows[4:end], strict=True)]
    if newer:
        # Re-read the mint and vault accounts at the exact same finalized bank.
        _require(inspect_mint(candidate, rows[-1]) == mint_info, "Token-2022 mint changed")
        _pump_2022(route, candidate, ancillary, rows[end:-1], _pub(owner))
    else:
        for row in rows[end:]:
            _other_account(row, _pub(owner))
    sol, _ = _account(rows[0], SYSTEM, 0, 0)
    _require(sol == _u(balances["lamports"]), "Native balance changed")
    before, created = {}, set()
    for mint, row in zip(mints, rows[1:4], strict=True):
        if row is None:
            _require(mint not in balances["tokens"] and not amounts.get(mint, 0),
                     "Token account disappeared")
            if mint == WSOL and addresses[3] not in writable:
                continue
            _require(mint in setup, "Missing token account without approved setup")
            created.add(mint)
        else:
            raw, lamports = _spl(row, mint, owner, programs[mint])
            _require(amounts.get(mint) == raw, "Token balance changed")
            before[mint] = lamports
    sizes = {mint: ata_size(programs[mint]) for mint in created}
    rents = {}
    for size in sorted(set(sizes.values())):
        rents[size] = _u(await rpc.call("getMinimumBalanceForRentExemption", [
            size, {"commitment": "confirmed"}]), 1, RENT_CAP)
    rent = _u(sum(rents[size] for size in sizes.values()), 0, RENT_CAP)
    slot, lifetime = _value(await rpc.call("getLatestBlockhash", [
        {"commitment": "confirmed", "minContextSlot": slot}]), slot, ceiling)
    blockhash = Hash.from_string(lifetime["blockhash"])
    _require(blockhash != Hash.default() and str(blockhash) == lifetime["blockhash"])
    last_height = _u(lifetime["lastValidBlockHeight"], 1)
    message, wire = _compiled(_pub(owner), route, tables, blockhash)
    slot, cost = _value(await rpc.call("getFeeForMessage", [
        _b64(to_bytes_versioned(message)), {"commitment": "confirmed", "minContextSlot": slot}
    ]), slot, ceiling)
    cost = _u(cost, 1, FEE_CAP)
    _require(sol - cost - rent >= GAS_RESERVE, "Insufficient SOL remaining for fees")
    slot, simulated = _value(await rpc.call("simulateTransaction", [wire, {
        "encoding": "base64", "commitment": "confirmed", "minContextSlot": slot,
        "sigVerify": False, "replaceRecentBlockhash": False,
        "accounts": {"addresses": addresses, "encoding": "base64"},
    }]), slot, ceiling)
    _require(simulated["err"] is None and simulated.get("replacementBlockhash") is None,
             "Transaction simulation failed")
    _u(simulated["unitsConsumed"], 1, CU_LIMIT)
    _check_loaded(message, tables, simulated.get("loadedAddresses"))
    if simulated.get("fee") is not None:
        _require(_u(simulated["fee"]) == cost, "Inconsistent network fee")
    after = simulated["accounts"]
    _require(type(after) is list and len(after) == len(addresses))
    _require(_account(after[0], SYSTEM, 0, 0)[0] == sol - rent - cost,
             "Unexpected SOL movement")
    deltas = {}
    for mint, row in zip(mints, after[1:], strict=True):
        # A provider can return null for an address outside the transaction.
        if mint == WSOL and row is None and addresses[3] not in writable:
            continue
        raw, lamports = _spl(row, mint, owner, programs[mint])
        expected = rents[sizes[mint]] if mint in created else before.get(mint)
        _require(expected == lamports, "Unexpected token account rent change")
        deltas[mint] = raw - amounts.get(mint, 0)
    _require(deltas[src] == -amount and deltas[dst] >= route.minimum and deltas.get(WSOL, 0) == 0,
             "Unexpected token movement or slippage")
    height = _u(await rpc.call("getBlockHeight", [
        {"commitment": "confirmed", "minContextSlot": slot}]), 1)
    _require(12 <= last_height - height <= 200, "Invalid or nearly expired transaction")
    return Prepared(message, last_height, cost, rent, deltas[dst], slot)


async def preflight(rpc: Rpc, owner: str, route: Route, balances: dict,
                    m_in: str, m_out: str, amount: int, *, mint_info: MintInfo | None = None) -> Prepared:
    """Prepare an unsigned v0 message. Caller verifies mainnet, mints, risk and USD caps."""
    try:
        async with asyncio.timeout(12):
            return await _prepare(rpc, owner, route, balances, m_in, m_out, amount, mint_info)
    except PreflightError:
        raise
    except RpcError as exc:
        # Carry only local categories across the preflight boundary. Neither
        # provider text nor an unsigned transaction belongs in the session log.
        key = exc.args[0] if len(exc.args) == 1 and type(exc.args[0]) is str else ""
        label = {
            "RPC minimum slot not ready": "Preflight node behind",
            "RPC rate limited": "Preflight rate limited",
            "RPC read timed out": "Preflight timed out",
        }.get(key, "Preflight RPC failure")
        raise PreflightError(label) from None
    except TimeoutError:
        raise PreflightError("Preflight timed out") from None
    except Exception:
        # SDK errors and untrusted responses can include provider credentials or data.
        raise PreflightError("Unable to verify the unsigned swap") from None
