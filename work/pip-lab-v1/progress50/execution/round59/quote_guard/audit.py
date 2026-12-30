"""Read-only structural audit of the staged voter registry. No app execution."""
import ast
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "steps/screen/strict/agents"
PINS = {
    "registry": "a5b8273ffcaf78b432b5ae35d4a5339fe384fa2002354c7e9dfc032355f54b59",
    "market": "96f07dc35d0ac97749c7a732a4010063c40a6f955b38be7c7cbc7ff9d33c87a3",
    "trade": "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "risk": "71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee",
    "proof": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "common": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "strength": "47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036",
}
EVIDENCE = {
    "WHALE_TRACKER": "Flow sample and accumulation",
    "DEV_WATCHER": "Creator evidence or holder history",
    "RUG_GUARD": "Contract and distribution checks, then a recent observed pool sale",
    "X_SENTIMENT": "Social evidence or price strength",
    "VOLUME_ANALYST": "DEX activity, prior windows and wallet flow",
    "LIQUIDITY_WARDEN": "Numeric depth and lock first, then quote validity, thresholds and impact cap",
    "TG_SCANNER": "Social evidence or pool stability",
    "MIGRATION": "Verified migration, pool, venue and freshness",
    "POSITION_SIZER": "Halt, stale marks, capacity, size limits, cash and 10% equity ceiling",
    "SNIPER_EXEC": "Technical trigger, route and entry checks",
    "EXIT_MANAGER": "Separate estimated cost gap of 0 to 5%, route and positive price",
    "MACRO_CHIEF": "Equity, macro, supplied migration and portfolio limits can stop before route",
}


def calls(node):
    return {n.func.id for n in ast.walk(node)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}


def fields(node):
    return {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}


def check():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    trees, funcs, owners = {}, {}, {}
    for name, expected in PINS.items():
        source = (BASE / (name + ".py")).read_bytes()
        assert hashlib.sha256(source).hexdigest() == expected, name
        trees[name] = ast.parse(source)
        for node in trees[name].body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                assert node.name not in funcs
                funcs[node.name], owners[node.name] = node, name

    [registry] = [n.value for n in trees["registry"].body if isinstance(n, ast.AnnAssign)
                  and n.target.id == "VOTERS"]
    voters = {k.value: v.id for k, v in zip(registry.keys, registry.values, strict=True)}
    assert len(registry.keys) == len(set(voters.values())) == 12 and voters.keys() == EVIDENCE.keys()
    for tree in trees.values():
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("agents."):
                for alias in n.names:
                    if alias.name in owners:
                        assert not alias.asname and n.module == "agents." + owners[alias.name]

    # Reachability includes early-return branches and alternate market-history ballots.
    def reach(name):
        seen, todo = set(), {name}
        while todo:
            current = todo.pop()
            seen.add(current)
            todo |= (calls(funcs[current]) & funcs.keys()) - seen
        return seen

    gates = {"quote_problem", "route_risk"}
    route = {"SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF"}
    direct = {"LIQUIDITY_WARDEN"}
    quote_fields = {x for x in fields(funcs["quote_problem"]) if "quote" in x} | {"impact_pct"}
    assert {x for x in quote_fields if x.endswith("_raw")} == {
        "entry_quote_raw", "tokens_quote_raw", "return_quote_raw"}
    matrix = {}
    for key, name in voters.items():
        node = funcs[name]
        paths = reach(name)
        reads = set().union(*(fields(funcs[x]) for x in paths))
        expected = "route_risk" if key in route else "quote_problem" if key in direct else None
        assert calls(node) & gates == ({expected} if expected else set())
        assert ("quote_problem" in paths) == bool(expected) == bool(reads & quote_fields)
        assert ("quoted_costs" in paths) == (key in route)
        assert ("recent_sale" in paths) == (key == "RUG_GUARD")
        assert ("migration_problem" in paths) == (key in {"MIGRATION", "MACRO_CHIEF"})
        assert ("identity" in paths) == (key in {"DEV_WATCHER", "X_SENTIMENT", "TG_SCANNER"})
        row = {"source": f"{owners[name]}.py:{node.lineno}-{node.end_lineno}",
               "paired_quote_helper": expected, "evidence": EVIDENCE[key]}
        if "reference_only" in fields(node):
            [ref] = [s for s in node.body if isinstance(s, ast.If)
                     and ast.unparse(s.test) == "ctx.reference_only"]
            result = ref.body[-1]
            assert isinstance(result, ast.Return) and result.value.func.id == "vote"
            assert [ast.literal_eval(x) for x in result.value.args[:3]] == [key, False, 0]
            assert ("route_risk" in calls(ref)) == (key in route)
            assert sum(isinstance(n, ast.Call) and ast.unparse(n.func) == "route_risk"
                       for n in ast.walk(node)) == (2 if key in route else 0)
            row["reference_only"] = "NO/0 with route explanation" if key in route else "NO/0 budget only"
        matrix[key] = row
    assert {k for k,v in matrix.items() if "reference_only" in v} == {
        "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
    assert {"halted", "stale", "positions", "amount", "limits", "cash", "equity"} <= fields(funcs["position_sizer"])
    assert "token" not in fields(funcs["position_sizer"])
    assert ast.unparse(funcs["rug_guard"].body[2].test) == "not issues and (not recent_sale(c, ctx.now))"
    assert fields(funcs["recent_sale"]) == {"mint", "pair", "creator", "seller_wallets", "flow_at", "sale_at"}
    assert "c.sale_at <= c.flow_at" in ast.unparse(funcs["recent_sale"])
    assert "quote_problem" in calls(funcs["route_risk"])
    assert "net < debit * Decimal('.95')" in ast.unparse(funcs["route_risk"])
    assert "2 * Decimal(str(p.gas_usd))" in ast.unparse(funcs["quoted_costs"])
    assert "0 <= c.exit_quote_at - c.quote_at <= 12" in ast.unparse(funcs["quote_problem"])
    assert "Decimal(str(p.amount)) * 1000000 != c.entry_quote_raw" in ast.unparse(funcs["quote_problem"])
    return {
        "scope": "Static possible paths through 12 registered ballots. No vote outcomes inferred.",
        "pins_verified": len(PINS),
        "direct_quote_problem": sorted(direct), "via_route_risk": sorted(route),
        "without_paired_quote": len(matrix) - len(route | direct),
        "matrix": matrix,
        "limits": {
            "proof.py:17-21": "Fresh observed seller activity with sale at or before flow does not establish resale of this size.",
            "proof.py:58-80": "Shared verified summary checks scope, timing, three quantities and exact entry size. No separate sale input is compared.",
            "proof.py:89-116": "Route adds impact cap, gas checks and net minimum of 95% of debit after two network costs before rent.",
            "strength.py:27-28,60-77": "Market history uses quote mint for pool identity only and excludes reference mode.",
        },
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
