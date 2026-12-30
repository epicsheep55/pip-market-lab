"""Capture staged quote requests without app imports, instruction handling or network."""
from __future__ import annotations

import ast
import builtins
from contextlib import nullcontext
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from itertools import product
from pathlib import Path
from types import SimpleNamespace as NS

STAGE = Path(__file__).resolve().parents[1] / "operator" / "staged"
USDC, WSOL, TOKEN, POOL = "USDC", "WSOL", "TOKEN", "POOL"
POINT = "<inert-public-point>"
PUMP = "Pump.fun Amm"
RAYS = ("Raydium", "Raydium CLMM", "Raydium CP")
PROFILES = ("watch_original", "funded_original", "funded_market")
MARKETS = tuple(product(("pumpswap", "raydium"), (USDC, WSOL)))
SELECTION = {
    "agents/strength.py": "MARKET ORIGINAL",
    "agents/common.py": "fresh number",
    "agents/proof.py": "count recent_sale migration_problem MIGRATION_TTL",
    "core/models.py": "MAX_SLIPPAGE_PCT MAX_AGE",
    "core/limits.py": "MAX_ENTRY",
    "core/pipeline.py": "market_session Pipeline._routes",
    "data/feeds.py": "fee_room",
    "data/market_checks.py": "QUOTE",
    "data/route_preview.py": "BUILD SLIP eligible priced params",
    "data/entry_quotes.py": ("_GAP _BATCH_SECONDS _LEG_SECONDS _SLIP _RAYDIUM _EXCLUDE "
                             "_leg clear_quote enrich_quotes"),
}


class Unavailable(Exception):
    pass


class Plan(NS):
    pass


class Client:
    params, headers, auth = {}, {}, None

    def build_request(self, method, endpoint):
        return NS(headers={})


class Boundary(BaseException):
    """Stop before interpreting a response. The supplier can also simulate a refusal."""


def need(ok, description):
    if not ok:
        raise AssertionError(description)


@lru_cache(None)
def selection():
    body = []
    for path, names in SELECTION.items():
        tree = ast.parse((STAGE / path).read_bytes())
        for name in names.split():
            part = tree
            for key in name.split("."):
                part, = [n for n in part.body if getattr(n, "name", "") == key
                         or (isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == key)]
            body.append(part)
    # Extract only the ordered public venue labels for the preview query.
    venues = ast.parse((STAGE / "live/routes.py").read_bytes())
    table, = [n.value for n in venues.body if isinstance(n, ast.Assign)
              and ast.unparse(n.targets[0]) == "DEX_PROGRAM"]
    keys = tuple(ast.literal_eval(k) for k in table.keys)
    need(keys == RAYS + (PUMP,), "venue labels changed")
    dexes, = [n for n in venues.body if isinstance(n, ast.Assign)
              and ast.unparse(n.targets[0]) == "DEXES"]
    body.append(dexes)
    module = ast.Module(body, [])
    imports = [ast.unparse(n) for n in ast.walk(module) if isinstance(n, (ast.Import, ast.ImportFrom))]
    need(set(imports) == {"from live.tokens import USDC", "from core.limits import limits_for"},
         "new source dependency")
    identity = sha256((ast.dump(module) + str(keys)).encode()).hexdigest()
    return compile(module, "<staged public selectors>", "exec"), keys, identity


def permitted(params, label):
    if "dexes" in params:
        return label in params["dexes"].split(",")
    return label not in params["excludeDexes"].split(",")


