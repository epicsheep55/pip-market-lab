"""PIP-332. Compare the exact trial02 dispatch with one optional branch.
All values are synthetic, including the 1.0 current rate supplied to the selector.
No app imports or real clocks, requests, balances, or orders.
"""

from __future__ import annotations
import ast
from copy import deepcopy
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[2] / "operator/trial02"
PINS = {
    "core/pipeline.py": "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1",
    "data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
}
FLAGS = ("reference_only", "connected", "armed", "authorized", "funded", "pending")
BASE = dict(mode="live", execution="real", protective_stops_active=False, positions=[], stale=[], halt_until=0, reference_only=True,
            connected=False, armed=False, authorized=False, funded=True, pending=False,
            usdc_price=0.9998)
ACTIVE = BASE | dict(connected=True, armed=True, authorized=True, funded=True,
                     reference_only=False, entry_strategy="market")
TOKEN = dict(source="live", dex_id="pumpswap", contract_safe=True, migration_verified=True,
             migration_pool="pool", migration_mint="token", migration_source="Solana finalized · PumpSwap",
             migration_at=1000, observed_at=1000, mint="token", pair="pool", canonical=True,
             token_program="legacy", mint_check="verified", mint_decimals=6, price=0.01,
             quote_mint="WSOL", trigger="ready", sale=True, amount=0.75, fee_room=False,
             reader_error=False)


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


async def capture(client, token, plan, **options):
    guard = options.pop("reference_guard", None)
    if guard is not None:
        require(guard(token, options["usdc"]) is True, "Current proof refused")
        require(guard(NS(**vars(token)), options["usdc"]) is False, "Candidate substitution")
        require(guard(token, 0.9998) is False, "Historical rate accepted")
        options["guarded"] = True
    client.append((plan.amount, tuple(options.items())))
    if token.reader_error:
        raise ValueError("synthetic refusal")
    return "captured"


def projections():
    trees = {}
    for name, pin in PINS.items():
        src = (TRIAL / name).read_bytes()
        require(sha256(src).hexdigest() == pin, name)
        trees[name] = ast.parse(src)
    pipe = trees["core/pipeline.py"]
    helpers = [node for tree in trees.values() for node in tree.body if isinstance(node, ast.FunctionDef)
               and node.name in ("eligible", "priced", "fresh", "number", "migration_problem",
                                 "market_session", "chart_blocks_entry")]
    original, = [n for n in ast.walk(pipe) if getattr(n, "name", "") == "_routes"]
    for node in ast.walk(original):
        if isinstance(node, ast.If):
            # Stub the value and ceiling imported by the original funded path.
            node.body = [s for s in node.body if not isinstance(s, ast.ImportFrom)]
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(original)),
            "Unexpected imports")
    proposed = deepcopy(original)
    proposed.name = "proposed"
    fallback, = [n for n in ast.walk(proposed) if isinstance(n, ast.Try)]
    require(ast.unparse(fallback.body[-1]) == "return await check()", "Ordinary branch moved")
    fallback.body[-1:-1] = ast.parse("""
options = self.select_rate(book, token, plan.amount, mode=self.mode, watching=self.watching,
                           disarmed=lambda: self.disarmed, cycle=1, proof="synthetic",
                           clock=lambda: (1000, 1000000000), reference_usdc=lambda *a, **kw: self.rate,
                           eligible=eligible, priced=priced)
if options is not None:
    return await check(**options)
""").body
    env = dict(USDC="USDC", WSOL="WSOL", TOKEN_PROGRAM="legacy", TOKEN_2022="extended",
               MARKET="market", MIGRATION_TTL=90, REQUIRED={"SNIPER_EXEC"}, ENTRY_READY="ready",
               CHART_DEFERRED="chart", time=NS(time=lambda: 1000),
               trigger=lambda c: c.trigger, canonical_pump_address=lambda c: c.canonical,
               rug_issues=lambda c, now: not c.contract_safe, recent_sale=lambda c, now: c.sale,
               unreachable=lambda c: False, fee_room=lambda c, price: c.fee_room,
               limits_for=lambda b: NS(max_entry=0.75), make_plan=lambda c, b: NS(amount=c.amount),
               enrich_quotes=capture, clear_quote=lambda c, reason: reason)
    exec(compile(ast.Module([*helpers, original, proposed], []), "<inert dispatch>", "exec"), env)
    env["preview_market"] = env["eligible"]
    return env["_routes"], env["proposed"]


