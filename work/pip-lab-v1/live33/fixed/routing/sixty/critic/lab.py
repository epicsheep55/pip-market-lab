"""Offline Order response lab. Exact staged helpers, no app import, endpoint or real clock."""
from __future__ import annotations
import ast
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from runpy import run_path
from types import SimpleNamespace as R

from solders.pubkey import Pubkey
from solders.token import ID as SPL_ID

HERE = Path(__file__).resolve().parent
OPERATOR = HERE.parents[2] / "operator"
TRIAL = OPERATOR / "trial04"
PINS = {"trial03": "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6",
        "trial04": "7a44529f316da0eff425c6e18678a4247f873781fe2b56b9747586b1655cef7e"}
N = 1_000_000_000
GAP = 2_125_000_000


def need(ok, label):
    if not ok:
        raise AssertionError(label)


def pinned(path, pin):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == pin, ("changed file", path.name))
    return raw


class Scope:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


def subset(raw, wanted=None):
    nodes = []
    for item in ast.parse(raw).body:
        if isinstance(item, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            name = item.name
        elif isinstance(item, ast.Assign):
            name = getattr(item.targets[0], "id", "")
        else:
            continue
        if wanted is None or name in wanted:
            nodes.append(item)
    if wanted is not None:
        need(len(nodes) == len(wanted), ("source projection", wanted))
    tree = ast.Module(nodes, [])
    need(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree)), "nested import")
    return tree


def load(path=None):
    manifests = {t: json.loads(pinned(OPERATOR / (t+".json"), pin)) for t,pin in PINS.items()}
    env = dict(__name__="__main__", re=re, localcontext=localcontext, Decimal=Decimal, D=Decimal,
               field=field, dataclass=dataclass, replace=replace, Fraction=Fraction,
               Pubkey=Pubkey, SPL_ID=SPL_ID, contextmanager=contextmanager, ContextVar=ContextVar,
               asyncio=R(Lock=Scope, timeout=lambda _: Scope()), _COOL={}, _PACING={}, math=math)
    for filename, names in (
            ("core/models.py", "Candidate Plan GAS_USD SWAP_FEE_PCT MAX_SLIPPAGE_PCT"),
            ("core/limits.py", "MAX_ENTRY"),
            ("agents/common.py", "number fresh"),
            ("agents/proof.py", "impact_text migration_problem MIGRATION_TTL"),
            ("live/tokens.py", "USDC WSOL TOKEN_PROGRAM TOKEN_2022"),
            ("live/routes.py", "DEX_PROGRAM DEXES"),
            ("live/admission.py", "Blocked require Intent validate_route_price"),
            ("data/market_checks.py", "Unavailable QUOTE mint_address"),
            ("data/migration.py", "_PUMP _SWAP _pump_pool canonical_pump_address"),
            ("data/entry_quotes.py", "_Pace _SLIP _BATCH_SECONDS _GAP _EXCLUDE _RAYDIUM _DEXES _BridgeMismatch "
                                     "_route _reject_split_detour _raw _impact _reference_check clear_quote "
                                     "_split_seen capture_split _split_code _note_split"),
            ("data/route_preview.py", "SLIP BUILD ImpactLimit params eligible priced")):
        definitions = [subset(pinned(OPERATOR/t/filename, m[filename]), set(names.split()))
                       for t, m in manifests.items()]
        need(ast.dump(definitions[0]) == ast.dump(definitions[1]), ("different helper AST", filename))
        exec(compile(definitions[1], filename, "exec"), env)
    for filename in ("data/reference_rate.py", "data/select_preview.py"):
        need(all(sha256((TRIAL / filename).read_bytes()).hexdigest() == m[filename]
                 for m in manifests.values()), "reference changes")
    env["supply"] = run_path(str(TRIAL/"data/reference_rate.py"))
    env["options"] = run_path(str(TRIAL/"data/select_preview.py"))["reference_options"]
    env["_impact_text"] = env["impact_text"]
    env["route_preview"] = R(**{k: env[k] for k in ("SLIP","BUILD","ImpactLimit","params","eligible","priced")})
    target = path or HERE.parent / "dispatcher.py"
    exec(compile(subset(target.read_bytes()), str(target), "exec"), env)
    return env


