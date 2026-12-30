"""Inert execution of the clock, public proof and route guards. No application imports."""
from __future__ import annotations

import ast
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
from pathlib import Path
import re
import runpy
from types import SimpleNamespace as Record


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
STAGE = FIXED / "operator/trial01"
NS = 1_000_000_000
RATE = .9998


def require(valid, message):
    if not valid:
        raise AssertionError(message)


class Unavailable(Exception):
    pass


class Public:
    params = {}
    auth = None
    headers = {}

    def build_request(self, verb, url):
        return Record(headers={})


class Scope:
    def __init__(self, action=lambda: None):
        self.action = action

    async def __aenter__(self):
        self.action()
        return self

    async def __aexit__(self, *args):
        pass


def selected(path, env, names=None):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    nodes = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = node.name
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        else:
            continue
        if names is not None and name not in names:
            continue
        # Preview price and decoder interfaces are replaced by inert stubs.
        if name == "measure":
            node.body = [n for n in node.body if not isinstance(n, ast.ImportFrom)]
        require(not any(isinstance(x, (ast.Import, ast.ImportFrom)) for x in ast.walk(node)),
                ("nested import", path.name, name))
        nodes.append(node)
    if names is not None:
        require(len(nodes) == len(names), (path.name, "source drift", names))
    exec(compile(ast.Module(nodes, []), str(path), "exec"), env)


def environment(original=False, path=None, *, whitelist=True):
    fake_async = Record(Lock=Scope, timeout=lambda seconds: Scope())
    env = dict(__name__="__main__", dataclass=dataclass, field=field, replace=replace,
               Decimal=Decimal, localcontext=localcontext, re=re, asyncio=fake_async,
               Unavailable=Unavailable, _PACING={}, _COOL={}, QUOTE="Order", USDC="U", WSOL="W",
               TOKEN_PROGRAM="standard", TOKEN_2022="restricted", mint_address=lambda value: bool(value),
               canonical_pump_address=lambda c: c.pair == "pool", DEXES="fixture",
               Blocked=ValueError, Intent=lambda *a, **kw: Record(),
               validate_route_price=lambda *a, **kw: None)
    for file, names in (
        ("core/models.py", {"Candidate", "Plan", "MAX_SLIPPAGE_PCT", "SWAP_FEE_PCT", "GAS_USD"}),
        ("core/limits.py", {"MAX_ENTRY"}),
        ("agents/common.py", {"fresh", "number"}),
        ("agents/proof.py", {"impact_text", "migration_problem", "MIGRATION_TTL"}),
        ("data/entry_quotes.py", {"_BridgeMismatch", "_Pace", "_GAP", "_BATCH_SECONDS",
                                  "_SLIP", "_RAYDIUM", "_EXCLUDE", "_DEXES", "_raw", "_route",
                                  "_impact", "_reference_check", "clear_quote", "_reject_split_detour"}),
        ("data/route_preview.py", {"SLIP", "eligible", "priced", "params", "ImpactLimit", "measure"}),
    ):
        selected(STAGE / file, env, names)

    # Read only the set of admitted public response keys. No actual decoder,
    # instructions or signed data are loaded. Other decoder tests belong elsewhere.
    field_path = STAGE / "live/routes.py"
    selected(field_path, env, {"_BUILD_FIELDS"})
    fields = env["_BUILD_FIELDS"]
    require("priceImpactPct" in fields and "priceImpact" not in fields and
            "payload.keys() <= _BUILD_FIELDS" in field_path.read_text(encoding="utf-8-sig"),
            "public response key policy changed")

    def decode(data, point, src, dst, raw, slip, **kwargs):
        require(point == "fixture" and slip == 75, "incorrect synthetic Build method")
        if whitelist and not data.keys() <= fields:
            raise ValueError("unknown response key")
        direct = Record(label="Pump.fun Amm", pool="pool", src=src, dst=dst, bps=10000)
        return Record(candidate_pools={"pool"}, plan=[direct], out_amount=int(data["outAmount"]),
                      minimum=int(data["otherAmountThreshold"]))

    env.update(_impact_text=env["impact_text"], parse_build=decode,
               route_preview=Record(BUILD="Build", **{k: env[k] for k in
                                    ("eligible", "priced", "params", "ImpactLimit", "measure")}))
    if original:
        selected(STAGE / "data/entry_quotes.py", env, {"_leg", "enrich_quotes", "_LEG_SECONDS"})
        async def baseline(client, c, plan, *, method, usdc, reference_guard, request):
            env["_request"] = request
            return await env["enrich_quotes"](client, c, plan, preview=method == "Build",
                                               usdc=usdc, reference_guard=reference_guard)
        env["dispatch"] = baseline
    else:
        selected(path or HERE.parent / "dispatcher.py", env)
    supply = runpy.run_path(str(FIXED / "opportunity/lead/reference_rate.py"))
    choose = runpy.run_path(str(FIXED / "routing/select_preview.py"))["reference_options"]
    return env, supply, choose


def finish(task):
    """Only inert awaitables are supported. Any real suspension fails the test."""
    try:
        task.send(None)
    except StopIteration as result:
        return result.value
    task.close()
    raise AssertionError("unexpected asynchronous work")


