"""PIP-465. Exercise the stage from live_cycle through publication, entirely in memory.

Compile only the reviewed routing methods. No installed import is performed.
Every data supplier, time source, evaluation, and publication sink is inert.
The fictional engine emits twelve abstentions and can never approve a purchase.
"""
from __future__ import annotations
import ast
import builtins
from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
import math
from pathlib import Path
import re
from types import SimpleNamespace as NS
import weakref


HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[1] / "operator/staged/core/pipeline.py"
BASELINE = "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687"
PROJECTION = "326fb4b5f28de4358bb5ba323669a0bafba910402cd4da1aa955ef1aab0c4002"
METHODS = {"__init__", "event", "publish", "mark", "_routes", "process", "live_cycle"}
HELPERS = {"trade_samples", "market_session", "chart_blocks_entry", "quote_monitor", "_quote_monitor"}
AGENTS = tuple(f"voter_{i}" for i in range(12))
ORIGINAL = "original"
MARKET = "market"
NOW = 1_800_000_000.0   # artificial wall time, unrelated to the observed cycle


def selected(raw):
    tree = ast.parse(raw)
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    code = [n for n in tree.body if isinstance(n, functions) and n.name in HELPERS]
    code.extend(n for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "CHART_DEFERRED" for t in n.targets))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Pipeline")
    cls.body = [n for n in cls.body if isinstance(n, functions) and n.name in METHODS]
    assert {n.name for n in cls.body} == METHODS
    return (ast.unparse(ast.Module(body=[*code, cls], type_ignores=[])) + "\n").encode()


def stage():
    assert STAGE.resolve() == STAGE and 0 < STAGE.stat().st_size < 150_000
    raw = STAGE.read_bytes()
    source = selected(raw)
    digest = sha256(raw).hexdigest()
    if digest == BASELINE:
        assert source == before()
    return source, digest


def before():
    raw = (HERE / "Before.txt").read_bytes()
    assert sha256(raw).hexdigest() == PROJECTION
    return raw


def replace(obj, **changes):
    return NS(**(vars(obj) | changes))


def inert(*args, **kwargs):
    return None