def complete(coro):
    try:
        coro.send(None)
    except StopIteration as finished:
        return finished.value
    coro.close()
    raise AssertionError("unexpected external wait")


class Public:
    def __init__(self):
        self.headers, self.params, self.cookies = {}, {}, {}
        self.auth, self.follow_redirects = None, False
        self.extra = {}

    def build_request(self, method, url, **kw):
        return R(method=method, url=url, headers=self.headers | self.extra.get(url, {}))


def address(seed):
    return str(Pubkey.from_bytes(bytes([seed])*32))


def run(e, *, method="Order", amount=.60, rate=1., proof_rate=Decimal(1), client_edit=None, quote="direct",
        amounts=(600000, None), bps=(74,74), thresholds=(None,None), impacts=("0.001","0.001"),
        change=None, refusal=0, placeholder=True, bad_guard=0, pause=(), cooldown=0,
        shift=(0,0), client_missing=False, auth_guard=True, no_transport=False, client_factory=Public):
    client = None if client_missing else client_factory()
    if client_edit:
        client_edit(client, e)
    state = R(wall=1000*N, tick=100*N, guards=0, calls=[], attempts=0, starts=[], sleeps=[], point=0, mistakes=[])
    class Clock:
        time = staticmethod(lambda: state.wall/N)
        monotonic = staticmethod(lambda: state.tick/N)
        time_ns = staticmethod(lambda: state.wall)
        monotonic_ns = staticmethod(lambda: state.tick)
        get_clock_info = staticmethod(lambda name: R(resolution=.001))

    async def sleep(seconds):
        index = len(state.sleeps)
        state.sleeps.append(seconds)
        delay = round(seconds*N)
        dw, dt = pause[index] if index < len(pause) else (delay, delay)
        state.wall += dw
        state.tick += dt
        if cooldown == 2:
            e["_COOL"][client] = {"api.jup.ag": state.tick/N+60}

    def point():
        state.point += 1
        if not placeholder:
            raise e["Unavailable"]("public preview unavailable")
        need(Pubkey.from_string(address(71)).is_on_curve(), "bad inert public point")
        return address(71)

    e["time"] = Clock
    e["asyncio"].sleep = sleep
    e["route_preview"].placeholder = point
    e["_PACING"].clear()
    e["_COOL"].clear()
    if cooldown == 1:
        e["_COOL"][client] = {"api.jup.ag": 160.}
    unit, wsol, mint = e["USDC"], e["WSOL"], address(83)
    base = unit if quote == "direct" else wsol
    pool = str(e["_pump_pool"](Pubkey.from_string(mint), Pubkey.from_string(base))[1])
    c = e["Candidate"](mint,"LAB",1.,999.,pair=pool,quote_mint=base,dex_id="pumpswap",
                       mint_decimals=6,token_program=e["TOKEN_PROGRAM"],mint_check="verified",
                       migration_at=999.,migration_mint=mint,migration_pool=pool,
                       migration_verified=True,migration_source="Solana finalized · PumpSwap",
                       contract_safe=True,liquidity_usd=51000., quote_full=True,quote_status="old",
                       quote_pool="old",quote_mint_in_scope="old",quote_usdc_price=.9999,impact_pct=.1,
                       quote_at=999.,exit_quote_at=999.,entry_quote_raw=9,tokens_quote_raw=9,return_quote_raw=9)
    plan = e["Plan"](amount, .1)
    book = dict(mode="live",execution="real",protective_stops_active=False,reference_only=True,
                connected=False,authorized=False,armed=False,pending=False,positions=[],stale=[],
                halt_until=0,funded=False)
    s = e["supply"]
    stamp = s["Stamp"](1000.,100*N,0,0.)
    proof = s["capture"](c, cycle=41, slot=5000, block=4990, raw_usdc=proof_rate,
                         price_clock=stamp, mint_clock=stamp)
    review = []
    selected = e["options"](book,c,.60,mode="live",watching=True,disarmed=lambda:True,cycle=41,
                            clock=lambda: (Clock.time(),Clock.monotonic_ns()),proof=proof,
                            eligible=e["eligible"],priced=e["priced"],reference_usdc=s["reference_usdc"],
                            on_selected=review.append)
    need(selected and len(review)==1, "synthetic public preflight")
    def guard(token, value):
        state.guards += 1
        if state.guards == bad_guard:
            return 1
        return selected["reference_guard"](token, value)

    def step(src,dst,raw,out,label,key):
        return dict(bps=10000, swapInfo=dict(inputMint=src,outputMint=dst,inAmount=str(raw),
                                             outAmount=str(out),label=label,ammKey=key))

    async def response(bound, verb, url, *, ttl, auth, params):
        state.attempts += 1
        leg = len(state.calls)
        state.calls.append(int(params.get("amount", -1)))
        state.starts.append((state.wall, state.tick))
        if leg > 1:
            state.mistakes.append("extra call")
            raise e["Unavailable"]("no extra reads")
        src, dst = (mint,unit) if leg else (unit,mint)
        raw = state.calls[-1]
        if (bound is not client or verb != "GET" or url != e["QUOTE"] or ttl != 8 or auth is not None
                or url != "https://api.jup.ag/swap/v2/order"
                or set(params) != {"inputMint","outputMint","amount","slippageBps","excludeRouters","excludeDexes"}
                or params["excludeRouters"] != "jupiterz,dflow,okx"
                or (params["inputMint"],params["outputMint"],params["amount"],params["slippageBps"])
                != (src,dst,str(raw),"74")):
            state.mistakes.append("wrong inputs")
        hints = set(params["excludeDexes"].split(",")) & set(e["_RAYDIUM"])
        excluded = ({"Raydium","Raydium CP","Raydium CLMM"} if quote=="direct"
                    else {"Raydium CP","Raydium CLMM"} if leg else {"Raydium CP"})
        if hints != excluded:
            state.mistakes.append("routing hints changed")
        if refusal == leg+1:
            raise e["Unavailable"]("HTTP 429")
        out = raw if amounts[leg] is None else amounts[leg]
        slip = bps[leg]
        minimum = thresholds[leg]
        if minimum is None:
            minimum = (out*(10000-slip)+9999)//10000 if type(slip) is int else (out*9926+9999)//10000
        if quote=="direct":
            path = [step(src,dst,raw,out,"Pump.fun Amm",pool)]
        elif leg:
            path = [step(src,wsol,raw,raw,"Pump.fun Amm",pool), step(wsol,dst,raw,out,"Raydium",address(5))]
        else:
            path = [step(src,wsol,raw,raw,"Raydium",address(5)), step(wsol,dst,raw,out,"Pump.fun Amm",pool)]
        data = dict(router="metis",inputMint=src,outputMint=dst,inAmount=str(raw),outAmount=str(out),
                    otherAmountThreshold=str(minimum),slippageBps=slip,swapMode="ExactIn",
                    priceImpactPct=impacts[leg],routePlan=path)
        if change:
            change(data,leg+1)
        state.wall += shift[leg]
        state.tick += shift[leg]
        return data

    state.row = complete(e["dispatch"](client,c,plan,method=method,usdc=rate,
                          reference_guard=guard if auth_guard else None,request=None if no_transport else response))
    state.review = bool(state.row.quote_full and review[0](state.row,Clock.time(),Clock.monotonic_ns()))
    need(not state.mistakes and state.attempts == len(state.calls), ("handoff mismatch",state.mistakes))
    return state
