"""Strict, read-only decoder for a narrow Jupiter /swap/v2/build subset.

The HTTP response is untrusted. Nothing here signs, submits or trusts the API's
blockhash or lookup-table contents. The caller must fetch tables on chain, check
fresh quotes, enforce the USD budget and simulate actual asset deltas.

References:
https://developers.jup.ag/docs/api-reference/swap/build
https://github.com/MeteoraAg/zap-sdk/blob/main/tests/fixtures/jupiter.json
https://github.com/sevenlabs-hq/carbon/tree/main/decoders/jupiter-swap-decoder
https://api.jup.ag/swap/v2/program-id-to-label
"""
from __future__ import annotations

import base64
import re
import struct
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from solders.instruction import AccountMeta, Instruction
from solders.pubkey import Pubkey

from live.rpc import ata
from live.tokens import PROGRAMS, TOKEN_2022, TOKEN_PROGRAM, USDC, WSOL, program_for

JUPITER = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"
EVENT = "D8cy77BBepLMngZx6ZukaTff5hCt1HrWyKk3Hnd9oitf"
SYSTEM = "11111111111111111111111111111111"
ASSOCIATED = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
COMPUTE = "ComputeBudget111111111111111111111111111111"
DEX_PROGRAM = {
    "Raydium": "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8",
    "Raydium CLMM": "CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK",
    "Raydium CP": "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C",
    "Pump.fun Amm": "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA",
}
DEXES = ",".join(DEX_PROGRAM)
# No dynamic routing, ExactOut, token ledgers, fees, or opaque extension data.
_TAGS = {105: "Raydium", 26: "Raydium CLMM", 46: "Raydium CP",
         193: "Pump.fun Amm", 194: "Pump.fun Amm"}
_ROUTE = bytes.fromhex("bb64facc31c4af14")
_SHARED = bytes.fromhex("d19853937cfed8e9")
_HEADER = struct.Struct("<QQHHHI")
_MAX_STEPS = 6
_MAX_ACCOUNTS = 128
_PROTECTED = {TOKEN_PROGRAM, TOKEN_2022, JUPITER, EVENT, SYSTEM, ASSOCIATED, COMPUTE,
              WSOL, USDC, *DEX_PROGRAM.values()}
_BUILD_FIELDS = frozenset({
    "inputMint", "outputMint", "inAmount", "outAmount", "otherAmountThreshold",
    "swapMode", "slippageBps", "priceImpactPct", "routePlan", "computeBudgetInstructions",
    "setupInstructions", "swapInstruction", "cleanupInstruction", "otherInstructions",
    "tipInstruction", "addressesByLookupTableAddress", "blockhashWithMetadata", "transactionVersion",
})


@dataclass(frozen=True, slots=True)
class _Leg:
    label: str
    pool: str
    src: str
    dst: str
    debit: int
    credit: int
    bps: int


@dataclass(frozen=True, slots=True)
class Route:
    swap: Instruction
    out_amount: int
    minimum: int
    lookups: tuple[str, ...]
    impact: float
    setup: tuple[Instruction, ...]
    candidate_pools: frozenset[str]
    token_program: str
    plan: tuple[_Leg, ...]


def _require(ok, reason="Unsupported or inconsistent Jupiter route"):
    if not ok:
        raise ValueError(reason)


def _address(value) -> Pubkey:
    _require(type(value) is str and 32 <= len(value) <= 44 and value.isascii())
    key = Pubkey.from_string(value)
    _require(str(key) == value)
    return key


def _amount(value) -> int:
    _require(type(value) is str and 1 <= len(value) <= 20 and re.fullmatch(r"[1-9][0-9]*", value))
    result = int(value)
    _require(result < 2**64)
    return result


