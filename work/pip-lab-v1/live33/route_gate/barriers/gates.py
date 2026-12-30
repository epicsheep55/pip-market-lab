"""PIP-332. Inert dispatch and public route-plan gates on four synthetic pools.

No application imports. Only the pinned pure selectors and route-accounting
branches are evaluated. No endpoint, decoder, allowance or authorization check
is exercised. Fixture names are symbols, never network identifiers.
"""

from __future__ import annotations
import ast
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as NS


STAGE = Path(__file__).resolve().parents[2] / "operator" / "staged"
PIN = "299710c9a334353c25fc5a2fc4364db3b858c127f1f2e701f64e54e61b505def"
USDC, WSOL, TOKEN, POOL = "USDC", "WSOL", "fiction", "reviewed"
VENUES = ("pumpswap", "raydium")
ASSETS = (USDC, WSOL)
NOW = 1000.0


class Plan(NS):
    pass


class Unavailable(Exception):
    pass


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def projection():
    """Select scheduling conditions before the first public operation."""
    def tree(rel):
        return ast.parse((STAGE / rel).read_bytes())

    def fn(module, name):
        return next(n for n in module.body if getattr(n, "name", "") == name)

    def assign(module, name):
        return next(n for n in module.body if isinstance(n, ast.Assign)
                    and ast.unparse(n.targets[0]) == name)

    p, e, v = (tree(path) for path in ("core/pipeline.py", "data/entry_quotes.py",
                                         "data/route_preview.py"))
    proof, common = tree("agents/proof.py"), tree("agents/common.py")
    parts = [assign(tree("core/limits.py"), "MAX_ENTRY"), assign(proof, "MIGRATION_TTL"),
             assign(p, "CHART_DEFERRED"), assign(e, "_RAYDIUM"), assign(e, "_DEXES"),
             fn(common, "number"), fn(common, "fresh"), fn(proof, "migration_problem"),
             fn(tree("data/feeds.py"), "fee_room"), fn(p, "market_session"),
             fn(p, "chart_blocks_entry"), fn(v, "eligible"), fn(v, "priced"),
             fn(e, "_BridgeMismatch"), fn(e, "_raw"), fn(e, "_reject_split_detour"),
             fn(e, "_route")]

    # Retain the real guard order. Substitute local symbols for two imports,
    # then turn the capture-only awaits into calls to the inert supplier.
    routes = fn(fn(p, "Pipeline"), "_routes")
    imports = {ast.unparse(n) for n in ast.walk(routes) if isinstance(n, ast.ImportFrom)}
    require(imports == {"from live.tokens import USDC", "from core.limits import limits_for"},
            "Unexpected routing imports")

    class Strip(ast.NodeTransformer):
        def visit_ImportFrom(self, node):
            return None

    route_text = ast.unparse(Strip().visit(routes)).replace("async def ", "def ").replace("await ", "")
    parts.append(ast.parse(route_text).body[0])
    # Install the same header checks and pricing checks, stopping before
    # placeholder generation or any request. Do not execute the app coroutine.
    enrich = fn(e, "enrich_quotes")
    guards = []
    for stmt in enrich.body:
        if isinstance(stmt, ast.Try):
            break
        guards.append(stmt)
    lock = next(n for n in ast.walk(enrich) if isinstance(n, ast.AsyncWith))
    require(all(isinstance(n, ast.If) for n in lock.body[:2]), "Preview guard changed")
    refused = next(exc for exc in stmt.handlers if ast.unparse(exc.type) == "Unavailable")
    guards.append(ast.Try(body=lock.body[:2], handlers=[refused], orelse=[], finalbody=[]))
    guards.append(ast.parse('return ("preview" if preview else "narrow" if narrow_bridge '
                            'else "ordinary", int(units))').body[0])
    header = ast.parse("def enrich_quotes(client, c, plan, *, narrow_bridge=False, "
                       "preview=False, usdc=None): pass").body[0]
    header.body = guards
    parts.append(header)
    program = ast.Module(parts, [])
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom, ast.Await, ast.AsyncWith))
                    for n in ast.walk(program)), "Not a pure projection")
    return ast.unparse(program)