def exercise(envs, method, *, reject=0, fault="false", cooldown=0, gap=0, queue=0,
             duration=(0, 0), impact=("0.001", "0.001"), mint_age=0., rate_age=0.,
             pool_age=0., migration_age=0., freeze_wall=False, guard_delay=None,
             no_point=False, refusal=0, mismatch=0, early_wake=False, reverse_fields=None,
             offset=0, short_ns=0, after_guard=None):
    env, supply, choose = envs
    events, starts = [], []
    client = Public()
    tick = 0
    guard_count = 0
    def advance(ns):
        nonlocal tick
        tick += ns

    def wall():
        return 1000. if freeze_wall else 1000. + tick / NS

    def lock():
        advance(queue)

    async def sleep(seconds):
        events.append("sleep")
        advance(0 if early_wake else max(0, round(seconds * NS) - short_ns))
        if cooldown == len(starts) + 1:
            env["_COOL"][client] = {"api.jup.ag": 60.}

    def point():
        events.append("point")
        if no_point:
            raise Unavailable("public preview unavailable")
        return "fixture"

    env["time"] = Record(time=wall, monotonic=lambda: (offset + tick) / NS, monotonic_ns=lambda: offset + tick)
    env["asyncio"].sleep = sleep
    env["route_preview"].placeholder = point
    env["_PACING"].clear()
    env["_COOL"].clear()
    pace = env["_Pace"](lock=Scope(lock), due=(offset + gap) / NS)
    env["_PACING"][client] = pace
    c = env["Candidate"]("test", "TEST", .02, 1000. - pool_age, pair="pool", quote_mint="U",
                         dex_id="pumpswap", mint_decimals=6, token_program="standard",
                         mint_check="verified", contract_safe=True, migration_verified=True,
                         migration_at=1000. - migration_age, migration_pool="pool", migration_mint="test",
                         migration_source="Solana finalized · PumpSwap", quote_full=True,
                         quote_status="old", quote_usdc_price=1., quote_at=999., exit_quote_at=999.,
                         entry_quote_raw=99, tokens_quote_raw=99, return_quote_raw=99,
                         quote_pool="old", quote_mint_in_scope="old", impact_pct=.99)
    plan = env["Plan"](.50, .75)
    book = dict(mode="live", execution="real", protective_stops_active=False, reference_only=True,
                connected=False, armed=False, authorized=False, pending=False, funded=True,
                positions=[], stale=[], halt_until=0, usdc_price=.997)
    proof = supply["capture"](c, cycle=5, slot=1000, block=1000, raw_usdc=Decimal(".9998"),
                              price_clock=supply["Stamp"](1000., offset, 0, rate_age),
                              mint_clock=supply["Stamp"](1000., offset, 0, mint_age))
    reviews = []
    selected_rate = choose(book, c, .50, mode="live", watching=True, disarmed=lambda: True,
                           cycle=5, proof=proof, clock=lambda: (wall(), offset + tick),
                           reference_usdc=supply["reference_usdc"], eligible=env["eligible"],
                           priced=env["priced"], on_selected=reviews.append)
    require(selected_rate and selected_rate["usdc"] == RATE and len(reviews) == 1, "bad initial evidence")

    def guard(candidate, rate):
        nonlocal guard_count
        guard_count += 1
        events.append("guard" + str(guard_count))
        require(candidate is c and type(rate) is float and rate == RATE, "wrong input at guard")
        advance((guard_delay or {}).get(guard_count, 0))
        if reject == guard_count:
            if fault == "throw":
                raise ValueError("synthetic guard failure")
            return 1 if fault == "truthy" else False
        decision = selected_rate["reference_guard"](candidate, rate)
        # Simulate a pause between the last local proof read and return.
        advance((after_guard or {}).get(guard_count, 0))
        return decision

    async def request(which_client, verb, endpoint, *, ttl, auth, params):
        n = len(starts) + 1
        require(n <= 2 and endpoint == method and which_client is client, ("extra or wrong method", n))
        require(verb == "GET" and ttl == 8 and auth is None, "unexpected request interface")
        require(("taker" in params) == (method == "Build"), "wrong method parameter")
        bps = 74 if method == "Order" else 75
        src, dst = ("U", c.mint) if n == 1 else (c.mint, "U")
        raw = 500000 if n == 1 else 25000000 * (10000 - bps) // 10000
        out = 25000000 if n == 1 else 490000
        require((params["inputMint"], params["outputMint"], params["amount"], params["slippageBps"])
                == (src, dst, str(raw), str(bps)), "wrong leg or amount")
        events.append("get" + str(n))
        starts.append(tick)
        advance(duration[n-1])
        events.append("response" + str(n))
        if refusal == n:
            raise Unavailable("HTTP 429")
        if mismatch == n:
            raise env["_BridgeMismatch"]("synthetic bridge mismatch", clmm_detour=False)
        step = dict(label="Pump.fun Amm", ammKey=c.pair, inputMint=src, outputMint=dst,
                    inAmount=str(raw), outAmount=str(out))
        result = dict(router="metis", swapMode="ExactIn", inputMint=src, outputMint=dst,
                      inAmount=str(raw), outAmount=str(out), slippageBps=bps,
                      otherAmountThreshold=str(out * (10000-bps) // 10000),
                      priceImpactPct=impact[n-1], routePlan=[dict(bps=10000, swapInfo=step)])
        if method == "Build":
            result.pop("router")
            result["transactionVersion"] = 0
        if n == 2 and reverse_fields:
            result.update(reverse_fields)
        return result

    row = finish(env["dispatch"](client, c, plan, method=method, usdc=RATE,
                                 reference_guard=guard, request=request))
    return Record(row=row, events=events, starts=starts, guards=guard_count, due=pace.due,
                  review=reviews[0](row, wall(), offset + tick) if row.quote_full else False)