def _ix(raw: dict, program: str, max_accounts: int) -> Instruction:
    _require(type(raw) is dict and len(raw) == 3 and set(raw) == {"programId", "accounts", "data"}
             and raw["programId"] == program and type(raw["accounts"]) is list
             and len(raw["accounts"]) <= max_accounts and type(raw["data"]) is str
             and 0 < len(raw["data"]) <= 256)
    data = base64.b64decode(raw["data"], validate=True)
    _require(base64.b64encode(data).decode("ascii") == raw["data"])
    accounts = []
    for m in raw["accounts"]:
        _require(type(m) is dict and len(m) == 3 and set(m) == {"pubkey", "isSigner", "isWritable"}
                 and type(m["isSigner"]) is bool and type(m["isWritable"]) is bool)
        accounts.append(AccountMeta(_address(m["pubkey"]), m["isSigner"], m["isWritable"]))
    return Instruction(_address(program), data, accounts)


def _match(accounts, spec, protected):
    """Each spec entry is (expected address or None, writable[, signer]).

    None is reserved for venue-owned state, pools and vaults. Never allow a
    privileged user, mint, program or user token account in one of these slots.
    """
    _require(len(accounts) == len(spec))
    for m, (expected, writable, *signer) in zip(accounts, spec):
        actual = str(m.pubkey)
        _require(m.is_writable == writable and m.is_signer == bool(signer and signer[0])
                 and (actual == expected if expected else actual not in protected),
                 "Unexpected account or privileges in Jupiter route")


def _ata(user, mint, candidate_program):
    return ata(user, mint, program_for(mint, candidate_program))


def _setup(payload, owner, output, use_wsol, candidate_program):
    raw = payload["setupInstructions"]
    _require(type(raw) is list and len(raw) <= 2)
    allowed = {output}
    if use_wsol:
        allowed.add(WSOL)
    results = []
    for row in raw:
        ix = _ix(row, ASSOCIATED, 6)
        _require(ix.data == b"\x01" and len(ix.accounts) == 6, "Only idempotent ATA creation allowed")
        mint = str(ix.accounts[3].pubkey)
        _require(mint in allowed, "Unexpected token account setup")
        allowed.remove(mint)
        program = program_for(mint, candidate_program)
        _match(ix.accounts, [(owner, True, True), (ata(owner, mint, program), True), (owner, False),
                             (mint, False), (SYSTEM, False), (program, False)], set())
        results.append(ix)
    return tuple(results)


def _prepare(payload):
    _require(payload.get("cleanupInstruction") is None and payload.get("tipInstruction") is None
             and payload.get("otherInstructions", []) == [], "Extra Jupiter instructions refused")
    prices = payload.get("computeBudgetInstructions", [])
    _require(type(prices) is list and len(prices) <= 1)
    for raw in prices:
        # Do not return or use even a well-formed compute unit price. The caller
        # creates and caps its own compute budget, using its own trusted logic.
        ix = _ix(raw, COMPUTE, 0)
        _require(len(ix.data) == 9 and ix.data[0] == 3)
    tables = payload["addressesByLookupTableAddress"]
    _require(type(tables) is dict and len(tables) <= 8)
    for address, values in tables.items():
        _address(address)
        _require(address not in _PROTECTED and type(values) is list and 1 <= len(values) <= 256)
    return tuple(tables)  # Only the keys. The arrays never enter the message.


def _base_accounts(ix, owner, m_in, m_out, candidate_program=TOKEN_PROGRAM):
    data = ix.data
    _require(data[:8] in (_ROUTE, _SHARED), "Only exact-input route_v2 instructions are supported")
    shared = data[:8] == _SHARED
    _require(candidate_program in PROGRAMS)
    if candidate_program == TOKEN_2022:
        # Shared Token-2022 routes use extra custody account layouts. The
        # supported PumpSwap V4 route is owner-controlled throughout.
        _require(not shared and WSOL not in (m_in, m_out),
                 "Token-2022 requires a supported non-shared route")
    source, dest = _ata(owner, m_in, candidate_program), _ata(owner, m_out, candidate_program)
    authority = owner
    if shared:
        _require(len(data) > 8)
        authority = str(Pubkey.find_program_address([b"authority", data[8:9]], _address(JUPITER))[0])
        spec = [(authority, False), (owner, False, True), (source, True),
                (ata(authority, m_in), True), (ata(authority, m_out), True), (dest, True)]
    else:
        spec = [(owner, False, True), (source, True), (dest, True)]
    spec += [(m_in, False), (m_out, False), (program_for(m_in, candidate_program), False),
             (program_for(m_out, candidate_program), False)]
    if not shared:
        # Reject redirection through the optional destination token account.
        spec.append((JUPITER, False))
    spec += [(EVENT, False), (JUPITER, False)]
    _match(ix.accounts[:len(spec)], spec, set())
    return authority, 9 if shared else 8, ix.accounts[len(spec):]