def projected():
    program = projection()
    require(sha256(program.encode()).hexdigest() == PIN, "Pinned selectors changed")
    env = dict(USDC=USDC, WSOL=WSOL, TOKEN_PROGRAM="legacy", TOKEN_2022="extended",
               Plan=Plan, Decimal=Decimal, Unavailable=Unavailable, MARKET="market",
               ENTRY_READY="ready", REQUIRED={"SNIPER_EXEC"}, time=NS(time=lambda: NOW),
               mint_address=lambda x: x in {TOKEN, POOL, "bridge1", "bridge2", "other"},
               canonical_pump_address=lambda c: c.canonical, trigger=lambda c: c.trigger,
               rug_issues=lambda c, now: c.risk, recent_sale=lambda c, now: c.sale,
               unreachable=lambda c: False, limits_for=lambda book: NS(max_entry=book["ceiling"]),
               make_plan=lambda c, book: Plan(amount=book["amount"]),
               clear_quote=lambda c, reason: NS(quote_status=reason),
               replace=lambda c, **kw: NS(**(vars(c) | kw)))
    exec(compile(program, "<pinned public gates>", "exec"), env)
    env["route_preview"] = NS(eligible=env["eligible"], priced=env["priced"])
    env["preview_market"] = env["eligible"]
    return env


def fixture(venue="pumpswap", asset=WSOL, **changes):
    # A verified token program on Raydium is no claim of PumpSwap migration.
    return NS(**(dict(source="live", dex_id=venue, quote_mint=asset, mint=TOKEN, pair=POOL,
                      token_program="legacy", mint_check="verified", canonical=True,
                      migration_verified=True if venue == "pumpswap" else None,
                      migration_status="", migration_pool=POOL, migration_mint=TOKEN,
                      migration_source="fixture", migration_at=NOW, price=0.002947,
                      mint_decimals=6, liquidity_usd=100000, risk=False, sale=True,
                      trigger="ready") | changes))


def account(**changes):
    return dict(armed=True, authorized=True, funded=True, entry_strategy="market", connected=True,
                reference_only=False, pending=False, positions=[], mode="live",
                amount=0.50, ceiling=0.80, sol_price=100, usdc_price=1.0) | changes


def select(env, token, book, *, defer=False):
    result = env["_routes"](NS(mode="live"), object(), token, book, defer=defer)
    if type(result) is tuple:
        require(result[1] == 500000, "Wrong raw input")
        return result[0]
    return result.quote_status


def edge(src, dst, raw, out, label, pool, bps=10000):
    return dict(bps=bps, swapInfo=dict(inputMint=src, outputMint=dst, inAmount=str(raw),
                outAmount=str(out), label=label, ammKey=pool))