def run(fn, book, selector, *, token=None, watching=True, disarmed=True, rate=1.0, defer=False, mode="live"):
    scanner = NS(mode=mode, watching=watching, disarmed=disarmed, rate=rate, select_rate=selector)
    trace = []
    coro = fn(scanner, trace, NS(**(TOKEN | (token or {}))), book, defer=defer)
    try:
        coro.send(None)
    except StopIteration as done:
        require(len(trace) <= 1, "Refusal retried")
        return done.value, trace
    raise AssertionError("Unexpected real wait")

def check():
    old, new = projections()
    selector = run_path(str(HERE.parent / "select_preview.py"))["reference_options"]
    baseline = run(old, BASE, selector)
    require(baseline == ("captured", [(0.75, ())]), "Unexpected reference default")
    preview = (("preview", True), ("usdc", 1.0), ("guarded", True))
    missing = object()
    states = (True, False, None, 0, missing)
    delta = 0
    for indices in product(range(len(states)), repeat=len(FLAGS)):
        book = {k: v for k, v in BASE.items() if k not in FLAGS}
        book.update({k: states[i] for k, i in zip(FLAGS, indices) if states[i] is not missing})
        before, after = run(old, book, selector), run(new, book, selector)
        changed = before != after
        allowed = indices in ((0, 1, 1, 1, 0, 1), (0, 1, 1, 1, 1, 1))
        require(changed == allowed, f"Unexpected dispatch change {indices}")
        if changed:
            require(before == baseline and after == ("captured", [(0.75, preview)]),
                    "Wrong origin, amount or rate")
            delta += 1
    checks = [
        (ACTIVE, {}), (ACTIVE, {"token": {"quote_mint": "USDC"}}),
        (ACTIVE | {"entry_strategy": "original"}, {"token": {"quote_mint": "USDC"}}),
        (ACTIVE, {"token": {"mint_check": "unverified", "fee_room": True}}),
        (ACTIVE, {"token": {"reader_error": True}}), (ACTIVE, {"token": {"trigger": "cold"}}),
        (BASE, {"defer": True}), (BASE, {"rate": None}), (BASE, {"watching": False}),
        (BASE, {"mode": "paper"}), (BASE, {"disarmed": 1}), (BASE, {"disarmed": None}),
        (BASE, {"disarmed": False}), (BASE, {"rate": 1.006}),
        (BASE | {"positions": [None]}, {}), (BASE | {"positions": ()}, {}),
        (BASE | {"entry_strategy": "market"}, {}), (BASE | {"stale": False}, {}),
    ]
    checks.extend((BASE | {k: v}, {}) for k, v in (
        ("execution", "paper"), ("execution", None), ("protective_stops_active", True),
        ("protective_stops_active", 0), ("entry_strategy", "flip12-v1"), ("entry_strategy", None)))
    for key in ("stale", "halt_until", "mode", "positions", "execution", "protective_stops_active"):
        checks.append(({k: v for k, v in BASE.items() if k != key}, {}))
    for k in FLAGS:
        checks.extend((BASE | {k: v}, {}) for v in (1, "false", "true"))
    for k, v in (("sale", False), ("contract_safe", False), ("migration_verified", False),
                 ("migration_verified", None), ("migration_at", 909), ("observed_at", 1001),
                 ("mint_decimals", None), ("amount", .49), ("amount", 1.01), ("amount", .755),
                 ("migration_source", "unknown"), ("canonical", False), ("dex_id", "raydium"), ("quote_mint", "unsupported")):
        checks.append((BASE, {"token": {k: v}}))
    for book, args in checks:
        require(run(old, book, selector, **args) == run(new, book, selector, **args),
                f"Changed non-target branch {book}, {args}")
    for cents in range(50, 101):
        for asset in ("USDC", "WSOL"):
            token = dict(amount=cents/100, quote_mint=asset)
            result = run(new, BASE, selector, token=token)
            require(result == ("captured", [(cents/100, preview)]), "Amount or rate changed")
    refused = run(new, BASE, selector, token={"reader_error": True})
    require(refused == ("Indicative route unavailable", [(0.75, preview)]),
            "Refusal retried or concealed")
    return dict(states=len(states)**len(FLAGS), changed=delta, controls=len(checks),
                cents_and_assets=102, refusal_attempts=len(refused[1]), v3_selected=True, proof_rate=1.0, historical_rate_used=False)