def _venue(accounts, tag, pool, authority, owner, src, dst, protected, candidate_program):
    """Check the ordered account bindings for each supported CPI step."""
    program = DEX_PROGRAM[_TAGS[tag]]
    _require(pool not in protected)
    source, dest = _ata(authority, src, candidate_program), _ata(authority, dst, candidate_program)
    uses_2022 = TOKEN_2022 in (program_for(src, candidate_program), program_for(dst, candidate_program))
    _require(not uses_2022 or tag in (193, 194), "Unsupported Token-2022 venue or instruction")
    rw, ro = (None, True), (None, False)
    token, user = (TOKEN_PROGRAM, False), (authority, False)
    spec = [(program, False)]
    if tag == 105:  # Raydium AMM v4 swap_v2
        spec += [token, (pool, True), ("5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1", False),
                 rw, rw, (source, True), (dest, True), user]
    elif tag == 46:  # Raydium constant product
        spec += [user, ("GpMZbSM2GgvTKHJirzeGfMFoaZ8UR2X7F4v8vHTvxFbL", False),
                 ro, (pool, True), (source, True), (dest, True), rw, rw, token, token,
                 (src, False), (dst, False), rw]
    elif tag == 26:  # Raydium CLMM, variable tick arrays terminated by Jupiter
        spec += [user, ro, (pool, True), (source, True), (dest, True), rw, rw, rw, token]
        while (len(spec) < len(accounts) and len(spec) < 20
               and str(accounts[len(spec)].pubkey) != JUPITER):
            spec.append(rw)
        _require(len(spec) > 10)
        spec.append((JUPITER, False))
    elif tag in (193, 194):  # PumpSwap V4, no cashback claim or account closure
        _require(authority == owner)
        base, quote = (dst, src) if tag == 193 else (src, dst)
        _require(quote in (WSOL, USDC) and base not in (WSOL, USDC))
        # PumpSwap holds each side in the pool PDA's associated account.
        # Authenticate both vaults for the Token-2022 subset, including the
        # original-SPL WSOL or USDC quote. A shared or arbitrary vault fails.
        vaults = ([(ata(pool, base, candidate_program), True), (ata(pool, quote), True)]
                  if uses_2022 else [rw, rw])
        spec += [(pool, True), (owner, True),
                 ("ADyA8hdefvWN2dbGGWFotbzWxrAvLW83WG6QCVXvJKqw", False),
                 (base, False), (quote, False), (ata(owner, base, candidate_program), True),
                 (ata(owner, quote), True), *vaults, (candidate_program, False), token,
                 (SYSTEM, False), rw, ro, rw,
                 ("GS4CU59F31iL7aR2Q8zVS8DRrcRnXX1yjQ66TqNVQnaR", False),
                 (program, False), (owner, True, True), (JUPITER, False)]
    else:
        raise ValueError("Unsupported venue")
    _match(accounts[:len(spec)], spec, protected)
    # An opaque state or vault cannot double as another writable venue slot.
    writes = [m.pubkey for m in accounts[:len(spec)] if m.is_writable and str(m.pubkey) != owner]
    _require(len(writes) == len(set(writes)), "Duplicate writable venue accounts")
    return accounts[len(spec):]