def legs(c, reverse=False, split=False):
    label = "Pump.fun Amm" if c.dex_id == "pumpswap" else "Raydium CP"
    # Sell the full minimum quantity in the synthetic return leg.
    a, b, raw, out = (TOKEN, USDC, 992500, 495000) if reverse else (USDC, TOKEN, 500000, 1000000)
    if c.quote_mint == USDC:
        return [edge(a, b, raw, out, label, POOL)], (a, b, raw, out)
    audited = (edge(TOKEN, WSOL, raw, 40000, label, POOL) if reverse
               else edge(WSOL, TOKEN, 40000, out, label, POOL))
    src, dst, x, y = (WSOL, USDC, 40000, out) if reverse else (USDC, WSOL, raw, 40000)
    bridge = ([edge(src, dst, x//2, y//2, "Raydium", "bridge1", 5000),
               edge(src, dst, x//2, y//2, "Raydium CLMM", "bridge2", 5000)]
              if split else [edge(src, dst, x, y, "Raydium CLMM", "bridge1")])
    return ([audited] + bridge if reverse else bridge + [audited]), (a, b, raw, out)


def alternatives(env):
    results = {}

    def examine(name, expect, token=None, book=None, defer=False):
        got = select(env, token or fixture(), book or account(), defer=defer)
        require(got.startswith(expect), f"{name}: {got!r} instead of {expect!r}")
        results[name] = got

    for name, changes in {
        "unarmed": dict(armed=False), "not_authorized": dict(authorized=False),
        "reference_only": dict(reference_only=True), "pending": dict(pending=True),
        "one_position": dict(positions=[None])
    }.items():
        examine(name, "ordinary", book=account(**changes))
    examine("three_positions", "Quote skipped", book=account(positions=[None]*3))
    examine("stale", "Quote skipped", book=account(stale=True))
    examine("safety", "Quote skipped", fixture(risk=True))
    examine("independent_sale", "Quote skipped", fixture(sale=False))
    examine("chart", "Quote deferred", fixture(trigger="cold"))
    examine("vote", "Quote deferred", book=account(entry_strategy="original"), defer=True)
    examine("failed_migration", "Quote skipped", fixture(migration_verified=False))
    examine("missing_migration", "ordinary", fixture(migration_verified=None))
    examine("wrong_pool", "ordinary", fixture(migration_pool="other"))
    examine("age_90", "preview", fixture(migration_at=NOW-90))
    examine("age_over_90", "ordinary", fixture(migration_at=NOW-90.125))
    examine("extended_restricted", "preview",
            fixture(token_program="extended", mint_check="verified · restricted routes"))
    examine("extended_wrong_marker", "ordinary", fixture(token_program="extended"))
    examine("extended_raydium", "unsupported venue", fixture("raydium", token_program="extended"))
    examine("asset_not_supported", "unsupported venue", fixture(asset="other"))
    examine("invalid_pool", "missing live token", fixture(pair=TOKEN))
    examine("invalid_precision", "invalid USDC precision", book=account(amount=0.5000001))
    examine("absolute_limit", "invalid screening amount", book=account(amount=1.000001))
    examine("bool_order", "invalid screening amount", book=account(amount=True))
    for rate in (0.995, 1.005):
        examine(f"stable_{rate}", "preview", book=account(usdc_price=rate))
    for rate in (0.994999, 1.005001, None):
        examine(f"reject_{rate}", "entry preview missing", book=account(usdc_price=rate))
    examine("decimal_count", "entry preview missing", fixture(mint_decimals=19))
    examine("preview_before_narrow", "preview", book=account(ceiling=.50))
    # Ordinary fallback can narrow its hints only if the preview was ineligible.
    c = fixture(mint_check="unverified")
    examine("at_ceiling", "narrow", c, account(ceiling=.50))
    examine("below_ceiling", "ordinary", c, account(ceiling=.80))
    examine("fixed_ceiling", "ordinary", c, account(ceiling=1.0))
    examine("missing_conversion", "ordinary", c, account(ceiling=.50, sol_price=None))
    for key, x in (("liquidity_usd", 99999.99), ("price", 0.00294699), ("canonical", False)):
        examine(f"fee_{key}", "ordinary", fixture(mint_check="unverified", **{key: x}),
                account(ceiling=.50))
    return {"checked": len(results), "narrow_controls": [k for k, v in results.items() if v == "narrow"]}


def paths(env, pools):
    passed, refused = [], []

    def probe(c, name, ok, hops, amounts, **options):
        try:
            env["_route"](c, dict(routePlan=hops, **options), *amounts)
        except Unavailable as exc:
            require(not ok, f"Unexpected refusal for {name}: {exc}")
            refused.append(name)
        else:
            require(ok, f"Unexpected acceptance for {name}")
            passed.append(name)

    for c in pools:
        for rev in (False, True):
            hops, amounts = legs(c, rev)
            probe(c, "direct" if c.quote_mint == USDC else "bridge", True, hops, amounts)
            audited = 0 if rev else -1
            for field, value in (("ammKey", "other"), ("label", "unrelated"), ("inAmount", "1")):
                wrong = deepcopy(hops)
                wrong[audited]["swapInfo"][field] = value
                probe(c, field, False, wrong, amounts)
            if c.quote_mint == WSOL:
                probe(c, "split_bridge", True, *legs(c, rev, split=True))
                wrong = deepcopy(hops)
                wrong[-1 if rev else 0]["swapInfo"]["label"] = "Pump.fun Amm"
                probe(c, "non_raydium_bridge", False, wrong, amounts)
            else:
                x, y, raw, out = amounts
                part = edge(x, y, raw//2, out//2, hops[0]["swapInfo"]["label"], POOL, 5000)
                probe(c, "split_audited_hop", False, [part, deepcopy(part)], amounts)
    c = pools[0]
    hops, (a, b, raw, out) = legs(c)
    # A 10-basis-point synthetic platform charge, assessed exactly once.
    terms = dict(feeBps=10, feeMint=a)
    probe(c, "fee_from_output", True, hops, (a, b, raw, out-1000), **terms)
    hops[0]["swapInfo"]["inAmount"] = str(raw-500)
    probe(c, "fee_from_input", True, hops, (a, b, raw, out), **terms)
    probe(c, "double_fee", False, hops, (a, b, raw, out-1000), **terms)
    probe(c, "inconsistent_fee", False, hops, (a, b, raw, out), **terms, platformFee={"feeBps": 9})
    return {"accepted": len(passed), "refused": len(refused), "split_bridges": passed.count("split_bridge")}


def check():
    env = projected()
    profiles = {
        "reference_original": account(entry_strategy="original", reference_only=True, armed=False),
        "unfunded": account(funded=False), "funded_original": account(entry_strategy="original"),
        "funded_market": account(),
    }
    expected = {
        "reference_original": ["ordinary"] * 4,
        "unfunded": ["ordinary"] * 4,
        "funded_original": ["ordinary", "preview", "ordinary", "ordinary"],
        "funded_market": ["preview", "preview", "ordinary", "ordinary"],
    }
    pools = [fixture(v, a) for v in VENUES for a in ASSETS]
    matrix = {name: [select(env, c, book) for c in pools] for name, book in profiles.items()}
    require(matrix == expected, "Dispatch matrix changed")
    return dict(units=500000, columns=[c.dex_id + "_" + c.quote_mint for c in pools],
                matrix=matrix, alternatives=alternatives(env), paths=paths(env, pools))
