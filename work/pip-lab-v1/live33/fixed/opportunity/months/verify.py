"""Screen projection only, synthetic returns, no app imports. Python 3.12 -B -I -S."""
import __future__
import ast
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace as Obj
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[2] / "operator/trial02"
NOW = 10_000.0


def require(test, why):
    if not test:
        raise ValueError(why)


def source(path):
    return ast.parse((TRIAL / path).read_text(encoding="utf-8-sig"))


def functions(nodes):
    return {n.name: n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def definitions(module, names):
    table = functions(module.body)
    table.update((n.targets[0].id, n) for n in module.body if isinstance(n, ast.Assign)
                 and isinstance(n.targets[0], ast.Name))
    return [table[key] for key in names.split()]


def trace(feeds):
    fns = functions(ast.walk(source("core/pipeline.py")))
    graph = []
    for name, start, stop in (("live_cycle", 1031, 1045), ("process", 624, 641),
                              ("_routes", 489, 536)):
        graph.extend(n for n in fns[name].body if start <= n.lineno <= stop)
    calls = [n for item in graph for n in ast.walk(item) if isinstance(n, ast.Call)]
    screen, = [n for n in calls if ast.unparse(n.func) == "screen"]
    require(ast.unparse(screen.args[-2]) == "bool(self.account.snapshot().get('authorized'))"
            and ast.literal_eval(screen.args[-1]) is True, "screen arguments")
    options = [ast.unparse(n) for n in calls if ast.unparse(n.func) == "check"]
    require("check(preview=True, usdc=book.get('usdc_price'))" in options and "check()" in options,
            "quote source changed")
    text = "\n".join(ast.unparse(n) for n in graph)
    for needle in ("batch.candidates = candidates", "batch.sources.update(checks)",
                   "self._complete(client, c)", "self.account.voting_snapshot()",
                   "self._routes(client, tokens[i], book, defer=i in deferred)",
                   "not book.get('reference_only')", "enrich_quotes(client, token, plan, **options)"):
        require(needle in text, needle)
    require(text.count("'usdc_price'") == 1, "additional conversion path")
    src = functions(ast.walk(feeds))
    require("min(now - age, date)" in ast.unparse(src["_fetch"]) and
            "_deepest_quotes(data, mints, at)" in ast.unparse(src["_quotes"]),
            "DEX timestamp path")
    return graph


async def both(*awaitables):
    return [await item for item in awaitables]


def finish(task):
    try:
        task.send(None)
    except StopIteration as done:
        return done.value
    finally:
        task.close()
    raise ValueError("unexpected asynchronous dependency")


def build():
    feeds = source("data/feeds.py")
    graph = trace(feeds)
    nodes = (definitions(source("core/models.py"), "MAX_AGE Candidate")
             + definitions(source("agents/common.py"), "number fresh")
             + definitions(feeds, "_num _count _map _PricedPool _priced_pool _candidate _quote")
             + definitions(source("data/market_checks.py"),
                           "Unavailable _blocked verify_mints usd_quotes screen"))
    module = ast.Module(nodes, [])
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(module)), "import")
    digest = sha256(ast.dump(ast.Module(nodes+graph, [])).encode()).hexdigest()

    async def reply(client, method, target, **kw):
        client.calls.append(method)
        if method == "POST" and target == "mint":
            request = kw["json"]
            require(request["params"][1]["commitment"] == "finalized", "commitment")
            return dict(id=request["id"], jsonrpc="2.0",
                        result=dict(context=dict(slot=client.slot), value=list(client.decimals)))
        require(method == "GET" and target == "marks", "unexpected request")
        return {key: dict(usdPrice=price, blockId=client.slot) for key, price in client.marks.items()}

    def decode(mint, value):
        if value is None:
            raise ValueError("artificial failed inspection")
        return Obj(program="program", decimals=value)

    env = dict(__name__="__main__", dataclass=dataclass, replace=replace, NamedTuple=NamedTuple,
               re=re, math=math, asyncio=Obj(gather=both), time=Obj(time=lambda: NOW),
               os=Obj(urandom=lambda n: bytes(n), getenv=lambda name: None),
               _request=reply, inspect_mint=decode, SOLANA="mint", PRICE="marks",
               USDC="unit", WSOL="base", TOKEN_PROGRAM="program", TOKEN_2022="other",
               LABELS={}, mint_address=bool, _address=lambda s: s, token_links=lambda x: {},
               rug_issues=lambda *args: ())
    exec(compile(module, "<trial02>", "exec", flags=__future__.annotations.compiler_flag,
                 dont_inherit=True), env)
    seeds = [env["_quote"](dict(baseToken=dict(address=key), pairAddress="pool"+key,
                  priceUsd=str(i+1), chainId="solana", dexId="pumpswap",
                  quoteToken=dict(address="unit")), NOW-5-i) for i, key in enumerate(("a", "b"))]
    marks = {"unit": 1., "base": 2., "a": 3., "b": 4.}

    def screen(*, prices=marks, decimals=(6, 9), slot=1000, active=False):
        client = Obj(calls=[], marks=prices, decimals=decimals, slot=slot)
        tokens, labels = finish(env["screen"](client, seeds, 1, active, True))
        require(client.calls == (["POST"] if active else ["POST", "GET"]), "fixture calls")
        for c, sr in zip(tokens, seeds, strict=True):
            require((c.mint, c.pair, c.price, c.observed_at) == (sr.mint, sr.pair, sr.price, sr.observed_at),
                    "DEX evidence overwritten")
            require(c.quote_usdc_price is c.quote_at is c.exit_quote_at is None, "early binding")
        return tokens, labels

    full = screen()
    require(full[1]["Jupiter"] == "4/4 USD marks", "all marks")
    require([c.mint_decimals for c in full[0]] == [6, 9], "decimals")
    require(full == screen(prices=marks | {"unit": 1.001}), "conversion projected")
    require(full == screen(slot=1020), "slot projected")
    missing_unit = screen(prices={k: v for k, v in marks.items() if k != "unit"})
    missing_base = screen(prices={k: v for k, v in marks.items() if k != "base"})
    require(missing_base == missing_unit and missing_unit[1]["Jupiter"] == "3/4 USD marks",
            "partial availability")
    mixed = screen(decimals=(6, None))
    require(mixed[1]["Jupiter"] == full[1]["Jupiter"] and mixed[0][1].mint_decimals is None
            and mixed[0][1].contract_safe is False and mixed[0][0].mint_decimals == 6,
            "mark count cannot establish mint success")
    failed = screen(slot=None)
    require(all(c.mint_decimals is None and c.contract_safe is False for c in failed[0])
            and failed[1]["Jupiter"] == "waiting for finalized slot", "slot failure")
    require(screen(prices={})[1]["Jupiter"] == "0/4 USD marks", "no marks")
    require(all(c.quote_check == "wallet preflight only" for c in screen(active=True)[0]), "active mode")
    require([env["fresh"](c.observed_at, NOW + 115, env["MAX_AGE"]) for c in full[0]]
            == [True, False], "original DEX clock")
    return dict(source_ast_sha256=digest, screen_cases=9, dex_clocks_preserved=2,
                same_output_different_usdc=True, same_output_opposite_missing_asset=True,
                full_marks_failed_mint=1, bound_usdc_before_quote=0)


def verify():
    result = build()
    require(result["source_ast_sha256"] == "ec9e0c309ceab18bc2c572841a26893e124f8a83ea4d03e2fd281e55131ba0a0",
            "trial02 projection changed")
    return result


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