def _plan(items):
    result = []
    for item in items:
        _require(type(item) is dict and len(item) <= 3 and type(item["bps"]) is int)
        step = item["swapInfo"]
        _require(type(step) is dict and len(step) <= 8)
        result.append(_Leg(step["label"], step["ammKey"], step["inputMint"], step["outputMint"],
                           _amount(step["inAmount"]), _amount(step["outAmount"]), item["bps"]))
    return tuple(result)


def _steps(items, ix, offset, accounts, authority, owner, m_in, m_out, amount, out_amount,
           candidate_program):
    data, count = ix.data, len(items)
    protected = {*_PROTECTED, owner, authority, m_in, m_out}
    protected.update(ata(user, mint, p) for user in (owner, authority)
                     for mint in (m_in, m_out, WSOL) for p in PROGRAMS
                     if program_for(mint, p) == p)
    # Jupiter numbers the source 0 and the final mint len(routePlan). Support
    # split paths, but only WSOL can be an intermediate asset.
    mints = {0: m_in, count: m_out}
    candidate = m_out if m_in == USDC else m_in
    candidate_pools = set()
    fractions, balances = defaultdict(int), defaultdict(int)
    portions = []
    balances[0] = amount
    for item in items:
        tag = data[offset]
        _require(tag in _TAGS, "Unsupported Jupiter swap venue or version")
        offset += 1
        if tag in (193, 194):
            _require(data[offset] == 0, "Closing a Pump account is not allowed")
            offset += 1
        bps, start, end = struct.unpack_from("<HBB", data, offset)
        offset += 4
        _require(type(item) is _Leg and type(item.bps) is int and item.bps == bps
                 and 0 < bps <= 10000 and 0 <= start < end <= count and start in mints)
        _require(item.label == _TAGS[tag])
        source, dest = item.src, item.dst
        if end != count:
            _require(WSOL not in (m_in, m_out) and start == 0)
            mints[end] = WSOL
        _require(mints[start] == source and mints[end] == dest and source != dest)
        fractions[start] += bps
        _require(all(type(n) is int and 0 < n < 2**64 for n in (item.debit, item.credit)))
        debit = item.debit
        portions.append((start, debit, bps))
        balances[start] -= debit
        balances[end] += item.credit
        _require(balances[start] >= 0)
        pool = item.pool
        _address(pool)
        accounts = _venue(accounts, tag, pool, authority, owner, source, dest, protected,
                          candidate_program)
        # The decoded instruction now proves both the pool and the traded mints.
        # A USDC–WSOL bridge has no exposure to the candidate.
        if candidate in (source, dest):
            _require(candidate_program != TOKEN_2022 or not candidate_pools,
                     "Token-2022 requires a single candidate leg")
            if candidate_program == TOKEN_2022:
                quote = source if dest == candidate else dest
                # A bridge may not use the PumpSwap pool or its vaults as
                # opaque accounts in a separate instruction step.
                for key in (pool, ata(pool, candidate, TOKEN_2022), ata(pool, quote)):
                    _require(sum(str(meta.pubkey) == key for meta in ix.accounts) == 1,
                             "Token-2022 pool account reused")
            candidate_pools.add(pool)
    _require(offset == len(data) and not accounts, "Unexpected extra accounts or instruction bytes")
    _require(balances.pop(count) == out_amount and all(n == 0 for n in balances.values())
             and set(fractions) == set(balances) and all(v == 10000 for v in fractions.values()),
             "Inconsistent route plan amounts")
    for start, debit, bps in portions:
        group = [n for index, n, _ in portions if index == start]
        # A final split may absorb the other steps' sub-unit rounding.
        _require(abs(debit * 10000 - bps * sum(group)) <= (len(group) - 1) * 10000,
                 "Split amounts do not match the encoded basis points")
    _require(candidate_pools, "Route does not touch the candidate")
    return len(mints) > 2 and owner == authority, frozenset(candidate_pools)


