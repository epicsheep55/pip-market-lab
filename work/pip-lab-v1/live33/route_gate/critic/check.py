"""Offline PIP-332 route intersection. No provider, app imports, or account code."""
from __future__ import annotations

import ast
import builtins
from copy import deepcopy
from decimal import Decimal, localcontext
from itertools import product
import json
from pathlib import Path
import re
from types import SimpleNamespace as Record


SOURCE = Path(__file__).resolve().parents[2] / "operator" / "staged"
USDC, WSOL, TOKEN, POOL = "USDC", "WSOL", "synthetic-token", "synthetic-pool"
PUMP = "Pump.fun Amm"
RAYS = ("Raydium", "Raydium CLMM", "Raydium CP")


class Refusal(Exception):
    def __init__(self, why, **details):
        super().__init__(why)


def require(test, reason):
    if not test:
        raise ValueError(reason)


def isolated():
    ns = dict(USDC=USDC, WSOL=WSOL, TOKEN=TOKEN, POOL=POOL, BRIDGE_A="bridge-a", BRIDGE_B="bridge-b",
              Unavailable=Refusal, _BridgeMismatch=Refusal, Decimal=Decimal, localcontext=localcontext,
              re=re, TOKEN_PROGRAM="standard", TOKEN_2022="restricted",
              mint_address=lambda p: p in ("bridge-a", "bridge-b"),
              migration_problem=lambda c, now: not c.migration_verified,
              canonical_pump_address=lambda c: c.canonical)
    ns["__builtins__"] = {k: v for k, v in vars(builtins).items() if k in
                          ("type", "int", "float", "bool", "str", "dict", "list", "len", "range",
                           "max", "min", "sum", "all", "any", "zip", "abs", "round", "isinstance",
                           "next", "iter", "set")}
    sources = {
        "tests/test_entry_quotes.py": ({"_step", "_response", "_single_bridge"}, {"TOKENS"}),
        "core/models.py": (set(), {"MAX_SLIPPAGE_PCT"}),
        "agents/common.py": ({"number", "fresh"}, set()),
        "agents/proof.py": ({"count", "quote_problem", "quoted_costs", "route_risk", "impact_text"},
                            {"QUOTE_TTL"}),
        "data/route_preview.py": ({"eligible", "priced"}, {"SLIP"}),
        "data/entry_quotes.py": ({"_raw", "_route", "_impact"}, {"_SLIP", "_RAYDIUM", "_DEXES", "_EXCLUDE"}),
    }
    for name, (funcs, values) in sources.items():
        tree = ast.parse((SOURCE / name).read_text(encoding="utf-8-sig"))
        nodes = [n for n in tree.body if
                 (isinstance(n, ast.FunctionDef) and n.name in funcs) or
                 (isinstance(n, ast.Assign) and len(n.targets) == 1 and
                  isinstance(n.targets[0], ast.Name) and n.targets[0].id in values)]
        require(len(nodes) == len(funcs | values), ("missing selection", name))
        require(not any(isinstance(t, (ast.Import, ast.ImportFrom, ast.Await))
                        for n in nodes for t in ast.walk(n)), ("non-pure selection", name))
        exec(compile(ast.Module(nodes, []), name, "exec"), ns)
        if name != "data/entry_quotes.py":
            continue
        leg, = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_leg"]
        parts = leg.body
        start = next(i for i, n in enumerate(parts) if ast.unparse(n) == "exclude = _EXCLUDE")
        send = next(i for i, n in enumerate(parts) if i > start and isinstance(n, ast.Assign)
                    and isinstance(n.value, ast.Await))
        end = next(i for i, n in enumerate(parts) if i > send and ast.unparse(n) == "impact = _impact(data)")
        # Execute the exclusions and response guards in isolation. The provider call
        # between them is deliberately absent from both selections.
        for key, section in (("filters", parts[start:send]), ("guards", parts[send + 1:end + 1])):
            part = ast.Module(section, [])
            require(not any(isinstance(t, (ast.Await, ast.Import, ast.ImportFrom)) for t in ast.walk(part)), key)
            ns[key] = compile(part, "<inert " + key + ">", "exec")
    ns["_impact_text"] = ns["impact_text"]
    return ns