class FakeAsync:
    # Consume only in-memory suppliers. Never create tasks, clocks or sockets.
    @staticmethod
    async def gather(*coroutines):
        return [await item for item in coroutines]

    @staticmethod
    async def sleep(delay, *, result=None):
        assert delay == 0
        return result

    @staticmethod
    async def to_thread(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    @staticmethod
    def timeout(seconds):
        assert seconds in (35, 14)
        return nullcontext()


def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name == "data.weir_quota" and fromlist == ("search_room",):
        return NS(search_room=lambda *a, **k: nullcontext())
    if name == "live.tokens" and fromlist == ("USDC",):
        return NS(USDC="unit")
    raise RuntimeError("Unexpected import: " + name)


class SinkPath:
    def __init__(self, name=""):
        self.name = name

    def __truediv__(self, name):
        return SinkPath(name)

    def exists(self):
        return False


@lru_cache(maxsize=8)
def support(monitor):
    base = STAGE.parents[1]
    parts = []
    for file, names in [("agents/common.py", {"number", "fresh"}),
                        ("agents/proof.py", {"count", "quote_problem"}),
                        ("core/evidence_status.py", {"describe"})]:
        defs = [n for n in ast.parse((base / file).read_bytes()).body
                if isinstance(n, ast.FunctionDef) and n.name in names]
        assert {n.name for n in defs} == names
        parts.extend(defs)
    if monitor:
        parts.extend(n for n in ast.parse(monitor).body if isinstance(n, ast.FunctionDef))
    return compile(ast.Module(body=parts, type_ignores=[]), "inert_evidence", "exec")


def run_series(source, kinds_list, monitor=b""):
    assert type(kinds_list) is list and 0 < len(kinds_list) <= 32
    assert all(type(batch) is list and len(batch) <= 6 for batch in kinds_list)
    clock = NS(now=NOW)
    book = dict(mode="live", entry_strategy=ORIGINAL, authorized=False, funded=False,
                reference_only=True, connected=False, armed=False, pending=False,
                stale=False, halt_until=0, positions=[], history=[])
    writes, records, published = {}, [], []
    events = Counter()
    all_results = []
    calls, votes = Counter(), Counter()
    batch = None
    kinds = []

    async def scan(held, limit):
        assert held == [] and limit == 3
        events["feed"] += 1
        return batch

    async def screen(client, tokens, _, active, plan_quotes):
        assert plan_quotes is True
        events["screen"] += 1
        marks = len(tokens) + 2
        label = f"{marks}/{marks} USD marks" if not active and tokens else "waiting for candidates"
        return tokens, {"Jupiter": label}

    async def evaluate(token, snapshot, at, **kwargs):
        votes[token.idx] += 1
        decision = NS(approved=False, faults=[], vetoes=["safety"], yes=0,
                      votes=[dict(agent=agent, vote="NO") for agent in AGENTS])
        return decision, NS(amount=0.50)

    async def enrich(client, token, plan, **kwargs):
        assert client is not None and plan.amount == 0.50
        calls[token.idx] += 1
        if token.kind == "reader_exception":
            raise ValueError("simulated reader exception")
        if token.kind in ("complete", "injected"):
            start = clock.now - 10 + token.idx
            return replace(token, quote_status="verified", quote_full=True,
                           quote_at=start, exit_quote_at=start + 2,
                           quote_pool=token.pair, quote_mint_in_scope=token.mint,
                           entry_quote_raw=500000, tokens_quote_raw=1000, return_quote_raw=490000,
                           impact_pct=0.1, quote_usdc_price=None)
        reasons = {"failed": "entry quote timed out", "cooldown": "entry on cooldown",
                   "rejected": "impact on entry · exit quote skipped"}
        assert token.kind in reasons
        return replace(token, quote_status=reasons[token.kind])

    async def passthrough(client, token, **kwargs):
        return token

    async def no_size(client, token):
        return None, ""

    def plan(token, current):
        if token.kind == "planner_exception":
            raise ValueError("simulated plan exception")
        return NS(amount=0.50)

    def write(path, data):
        assert path.name in ("market.json", "signals.json")
        writes[path.name] = deepcopy(data)

    def snapshot():
        return deepcopy(book)

    def deferred(tokens, snapshot, cycle, now):
        return {i for i, token in enumerate(tokens) if token.kind == "deferred"}

    def ordered(tokens, *args, **kwargs):
        # Stress index restoration without importing the real preselector.
        return list(reversed(range(len(tokens))))

    safe_builtins = {n: getattr(builtins, n) for n in (
        "__build_class__", "object", "bool", "callable", "list", "dict", "tuple", "set", "frozenset",
        "len", "enumerate", "zip", "getattr", "hasattr", "isinstance", "any", "all", "range", "type",
        "sum", "min", "max", "float", "int", "str", "next", "Exception", "TimeoutError", "KeyError",
        "ValueError", "OSError", "TypeError", "ArithmeticError", "RecursionError")}
    safe_builtins["__import__"] = fake_import
    env = dict(__name__="inert_stage", __builtins__=safe_builtins, asyncio=FakeAsync, weakref=weakref,
               time=NS(time=lambda: clock.now), os=NS(getpid=lambda: 0, getenv=lambda *a: ""),
               AGENTS=AGENTS, APPROVALS=10, ROLE_NAMES={}, NAMES={}, ORIGINAL=ORIGINAL, MARKET=MARKET,
               MarketFeeds=type("NoRealFeed", (), {}), ReviewSummary=lambda: NS(observe=lambda s: {}),
               FollowUps=lambda: NS(start=inert, measure=lambda *a: {}), market_history=NS(
                   INDEX="index", record_warnings=lambda *a, **k: set(), histories=lambda *a: {},
                   unavailable=lambda *a: NS(current=NS(at=clock.now)), digest=inert),
               load_history=lambda *a: {}, read=lambda *a: {}, write=write, append=lambda p, r: records.append(r),
               _next_cycle_base=lambda *a: 17663, _write_status=lambda p, r: published.append(deepcopy(r)),
               tg_guest=NS(enabled=lambda: False, disconnect=inert, sample_source=inert),
               forget_window=inert, tg_growth=NS(disconnect=inert), screen=screen, enabled=lambda *a: False,
               REQUIRED={"SNIPER_EXEC"}, ENTRY_READY="ready", trigger=lambda c: "no" if c.kind == "chart" else "ready",
               quote_order=ordered, deferred_quotes=deferred, enrich_quotes=enrich,
               clear_quote=lambda c, reason: replace(c, quote_status=reason),
               preview_market=lambda *a: True, fee_room=lambda *a: False, unreachable=lambda c: False,
               rug_issues=lambda c, now: c.audit_at is None, recent_sale=lambda c, now: c.kind != "sale",
               make_plan=plan, skipped=lambda d: "fixture skipped", Decimal=Decimal, math=math, re=re,
               QUOTE_TTL=60, MAX_SLIPPAGE_PCT=0.75, social_complete=lambda *a: False,
               migration_problem=lambda *a: "", dev_complete=lambda *a: False,
               volume_complete=lambda *a: False, _default=lambda *a: "",
               replace=replace, asdict=lambda x: dict(vars(x)), LABELS={}, fingerprint=inert,
               remember=inert, source_summary=lambda *a, **k: {}, opportunity_summary=lambda *a: {},
               cost_preview=lambda *a: {},
               next_delay=lambda *a, **k: 5.0)
    exec(support(monitor), env)
    exec(compile(source, "inert_pipeline", "exec"), env)
    account = NS(snapshot=snapshot, voting_snapshot=snapshot, held=lambda: [])
    pipeline = env["Pipeline"](SinkPath(), account, engine=NS(evaluate=evaluate), run_id="fixture")
    pipeline._complete, pipeline._social, pipeline._public_size = passthrough, passthrough, no_size
    client = object()
    original_route = pipeline._routes

    async def injected(_, token, snapshot, *, defer):
        return await original_route(client, token, snapshot, defer=defer)

    for offset, kinds in enumerate(kinds_list):
        calls.clear()
        votes.clear()
        events.clear()
        records.clear()
        writes.clear()
        published.clear()
        clock.now = NOW + 30 * offset
        use_market = "chart" in kinds or "injected" in kinds
        pipeline._routes = injected if "injected" in kinds else original_route
        book.update(authorized=use_market, funded=use_market, connected=use_market,
                    entry_strategy=MARKET if use_market else ORIGINAL, armed=use_market or "deferred" in kinds,
                    reference_only=not (use_market or "deferred" in kinds), stale="account" in kinds)
        tokens = []
        for idx, kind in enumerate(kinds):
            safety = kind == "safety"
            tokens.append(NS(idx=idx, kind=kind, mint=f"synthetic-{idx}", pair=f"p-{idx}", source="live",
                             symbol=f"test-{idx}", tg_link="", quote_mint="unit", audit_at=None if safety else clock.now,
                             macro_at=clock.now, migration_verified=True, quote_status="", quote_full=False, quote_at=None,
                             exit_quote_at=None, token_program="", mint_check="", dev_at=None, x_at=None, tg_at=None,
                             quote_check="", dev_status="", dev_rugs=0, dev_dumps=0, volume_status="",
                             volume_median_5m=None, tg_status="", x_status="", x_link="", tg_members=None,
                             tg_public_status="", migration_status="",
                             wash_pct=None, price=1.0, change_5m=0, liquidity_usd=1,
                             notes=("RugCheck: ConnectTimeout",) if safety else ()))
        n = len(kinds)
        reports = n - kinds.count("safety")
        sources = {"RugCheck": f"{reports}/{n} reports"}
        if n > reports:
            sources["RugCheck detail"] = f"{n - reports} connection timeout" + ("s" if n - reports > 1 else "")
        batch = NS(candidates=tokens, source="live", charts={}, ticker=[], research_quotes=(), sources=sources)
        feed = NS(scan=scan, client=None if "bypass" in kinds or "injected" in kinds else client)
        original_book = deepcopy(book)
        task = pipeline.live_cycle(feed)
        try:
            task.send(None)
        except StopIteration:
            pass
        else:
            task.close()
            raise AssertionError("An unexpected suspension would escape the inert harness")
        assert events == {"feed": 1, "screen": 1}
        assert original_book == book and published[-1]["portfolio"] == original_book
        assert [r["phase"] for r in published] == ["scanning", "watching"]
        status = published[-1]
        assert status["cycle"] == 17664 + offset and status["paper"] is False
        assert len(records) == len(status["scans"]) == n
        assert all(not r["approved"] and not r["entered"] and len(r["votes"]) == len(AGENTS) for r in records)
        assert votes == Counter(range(n)) and not (set(calls) - set(range(n)))
        assert all(c == 1 for c in calls.values())
        assert [t["idx"] for t in writes["signals.json"]["candidates"]] == list(range(n))
        evidence = [r["evidence"] for r in records]
        assert [t["idx"] for t in evidence] == list(range(n))
        assert all("quote_monitor" not in r and "quote_at" not in r and "exit_quote_at" not in r for r in records)
        rows = [dict(ordinal=t["idx"], calls=calls[t["idx"]], votes=votes[t["idx"]], status=t["quote_status"],
                     full=t["quote_full"], at=t["quote_at"], exit_at=t["exit_quote_at"]) for t in evidence]
        all_results.append(dict(cycle=status["cycle"], monitor=status.get("quote_monitor"), rows=rows,
                                risk_outage=status["risk_outage"], sources=status["sources"],
                                roster=status["roster"], reference_only=all(r["reference_only"] for r in records),
                                inspected=sum(r["quote_coverage"] for r in records),
                                observed_labels=[r["quote_status"] for r in records],
                                status_labels=[r["quote_status"] for r in status["scans"]],
                                connect_timeouts=sum("RugCheck: ConnectTimeout" in t["notes"] for t in evidence)))
    return all_results