def capture(profile, venue, asset, *, bridges=(RAYS[0], RAYS[0]), fault="", widen=False):
    """Execute request construction. The synthetic supplier honors literal exclusions."""
    code, labels, _ = selection()
    now, reads = [1000.0], []
    clock = NS(time=lambda: now[0], monotonic=lambda: now[0])
    client = Client()
    watch = profile == PROFILES[0]
    token = NS(source="live", mint=TOKEN, pair=POOL, dex_id=venue, quote_mint=asset,
               token_program="standard", mint_check="verified", price=.50, mint_decimals=6,
               migration_verified=True if venue == "pumpswap" else None,
               migration_status="", migration_mint=TOKEN, migration_pool=POOL,
               migration_source="fixture", migration_at=now[0], creator="fixture",
               seller_wallets=1, sale_at=now[0], flow_at=now[0], liquidity_usd=100000)

    async def delay(seconds):
        now[0] += seconds

    async def request(caller, method, endpoint, *, ttl, auth, params):
        need(caller is client and method == "GET" and ttl == 8 and auth is None,
             "unexpected transport options")
        need(endpoint in (g["QUOTE"], g["BUILD"]), "unknown endpoint")
        # A pure counterfactual at the synthetic supplier, never a request.
        if widen:
            need(watch and venue == "pumpswap" and asset == WSOL and endpoint == g["QUOTE"],
                 "counterfactual scope")
            params = dict(params, excludeDexes=g["_EXCLUDE"])
        reads.append(dict(method=method, url=endpoint, ttl=ttl, auth=auth, params=params))
        first = params["inputMint"] == USDC
        side = "entry" if first else "exit"
        if fault == side + "_429":
            raise Unavailable("HTTP 429")
        label = bridges[0 if first else 1]
        if fault == side + "_400" or (asset == WSOL and not permitted(params, label)):
            raise Unavailable("HTTP 400")
        raise Boundary

    def fixture_import(name, *args, **kwargs):
        if name == "live.tokens":
            return NS(USDC=USDC)
        if name == "core.limits":
            return NS(limits_for=lambda b: NS(max_entry=.80))
        raise AssertionError(name)

    g = dict(DEX_PROGRAM=labels, USDC=USDC, WSOL=WSOL, TOKEN_PROGRAM="standard",
             TOKEN_2022="restricted", Plan=Plan, Decimal=Decimal, Unavailable=Unavailable,
             _request=request, time=clock,
             __builtins__=dict(vars(builtins), __import__=fixture_import),
             asyncio=NS(timeout=lambda seconds: nullcontext(), sleep=delay), _COOL={}, _PACING={},
             _Pace=lambda: NS(lock=nullcontext(), due=0, next_alternate=0),
             replace=lambda old, **updates: NS(**(vars(old) | updates)),
             mint_address=lambda value: value in (TOKEN, POOL),
             canonical_pump_address=lambda c: c.dex_id == "pumpswap",
             make_plan=lambda c, b: Plan(amount=.50, gas_usd=.02),
             rug_issues=lambda *args: False, chart_blocks_entry=lambda *args: False)
    exec(code, g)
    g["preview_market"] = g["eligible"]
    g["route_preview"] = NS(BUILD=g["BUILD"], params=g["params"], eligible=g["eligible"],
                            priced=g["priced"], placeholder=lambda: POINT,
                            ImpactLimit=type("ImpactLimit", (Unavailable,), {}))
    public_leg = g["_leg"]

    async def bounded(*args, **kwargs):
        try:
            await public_leg(*args, **kwargs)
        except Boundary:
            # Fixed artificial output per direction. No response or route decoding.
            p = reads[-1]["params"]
            out = 1_000_000 if p["inputMint"] == USDC else 490_000
            return now[0], out * (10_000 - int(p["slippageBps"])) // 10_000, .1
        raise AssertionError("supplier did not stop at request boundary")

    g["_leg"] = bounded
    book = dict(armed=not watch, authorized=not watch, funded=not watch, reference_only=watch,
                pending=False, positions=[], usdc_price=1., sol_price=100.,
                entry_strategy=g["MARKET"] if profile == "funded_market" else g["ORIGINAL"])
    op = g["_routes"](NS(mode="live"), client, token, book)
    try:
        op.send(None)
    except StopIteration as stop:
        result = stop.value
    else:
        raise AssertionError("fixture attempted external suspension")
    if not result.quote_full:
        need(result.entry_quote_raw is result.return_quote_raw is result.tokens_quote_raw is None,
             "partial quote leaked")
    return reads, result
