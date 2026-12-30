"""Inert 400000-unit direct Build pair. No application imports or client."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from types import FunctionType, SimpleNamespace as NS


FIXED = Path(__file__).resolve().parents[3]
TRIAL = FIXED / "operator/trial01"
WITNESS = FIXED / "execution/next/witness.py"
WITNESS_PIN = "357596129afa5604c1393c9b35330bb85dbbe5d4f226260a97ba878b149c3f17"
DIFFERENCES = {
    "data/market_checks": "3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76",
    "data/entry_quotes": "bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1",
}


def require(condition, reason):
    if not condition:
        raise AssertionError(reason)


@lru_cache(maxsize=1)
def _components():
    require(__debug__ and sha256(WITNESS.read_bytes()).hexdigest() == WITNESS_PIN, "Witness changed")
    w = run_path(str(WITNESS))
    pins = w["PINS"] | DIFFERENCES
    for name, digest in pins.items():
        require(sha256((TRIAL / (name + ".py")).read_bytes()).hexdigest() == digest, name)
    # The old helper names an earlier stage. Rebind a private copy of just
    # its definition selector. No values or paths in the helper are edited.
    base = w["select"]
    scope = base.__globals__ | dict(TRIAL=TRIAL, PINS=pins, __name__="__main__")
    select = FunctionType(base.__code__, scope)
    pick, constants = w["pick"], w["T"]
    market = select("data/market_checks", "mint_address Unavailable")
    routes = select("live/routes", "*", ata=w["rpc"].ata, **constants)
    preview = select("data/route_preview", "SLIP BUILD eligible params priced measure ImpactLimit",
                     **constants, **pick(w["band"], "Intent Blocked validate_route_price"),
                     **pick(w["proof"], "migration_problem impact_text"),
                     number=w["common"].number, MAX_SLIPPAGE_PCT=w["models"].MAX_SLIPPAGE_PCT,
                     Unavailable=market.Unavailable, canonical_pump_address=w["migration"].canonical_pump_address,
                     parse_build=routes.parse_build, DEXES=routes.DEXES)
    entry = select("data/entry_quotes",
                   "_RAYDIUM _DEXES _BridgeMismatch _raw _reject_split_detour _route _impact",
                   **constants, **pick(market, "Unavailable mint_address"))
    api = dict(**constants, **pick(entry, "_route _raw _impact _BridgeMismatch"),
               **pick(preview, "SLIP BUILD eligible params priced measure ImpactLimit"),
               **pick(market, "Unavailable mint_address"), parse_build=routes.parse_build,
               Candidate=w["models"].Candidate, Plan=w["models"].Plan)
    return w, api


def parser():
    """Return the pinned trial01 route checks and fixtures' common constants."""
    return NS(**_components()[1])


def fixtures():
    """Return fresh mutable JSON bodies, a frozen candidate and a synthetic public point."""
    w, api = _components()
    point, mint, pool = w["owners"]["A"], w["mint"], w["pool"]
    usdc, program = api["USDC"], api["TOKEN_PROGRAM"]
    c = api["Candidate"](
        source="live", mint=mint, symbol="LAB", price=1., observed_at=999., pair=pool,
        dex_id="pumpswap", quote_mint=usdc, token_program=program, mint_check="verified",
        mint_decimals=6, contract_safe=True, migration_verified=True, migration_at=999.,
        migration_mint=mint, migration_pool=pool, migration_source="Solana finalized · PumpSwap",
        liquidity_usd=49000., btc_change_pct=0., sol_change_pct=0., volatility_pct=1.,
        whale_wallets=0, notes=("Synthetic offline control",))
    make = w["direct"].direct_build
    entry = make(False, 400000, 400000, point, program, pool)
    reverse = api["_raw"](entry["otherAmountThreshold"])
    require(reverse == 397000, "Entry minimum")
    exit_body = make(True, reverse, reverse, point, program, pool)
    return dict(candidate=c, point=point, entry=entry, exit=exit_body, usdc=usdc,
                token_program=program)


def challenges():
    """Test unrelated valid bodies as well as inconsistent public amounts."""
    f, p = fixtures(), parser()
    w = _components()[0]
    make = w["direct"].direct_build
    c, point = f["candidate"], f["point"]
    require(w["Pubkey"].from_string(point).is_on_curve() and point != w["owners"]["B"],
            "Expected distinct synthetic public points")
    rejected = 0
    for sell, key, amount in ((False, "entry", 400000), (True, "exit", 397000)):
        src, dst = (c.mint, p.USDC) if sell else (p.USDC, c.mint)
        body = f[key]

        def bound(data, candidate=c, expected=amount):
            return p.measure(data, point, candidate, src, dst, expected, usdc=1.)

        def alternate(*, qty=amount, owner=point, program=c.token_program, pool=c.pair):
            return make(sell, qty, qty, owner, program, pool)

        # A perfectly decodable gross-quantity sale still fails the pair's
        # required input. The same applies to a 500000-unit fixed entry.
        different = 400000 if sell else 500000
        unrelated = alternate(qty=different)
        require(bound(unrelated, expected=different)[0] > 0, "Missing positive control")
        controls = {
            "different valid size": (unrelated, c),
            "other synthetic point": (alternate(owner=w["owners"]["B"]), c),
            "other pool": (alternate(pool=w["pools"]["B"]), c),
            "token program": (alternate(program=p.TOKEN_2022), c),
            "altered minimum": (body | {"otherAmountThreshold": str(int(body["otherAmountThreshold"]) + 1)}, c),
            "altered claim": (body | {"inAmount": str(amount + 1)}, c),
            "unsupported impact": (body | {"priceImpactPct": "0.01001"}, c),
            "no decimals": (body, replace(c, mint_decimals=None)),
            "wrong price": (body, replace(c, price=1.2)),
        }
        for label, (record, candidate) in controls.items():
            try:
                bound(record, candidate)
            except p.Unavailable:
                rejected += 1
                continue
            raise AssertionError(f"{key} accepted {label}")

        # A changed route plan must also fail the separate public route gate.
        detour = deepcopy(body)
        detour["routePlan"][0]["swapInfo"]["ammKey"] = w["pools"]["B"]
        try:
            p._route(c, detour, src, dst, amount, amount)
        except p.Unavailable:
            rejected += 1
        else:
            raise AssertionError("Mismatched audited pool")
    return rejected


def check():
    f, p = fixtures(), parser()
    c, point = f["candidate"], f["point"]
    require(p.eligible(c, 1000.) is True and p.priced(c, 1.) is True, "Ineligible control")
    require(not p.eligible(c, 1089.001) and not p.priced(c, None), "Invalid control admitted")
    raw, amounts = 400000, []
    for key, src, dst, expected in (("entry", p.USDC, c.mint, 397000),
                                    ("exit", c.mint, p.USDC, 394023)):
        body = json.loads(json.dumps(f[key], allow_nan=False))
        nominal = p._raw(body["outAmount"])
        p._route(c, body, src, dst, raw, nominal)
        decoded = p.parse_build(body, point, src, dst, raw, 75, token_program=c.token_program)
        measured, impact = p.measure(body, point, c, src, dst, raw, usdc=1.)
        require(decoded.candidate_pools == {c.pair} and len(decoded.plan) == 1,
                "Wrong synthetic pool")
        require(measured == decoded.minimum == expected and 0 < expected < nominal == raw
                and 0 <= impact <= 1, "Minimum or impact")
        amounts.append([raw, nominal, measured])
        raw = measured
    return dict(amounts=amounts, slippage_bps=p.SLIP, rejected=challenges(), actual_requests=0)


if __name__ == "__main__":
    print(check())
