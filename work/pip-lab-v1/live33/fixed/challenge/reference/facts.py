"""Offline, artificial challenge to the reference facts before any quote.

Only the reviewed trial02 predicates and final screen aggregation run here.
No reader, transport, public-key implementation or app entry point is loaded.
"""

import ast
from dataclasses import dataclass, replace
from email.utils import formatdate, parsedate_to_datetime
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace as NS


HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[2] / "operator" / "trial02"
PINS = {
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "data/market_checks.py": "776495955165b571232ebebf9cc0ee37fda6de89f77cbb145154b315ac893635",
    "data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "data/migration.py": "fda17e49f6c5e224151e967cc180f585bc17a48fa2fafe5dd7473cd92d8b15a9",
    "live/watch.py": "571f91593a89279cd3f601a83a85d1792fe28c1b296d2880ef0ae5966e33e172",
}
NOW = 1700000000
RATE = .9999
ORIGIN = "Solana finalized · PumpSwap"


def check(state, name):
    if not state:
        raise ValueError(name)


def read_source(name):
    p = TRIAL / name
    check(p.resolve() == p, "source path")
    raw = p.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == PINS[name], name)
    return ast.parse(raw)


def primitives():
    env = dict(Candidate=NS, USDC="USDC", WSOL="WSOL", TOKEN_PROGRAM="SPL",
               TOKEN_2022="restricted", MIGRATION_TTL=90, math=math,
               canonical_pump_address=lambda c: c.mint == "coin" and c.pair == "pool")
    for path, names in (("agents/common.py", {"number", "fresh"}),
                        ("agents/proof.py", {"migration_problem"}),
                        ("data/route_preview.py", {"eligible", "priced"}),
                        ("data/market_checks.py", {"screen"})):
        nodes = [n for n in read_source(path).body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
        check(len(nodes) == len(names), "predicate list")
        exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec"), env)
    origin, = [ast.literal_eval(n.value) for n in read_source("data/migration.py").body
               if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "_SOURCE"]
    check(origin == ORIGIN, "verified source label")
    return env


def candidate():
    return NS(source="live", dex_id="pumpswap", quote_mint="USDC", token_program="SPL",
              mint_check="verified", migration_verified=True, contract_safe=True,
              migration_source=ORIGIN, migration_status="", mint="coin", pair="pool",
              migration_mint="coin", migration_pool="pool", migration_at=NOW - 20,
              observed_at=NOW - 10, price=2.3, mint_decimals=0)


def selector(path, pin):
    check(path.resolve() == path, "selection path")
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == pin, "routing changed")
    tree = ast.parse(raw)
    check(all(isinstance(n, (ast.FunctionDef, ast.Expr)) for n in tree.body), "pure selection")
    env = {}
    exec(compile(tree, "reference_selection", "exec"), env)
    return env["preview_rate"]


def proposal(select, env, c, rate=RATE, now=NOW, **callbacks):
    book = dict(mode="live", execution="real", protective_stops_active=False,
                reference_only=True, connected=False, armed=False, authorized=False,
                funded=True, pending=False, positions=[], halt_until=0, stale=[], usdc_price=1.)
    return select(book, c, .75, mode="live", watching=True, disarmed=True, now=now, rate=rate,
                  eligible=callbacks.get("eligible", env["eligible"]),
                  priced=callbacks.get("priced", env["priced"]))


@dataclass(frozen=True)
class ScreenToken:
    mint: str = "coin"
    mint_decimals: int = 0
    price: float = 2.3
    quote_check: str = ""


async def paired(*values):
    return [await item for item in values]


def aggregate(env, slot, raw_marks):
    # Inputs are the artificial results of the two existing upstream observations.
    # The exact screen function is driven to completion without an event loop.
    async def mints(_, candidates):
        return candidates, "1/1 verified", slot

    async def observations(_, requested):
        check(requested == ["coin"], "one synthetic candidate")
        return raw_marks

    env.update(verify_mints=mints, usd_quotes=observations, time=NS(time=lambda: NOW),
               asyncio=NS(gather=paired), replace=replace, rug_issues=lambda *_: ())
    operation = env["screen"](None, [ScreenToken()], 1, False, True)
    try:
        operation.send(None)
    except StopIteration as done:
        return done.value
    raise ValueError("unexpected asynchronous work")


