"""Read-only source and seal checks. No imported application or evaluated source."""

from __future__ import annotations

import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


FIXED = Path(__file__).resolve().parents[3]
OP = FIXED / "operator"
STUDY = OP / "study"
HASH03 = "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"
HASH02 = "e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04"
SEALS = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
FILES = ("core/limits.py", "core/models.py", "core/portfolio.py", "core/pipeline.py",
         "agents/trade.py", "agents/risk.py", "agents/proof.py", "data/select_preview.py",
         "data/entry_quotes.py", "data/route_preview.py", "data/market_checks.py",
         "data/recheck.py")


def need(ok, label):
    if not ok:
        raise AssertionError(label)


def read(path, digest):
    data = path.read_bytes()
    need(sha256(data).hexdigest() == digest, path.name)
    return data


def function(tree, name):
    found = [n for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    need(len(found) == 1, name)
    return found[0]


def contains(tree, *expressions):
    nodes = {ast.dump(n) for n in ast.walk(tree) if isinstance(n, ast.expr)}
    for expression in expressions:
        need(ast.dump(ast.parse(expression, mode="eval").body) in nodes, expression)


def literal(tree, name):
    node = next(n for n in tree.body if isinstance(n, ast.Assign)
                and ast.unparse(n.targets[0]) == name)
    return ast.literal_eval(node.value)


def calls(tree, name):
    return sorted((n for n in ast.walk(tree) if isinstance(n, ast.Call)
                   and ast.unparse(n.func) == name), key=lambda n: n.lineno)


def arguments(call):
    return {k.arg: k.value for k in call.keywords}


def inputs():
    old = json.loads(read(OP / "trial02.json", HASH02))
    current = json.loads(read(OP / "trial03.json", HASH03))
    scripts = {}
    for path in FILES:
        a = read(OP / "trial02" / path, old[path])
        b = read(OP / "trial03" / path, current[path])
        need(a == b, f"Trial mismatch {path}")
        scripts[Path(path).stem] = ast.parse(b)
    seals = json.loads(read(STUDY / "Seals.json", SEALS))
    data = {name: json.loads(read(STUDY / "one" / name, pin)) for name, pin in seals.items()}
    reg = data["Research.json"]
    need(reg["trial"] == HASH02 and reg["trial"] != HASH03, "Historical stage")
    read(STUDY / "Registered.md", reg["plan"])
    scripts["release"] = ast.parse(read(STUDY / "release.py", reg["code"]))
    for name, relative in (("route", "routing/control/dispatcher.py"),
                           ("collector", "dataset/field/collector.py")):
        scripts[name] = ast.parse(read(FIXED / relative, reg["pins"][name]))
    for name in ("protocol/accounting.py", "field/second.py"):
        scripts[Path(name).stem] = ast.parse(read(FIXED / "evidence50" / name, reg["readers"][name]))
    return scripts, data


def size_evidence(s):
    limits = s["limits"]
    contains(limits, 'Decimal("0.50")', 'Decimal("1.00")',
             '0 < MIN_ENTRY == BUDGET * Decimal(".05")',
             'MAX_ENTRY == BUDGET * Decimal(".10")')
    contains(function(limits, "balance_limits"),
             '(capital * Decimal(".05")).quantize(Decimal(".01"), rounding=ROUND_CEILING)',
             '(capital * Decimal(".10")).quantize(Decimal(".01"), rounding=ROUND_DOWN)')
    contains(function(s["trade"], "plan_and_limits"), "limits_for(book)",
             "max(limits.min_entry, equity * Decimal(allocation))",
             "min(limits.max_entry, cash, equity / 10)",
             'max(Decimal(0), min(target, cap)).quantize(Decimal(".01"), rounding=ROUND_DOWN)')
    contains(s["portfolio"], "MIN_ENTRY <= debit <= min(MAX_ENTRY, b.cash, b.equity / 10)")
    contains(s["trade"], "_in_range(p.amount, ctx.limits.min_entry, ctx.limits.max_entry)")
    contains(s["risk"], "number(ctx.plan.amount, float(ctx.limits.min_entry), float(ctx.limits.max_entry))")
    contains(s["proof"], 'Decimal(str(p.amount)) * 1000000 != c.entry_quote_raw',
             'net < debit * Decimal(".95")')
    market = s["market_checks"]
    contains(market, "int(MIN_ENTRY * 1000000)", "viable and not wallet_active and not plan_quotes")
    contains(function(market, "round_trip"), "_leg(client, USDC, mint, PREVIEW_UNITS)")
    screen = calls(s["pipeline"], "screen")
    need(len(screen) == 2 and all(ast.literal_eval(n.args[4]) is True for n in screen),
         "Planned scan unexpectedly uses auxiliary fixed preview")
    contains(function(s["select_preview"], "_reference"),
             "_number(amount, .50, 1.)", "round(amount, 2) == amount")
    contains(function(s["select_preview"], "reference_options"),
             "dict(preview=True, usdc=selected, reference_guard=reference_guard)",
             "raw == round(amount * 1000000)")
    return {"fixed_floor": 500000, "balance8_range": [400000, 800000],
            "planned_scan_auxiliary_preview": False, "reference_preview_floor": 500000}


def planned_order(s):
    pipeline = function(s["pipeline"], "_routes")
    contains(pipeline, "rug_issues(token, time.time())", "recent_sale(token, time.time())",
             "chart_blocks_entry(token, book)", "make_plan(token, book)", "check(**options)", "check()",
             "plan.amount == float(limits_for(book).max_entry)")
    q = s["entry_quotes"]
    read_pair, leg = function(q, "enrich_quotes"), function(q, "_leg")
    contains(read_pair, "0 < plan.amount <= float(MAX_ENTRY)", "Decimal(str(plan.amount)) * 1000000",
             "units != int(units)", "reference_guard is not None and (preview is not True or narrow_bridge)",
             "c.quote_mint not in (USDC, WSOL)", 'c.dex_id not in ("raydium", "pumpswap")',
             "at <= back_at <= now <= at + 12", "usdc if point else None")
    reads = calls(read_pair, "_leg")
    need([ast.unparse(n.args[5]) for n in reads] == ["int(units)", "tokens"], "Exit input")
    contains(leg, "route_preview.BUILD if preview_point else QUOTE",
             "client.auth is not None", "not preview_point", "0 <= bps <= 75",
             "minimum * 10000 < out * 9925", "_route(c, data, src, dst, raw, out)",
             "now < pace.next_alternate")
    need(len(calls(leg, "_leg")) == 1 and not calls(leg, "validate_route_price"), "Ordinary scope")
    order = [n for n in calls(leg, "_request") if ast.unparse(n.args[2]) == "QUOTE"]
    need(len(order) == 1 and ast.literal_eval(order[0].args[1]) == "GET", "Order method")
    fields = arguments(order[0])
    need(ast.literal_eval(fields["ttl"]) == 8 and ast.literal_eval(fields["auth"]) is None,
         "Public transport")
    params = {ast.literal_eval(k): ast.unparse(v) for k, v in
              zip(fields["params"].keys, fields["params"].values, strict=True)}
    need(params == {"inputMint": "src", "outputMint": "dst", "amount": "str(raw)",
                    "slippageBps": "str(_SLIP)", "excludeRouters": "'jupiterz,dflow,okx'",
                    "excludeDexes": "exclude"}, "Order parameters")
    contains(function(q, "_route"), "pool != c.pair", "label not in _DEXES[c.dex_id]",
             "routed != debit", "net != out")
    contains(function(s["market_checks"], "_request"), "asyncio.timeout(4.5)",
             "0 <= age <= ttl", "len(body) > _LIMIT", "Decimal if url == QUOTE else float")
    actual = [literal(q, name) for name in ("_SLIP", "_GAP", "_BATCH_SECONDS", "_LEG_SECONDS")]
    need(actual == [74, 2.1, 20, 4.5], "Order configuration")
    return {"size_condition_only": [1, 1000000], "order_bps": actual[0],
            "guarded_ordinary_order": False, "conditional_bridge_retry": True}


def sealed_guards(s, data):
    src, dispatch = s["release"], s["route"]
    contains(function(src, "amount"), "0 < x <= 1000000")
    contains(function(src, "prepare"), "500000 <= self.raw <= 1000000", "self.raw % 10000",
             "route._preflight(self.client, self.c, self.options['usdc'])")
    contains(function(src, "guard"), "REFERENCE['cash'] == REFERENCE['equity'] == 10.")
    contains(src, "amount(make_plan(token, EIGHT))", "make_plan(token, REFERENCE)",
             "Pair(self.method.lower(), self.raw, *self.phase, previous=self.f.last_leg)")
    contains(function(s["collector"], "__init__"), "500000 <= amount <= 1000000", "amount % 10000 == 0")
    for module, fn, var, why in (("accounting", "table", "x", "undeclared comparison size"),
                                 ("second", "report", "row", "Unrecognized original size")):
        found = function(s[module], fn)
        contains(found, f"500000 <= {var}['amount'] <= 1000000", f"{var}['amount'] % 10000",
                 f"ValueError({why!r})")
    entry, leg = function(dispatch, "dispatch"), function(dispatch, "_leg")
    contains(entry, ".50 <= plan.amount <= float(MAX_ENTRY)", "round(plan.amount, 2) != plan.amount",
             "not callable(reference_guard)", "not callable(request)", ".995 <= usdc <= 1.005",
             "start_ns + 20000000000", "finished_ns > pace._control_until_ns")
    contains(leg, "sent_ns + 2100000000", "sent_ns + 12000000000", "not start_ns <= sent_ns < deadline_ns",
             "_current(c, at)", "_match_impacts(data)", "build['slippageBps'] != '75'",
             "order['slippageBps'] != '74'")
    need(len(calls(leg, "request")) == 1 and not calls(leg, "_leg")
         and len(calls(leg, "_reference_check")) == 2
         and len(calls(leg, "validate_route_price")) == 1, "Dispatcher discipline")
    contains(src, "self.sends.total() < 72", "self.issued < 2",
             "min((t[0]-self.last[0])*1000,t[1]-self.last[1]) >= 2125000000")
    reg = data["Research.json"]
    need(reg["profile"]["risk_mode"] == "fixed" and reg["profile"]["equity"] == 10.
         and reg["synthetic_sizing"]["equity"] == 8. and reg["synthetic_sizing"]["cash"] == 7.4,
         "Separate study assumptions")
    attempts = [r["attempt"] for c in data["Observations.json"]["cycles"]
                for r in c["rows"] if r["attempt"] is not None]
    observed = Counter((a["method"], a["amount"]) for a in attempts)
    need(observed == {("order", 500000): 1, ("order", 750000): 3, ("build", 500000): 1}
         and all(a["event"] == "entry_refused" for a in attempts), "Sealed methods and sizes")
    return {"study_stage": "trial02", "study_entries": len(attempts), "native_400000_entries": 0,
            "minimum_micro_usdc": 500000, "dispatcher_retries": 0, "registered_report_floors": 2}


def check():
    source, records = inputs()
    return dict(identical_stage_files=len(FILES), sizes=size_evidence(source),
                reader=planned_order(source), comparison=sealed_guards(source, records),
                source_execution=False, requests=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