def check():
    ns = isolated()
    require(ns["_RAYDIUM"] == RAYS and (ns["_SLIP"], ns["SLIP"], ns["MAX_SLIPPAGE_PCT"]) == (74, 75, 1),
            "changed venue or safety limits")

    def exclusions(c, src, narrow=False):
        local = dict(c=c, src=src, narrow_bridge=narrow, alternate="")
        exec(ns["filters"], ns, local)
        return set(local["exclude"].split(","))

    def validate(c, response, src, dst, amount):
        local = dict(ns, c=c, data=response, src=src, dst=dst, raw=amount)
        exec(ns["guards"], local)
        ns["_route"](c, response, src, dst, amount, local["out"])
        return local["minimum"], local["impact"]

    def leg(c, src, amount, via):
        dst = TOKEN if src == USDC else USDC
        data = ns["_response"](dict(inputMint=src, outputMint=dst, amount=str(amount)), c.quote_mint == WSOL)
        if via:
            ns["_single_bridge"](data, via)
        steps = data["routePlan"]
        target = steps[-1 if src == USDC else 0]["swapInfo"]
        target["label"] = PUMP if c.dex_id == "pumpswap" else "Raydium CP"
        minimum, impact = validate(c, data, src, dst, amount)
        labels = {s["swapInfo"]["label"] for s in steps}
        return minimum, impact, labels, data

    matrix = {}
    controls = 0
    for dex, asset in product(("pumpswap", "raydium"), (USDC, WSOL)):
        c = Record(source="live", mint=TOKEN, pair=POOL, dex_id=dex, quote_mint=asset,
                   migration_verified=True, canonical=True, token_program="standard", mint_check="verified",
                   mint_decimals=6, price=0.04)
        eligible = ns["eligible"](c, 1000.0)
        require(eligible == (dex == "pumpswap") and ns["priced"](c, 1.0), "preview eligibility")
        require(not ns["priced"](c, None) and not ns["priced"](c, 1.006), "unpriced preview")
        for key, value in (("canonical", False), ("migration_verified", False), ("mint_check", "")):
            require(not ns["eligible"](Record(**(vars(c) | {key: value})), 1000.0), "unverified preview")
        combinations = list(product(RAYS, repeat=2)) if asset == WSOL else [(None, None)]
        allowed, narrow = [], []
        for buy, sell in combinations:
            units, impact, first, receipt = leg(c, USDC, 500000, buy)
            back, reverse, last, sale = leg(c, TOKEN, units, sell)
            require(units == ns["TOKENS"] * 9926 // 10000 and sale["inAmount"] == str(units), "wrong exit size")
            require(back == (415000 - 415) * 9926 // 10000, "fixture output changed")
            if first.isdisjoint(exclusions(c, USDC)) and last.isdisjoint(exclusions(c, TOKEN)):
                allowed.append((buy, sell))
            if first.isdisjoint(exclusions(c, USDC, True)) and last.isdisjoint(exclusions(c, TOKEN, True)):
                narrow.append((buy, sell))
            record = Record(**vars(c), quote_pool=POOL, quote_mint_in_scope=TOKEN, quote_status="verified",
                            quote_full=True, quote_at=995.0, exit_quote_at=997.0, entry_quote_raw=500000,
                            tokens_quote_raw=units, return_quote_raw=back, quote_usdc_price=None,
                            impact_pct=max(impact, reverse))
            plan = Record(amount=0.5, gas_usd=0.02)
            require(ns["quote_problem"](record, plan, 1000.0) == "", "structural receipt refused")
            require("5%" in ns["route_risk"](record, plan, 1000.0), "poor return silently passed")
        if dex == "pumpswap" and asset == WSOL:
            require(allowed == [(RAYS[0], RAYS[0]), (RAYS[1], RAYS[0])], "default bridge intersection")
            require(narrow == [(RAYS[0], RAYS[1])], "narrow bridge intersection")
            require((RAYS[0], RAYS[1]) not in allowed, "CLMM exit no longer excluded")
        else:
            require(allowed == narrow == combinations, "unexpected venue exclusion")
        matrix[dex + "/" + asset] = dict(path_pairs=len(combinations), initial_pairs=len(allowed),
                                         narrow_pairs=len(narrow), preview_eligible=eligible)
        # Mutate one property in a structurally accepted receipt at a time.
        for fault in ("pool", "venue", "partial", "quantity", "slippage", "threshold", "mode"):
            bad = deepcopy(receipt)
            audited = bad["routePlan"][-1]
            if fault == "pool":
                audited["swapInfo"]["ammKey"] = "wrong"
            elif fault == "venue":
                audited["swapInfo"]["label"] = "wrong"
            elif fault == "partial":
                audited["bps"] = 9999
            elif fault == "quantity":
                bad["inAmount"] = "499999"
            elif fault == "slippage":
                bad["slippageBps"] = 76
            elif fault == "threshold":
                bad.update(slippageBps=75, otherAmountThreshold=str(int(bad["outAmount"]) * 9925 // 10000))
            else:
                bad["swapMode"] = "ExactOut"
            try:
                validate(c, bad, USDC, TOKEN, 500000)
            except Refusal:
                controls += 1
            else:
                raise ValueError(("accepted unsafe route", dex, asset, fault))
    require(controls == 28, "incomplete route challenges")
    # Isolate the exact 1% impact and 95% net-return boundaries from the poor fixture.
    record.return_quote_raw = 515000
    record.impact_pct = 1.0
    require(not ns["route_risk"](record, plan, 1000.0), "exact safety boundary")
    record.return_quote_raw -= 1
    require("5%" in ns["route_risk"](record, plan, 1000.0), "one unit short")
    record.return_quote_raw += 1
    record.impact_pct = 1.000001
    require("Impact" in ns["route_risk"](record, plan, 1000.0), "excess impact")
    return dict(rows=matrix, amount=500000, minimum_units=units, fixture_minimum_back=back,
                rejected_mutations=controls, fresh_pairs=0, provider_calls=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