def freshness():
    # Reuse the two local rejection predicates only. No request code runs.
    tree = read_source("data/market_checks.py")
    checks = [n.test for n in ast.walk(tree) if isinstance(n, ast.If) and n.lineno in (81, 94)]
    check(len(checks) == 2, "time checks")
    expr = [compile(ast.Expression(test), "age_check", "eval") for test in sorted(checks, key=lambda x:x.lineno)]
    cases = [(60, 1, 0, True), (60, 1, 1, False), (1, 60, 1, False),
             (59, 59, 1000000000, True), (59, 59, 1000000001, False),
             (0, -5, 0, True), (0, -6, 0, False), (0, 0, -1, False)]
    for age, date_age, elapsed, expected in cases:
        env = dict(ttl=60, age=age, elapsed_ns=elapsed, time=NS(time=lambda: NOW),
                   r=NS(headers={"date": formatdate(NOW-date_age, usegmt=True)}),
                   parsedate_to_datetime=parsedate_to_datetime, _LIMIT=196608)
        accepted = not any(eval(condition, env) for condition in expr)
        check(accepted == expected, "response clock boundary")
    return len(cases)


def verify():
    env = primitives()
    token = ScreenToken()
    mark = {"coin": (token.price, 1000)}
    sol = {"WSOL": (150.0, 1000)}
    usdc = {"USDC": (RATE, 1000)}
    good = aggregate(env, 1000, mark | usdc)
    missing = aggregate(env, 1000, mark | sol)
    late = aggregate(env, 1000, mark | sol | {"USDC": (RATE, 819)})
    ahead = aggregate(env, 1000, mark | sol | {"USDC": (RATE, 1097)})
    check(good == missing == late == ahead, "identical public output")
    check(good[1]["Jupiter"] == "2/3 USD marks" and good[0][0].quote_check == "Jupiter USD 2.3",
          "expected display")
    for block, expected in ((819, 1), (820, 2), (1096, 2), (1097, 1)):
        result = aggregate(env, 1000, mark | {"USDC": (RATE, block)})
        check(result[1]["Jupiter"] == f"{expected}/3 USD marks", "slot boundary")
    check(aggregate(env, None, mark | usdc)[1]["Jupiter"] == "waiting for finalized slot", "slot absent")
    unpegged = aggregate(env, 1000, mark | {"USDC": (.994, 1000)})
    check(unpegged == good, "numeric mark and peg acceptance are distinct")
    for decimals, rate, allowed in ((0, RATE, True), (18, RATE, True), (None, RATE, False),
            (False, RATE, False), (0., RATE, False), (19, RATE, False), (0, None, False),
            (0, .994, False), (0, True, False), (0, .995, True), (0, 1.005, True)):
        check(env["priced"](replace(token, mint_decimals=decimals), rate) is allowed, "unit and peg facts")
    # Inspect the account-field projection without calling its state reader.
    watch = read_source("live/watch.py")
    projection, = [n.iter for n in ast.walk(watch) if isinstance(n, ast.For) and n.lineno == 61]
    keys = {s.value for s in projection.elts if isinstance(s, ast.Constant)}
    check({"as_of", "usdc_price"} <= keys and not {"usdc_at", "usdc_slot", "cycle"} & keys,
          "account rate provenance")
    return dict(identical_public_output=["usable_usdc", "missing_usdc", "block_minus_181",
                "block_plus_97", "out_of_peg"], count=good[1]["Jupiter"], token=good[0][0].quote_check,
                slot_cases=5, unit_and_peg_cases=11, response_age_cases=freshness(),
                account_rate_proves_same_scan=False, requests=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