def recheck_route(route: Route, owner: str, src: str, dst: str, amount: int) -> bool:
    """Re-bind every CPI account and the decoded plan immediately before compiling."""
    ix = route.swap
    _require(type(route.plan) is tuple and str(ix.program_id) == JUPITER
             and route.token_program in PROGRAMS and 0 <= route.impact <= .01)
    authority, begin, rest = _base_accounts(ix, owner, src, dst, route.token_program)
    quantity, out, slip, fee, surplus, count = _HEADER.unpack_from(ix.data, begin)
    _require(quantity == amount and out == route.out_amount and 1 <= slip <= 100
             and route.minimum == (out * (10000 - slip) + 9999) // 10000
             and fee == surplus == 0 and 1 <= count == len(route.plan) <= _MAX_STEPS,
             "Route no longer matches the order")
    intermediate, pools = _steps(route.plan, ix, begin + _HEADER.size, rest, authority, owner,
                                 src, dst, amount, out, route.token_program)
    _require(route.candidate_pools == pools, "Candidate pool changed")
    return intermediate


def parse_build(payload: dict, owner: str, input_mint: str, output_mint: str,
                amount: int, slippage_bps: int, *, token_program: str = TOKEN_PROGRAM) -> Route:
    """Validate a v0 build against the locally chosen exact input. Refuse unknown shapes."""
    try:
        _require(type(payload) is dict and len(payload) <= len(_BUILD_FIELDS) and payload.keys() <= _BUILD_FIELDS
                 and type(payload["transactionVersion"]) is int and payload["transactionVersion"] == 0
                 and payload["swapMode"] == "ExactIn")
        _require(_address(owner).is_on_curve() and owner not in _PROTECTED
                 and len({owner, input_mint, output_mint}) == 3 and USDC in (input_mint, output_mint))
        for mint in (input_mint, output_mint):
            _address(mint)
            _require(mint not in _PROTECTED or mint in (USDC, WSOL))
        _require(type(amount) is int and type(slippage_bps) is int and 1 <= slippage_bps <= 100
                 and payload["inputMint"] == input_mint and payload["outputMint"] == output_mint
                 and _amount(payload["inAmount"]) == amount
                 and type(payload["slippageBps"]) is int and payload["slippageBps"] == slippage_bps,
                 "Quote does not match the order")
        out, minimum = _amount(payload["outAmount"]), _amount(payload["otherAmountThreshold"])
        _require(minimum == (out * (10000 - slippage_bps) + 9999) // 10000,
                 "Invalid slippage threshold")
        impact = payload["priceImpactPct"]
        _require(type(impact) is str and len(impact) <= 36
                 and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", impact)
                 and Decimal(impact).copy_abs() <= Decimal("0.01"), "Invalid or excessive price impact")
        lookups = _prepare(payload)
        ix = _ix(payload["swapInstruction"], JUPITER, _MAX_ACCOUNTS)
        auth, begin, rest = _base_accounts(ix, owner, input_mint, output_mint, token_program)
        raw_in, raw_out, slip, fee, extra, count = _HEADER.unpack_from(ix.data, begin)
        items = payload["routePlan"]
        _require((raw_in, raw_out, slip, fee, extra) == (amount, out, slippage_bps, 0, 0)
                 and type(items) is list and 1 <= count == len(items) <= _MAX_STEPS,
                 "Order differs from encoded Jupiter instruction")
        plan = _plan(items)
        intermediary, pools = _steps(plan, ix, begin + _HEADER.size, rest, auth, owner,
                                     input_mint, output_mint, amount, out, token_program)
        setup = _setup(payload, owner, output_mint, intermediary, token_program)
        return Route(ix, out, minimum, lookups, abs(float(impact)), setup, pools, token_program, plan)
    except (KeyError, IndexError, TypeError, AttributeError, ArithmeticError, struct.error):
        raise ValueError("Malformed Jupiter build") from None
